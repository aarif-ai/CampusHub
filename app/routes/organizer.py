"""Organizer / core team area."""
import csv
import io
from datetime import datetime

from flask import (
    Blueprint, Response, abort, current_app, flash, redirect, render_template,
    request, url_for,
)
from flask_login import current_user

from app import constants as C
from app.decorators import role_required
from app.extensions import db
from app.models import (
    AttendanceVisit, Certificate, Club, Event, EventDocument, LogisticsTask, Registration,
    StudentQuery,
    User, VolunteerApplication,
)
from app.routes import query_helpers
from app.services import accounts, activity, analytics, audit, verification, volunteering
from app.services import attendance as attendance_service
from app.services import certificate_templates as template_service
from app.services import certificates as cert_service
from app.services import event_changes
from app.services import documents as doc_service
from app.services import events as event_service
from app.services import logistics as logistics_service
from app.services import feedback as feedback_service
from app.services import queries as query_service
from app.services import sessions as session_service
from app.services.announcements import create_announcement
from app.services.errors import ServiceError
from app.services.registration import cancel_registration
from app.utils import is_safe_redirect, now

bp = Blueprint("organizer", __name__, url_prefix="/organizer")

TABS = ("overview", "schedule", "registrations", "attendance", "documents", "logistics",
        "volunteers", "certificates", "feedback", "announcements", "activity")


def _own_event(event_id: int) -> Event:
    event = db.get_or_404(Event, event_id)
    if event.organizer_id != current_user.id:
        abort(403)
    return event


def _back_to(event: Event, tab: str):
    return redirect(url_for("organizer.event_manage", event_id=event.id, tab=tab))


def _form_values(event: Event | None) -> dict:
    return event_service.event_form_values(event) if event is not None else {}


def _warn_about_clashes(clashes) -> None:
    for other in clashes[:3]:
        flash(f"Venue clash: '{other.title}' is booked at {other.venue} on "
              f"{other.event_date:%d %b %Y}, {other.start_time:%H:%M}-{other.end_time:%H:%M}.",
              "warning")


# ---------------------------------------------------------------------------
# Dashboard and event list
# ---------------------------------------------------------------------------
@bp.route("/")
@role_required(C.ORGANIZER)
def dashboard():
    stats = analytics.organizer_stats(current_user)
    events = Event.query.filter_by(organizer_id=current_user.id) \
        .order_by(Event.updated_at.desc()).limit(6).all()
    needs_action = [e for e in events if e.status in (C.APPROVED, C.REJECTED)]
    return render_template("organizer/dashboard.html", stats=stats,
                           events=events, needs_action=needs_action,
                           members=verification.member_counts(),
                           logistics_account=accounts.managed_account(C.LOGISTICS))


@bp.route("/events")
@role_required(C.ORGANIZER)
def events():
    status = request.args.get("status", "")
    query = Event.query.filter_by(organizer_id=current_user.id)
    if status in C.EVENT_STATUSES:
        query = query.filter_by(status=status)
    items = query.order_by(Event.event_date.desc()).all()
    return render_template("organizer/events.html", items=items, status=status)


# ---------------------------------------------------------------------------
# Create / edit
# ---------------------------------------------------------------------------
def _event_form(event: Event | None):
    clubs = Club.query.order_by(Club.name).all()
    club_options = [(c.id, c.name) for c in clubs]
    if request.method == "POST":
        data, errors = event_service.parse_event_form(request.form)
        session_rows = session_service.rows_from_form(request.form)
        clean_sessions, problems = session_service.validate_rows(
            session_rows, data.get("start_time"), data.get("end_time"))
        if problems:
            errors["sessions"] = " ".join(problems)
        cover_name = None
        file = request.files.get("cover")
        if not errors and file and file.filename:
            try:
                cover_name = doc_service.save_cover_image(file)
            except ServiceError as exc:
                errors["cover"] = exc.message

        if not errors:
            try:
                if event is None:
                    event = event_service.create_event(current_user, data)
                else:
                    event_service.update_event(event, current_user, data)
                session_service.sync_sessions(event, clean_sessions)
                db.session.commit()
            except ServiceError as exc:
                flash(exc.message, "danger")
                return redirect(url_for("organizer.events"))
            if cover_name:
                event.image = cover_name
                db.session.commit()

            _warn_about_clashes(event_service.clashes_for(event))
            action = request.form.get("action")
            try:
                if event.status == C.SUBMITTED:
                    flash("Changes saved. The Department will review the updated proposal.", "success")
                elif action == "submit":
                    event_service.change_status(event, C.SUBMITTED, current_user)
                    flash("Event submitted for Department approval.", "success")
                else:
                    if event.status == C.REJECTED:
                        event_service.change_status(event, C.DRAFT, current_user)
                    flash("Draft saved.", "success")
            except ServiceError as exc:
                flash(exc.message, "danger")
            return redirect(url_for("organizer.event_manage", event_id=event.id))

        flash("Please fix the highlighted fields.", "danger")
        return render_template("organizer/event_form.html", event=event, form=request.form,
                               errors=errors, club_options=club_options,
                               session_rows=session_rows), 400

    return render_template("organizer/event_form.html", event=event,
                           form=_form_values(event), errors={}, club_options=club_options,
                           session_rows=session_service.rows_from_event(event) if event else [])


@bp.route("/events/new", methods=["GET", "POST"])
@role_required(C.ORGANIZER)
def event_new():
    return _event_form(None)


@bp.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
@role_required(C.ORGANIZER)
def event_edit(event_id):
    event = _own_event(event_id)
    if event_service.can_edit(event, current_user):
        return _event_form(event)
    if event_service.can_request_change(event, current_user):
        return _change_form(event)
    flash("A completed event can no longer be edited.", "warning")
    return redirect(url_for("organizer.event_manage", event_id=event.id))


def _change_form(event: Event):
    """Edit form for a live event: saves a change request, not the event."""
    clubs = Club.query.order_by(Club.name).all()
    club_options = [(c.id, c.name) for c in clubs]
    pending = event.pending_change_request
    context = dict(event=event, club_options=club_options, change_mode=True, pending=pending,
                   registered=event.registered_count)
    if request.method == "POST":
        data, errors = event_changes.validate(event, request.form)
        cover_name = None
        file = request.files.get("cover")
        if not errors and file and file.filename:
            try:
                cover_name = doc_service.save_cover_image(file)
            except ServiceError as exc:
                errors["cover"] = exc.message
        if not errors:
            try:
                event_changes.submit_change_request(
                    event, current_user, request.form, cover_name, request.form.get("note"))
            except ServiceError as exc:
                flash(exc.message, "warning" if exc.code == "no_changes" else "danger")
                return render_template("organizer/event_form.html", form=request.form, errors={},
                                       session_rows=session_service.rows_from_form(request.form),
                                       **context), 400
            _warn_about_clashes(event_service.find_clashes(
                data["venue"], data["event_date"], data["start_time"], data["end_time"],
                exclude_event_id=event.id))
            flash("Changes sent to the Department for approval. The live event stays as it is "
                  "until it is approved.", "success")
            return redirect(url_for("organizer.event_manage", event_id=event.id))
        flash("Please fix the highlighted fields.", "danger")
        return render_template("organizer/event_form.html", form=request.form, errors=errors,
                               session_rows=session_service.rows_from_form(request.form),
                               **context), 400

    values = dict(pending.proposed) if pending else _form_values(event)
    rows = session_service.rows_from_event(event)
    if pending:
        values["note"] = pending.note or ""
        rows = pending.proposed.get("sessions", rows)
    return render_template("organizer/event_form.html", form=values, errors={},
                           session_rows=rows, **context)


@bp.route("/events/<int:event_id>/schedule/edit", methods=["GET", "POST"])
@role_required(C.ORGANIZER)
def schedule_edit(event_id):
    """Adjust session details of a live event directly (no add/remove)."""
    event = _own_event(event_id)
    if not session_service.can_adjust_live(event, current_user):
        flash("The schedule of this event cannot be adjusted here.", "warning")
        return _back_to(event, "schedule")
    if request.method == "POST":
        try:
            changed = session_service.update_live_schedule(event, current_user, request.form)
            flash("Schedule updated. The Department has been notified." if changed
                  else "Nothing was changed.", "success" if changed else "info")
            return _back_to(event, "schedule")
        except ServiceError as exc:
            flash(exc.message, "danger")
        rows = session_service.rows_from_form(request.form)
    else:
        rows = session_service.rows_from_event(event)
    return render_template("shared/schedule_edit.html", event=event, session_rows=rows,
                           can_add_remove=False,
                           back_url=url_for("organizer.event_manage", event_id=event.id, tab="schedule"))


@bp.route("/events/<int:event_id>/change-request/withdraw", methods=["POST"])
@role_required(C.ORGANIZER)
def change_request_withdraw(event_id):
    event = _own_event(event_id)
    pending = event.pending_change_request
    if pending is None:
        flash("There is no pending change request.", "info")
        return _back_to(event, "overview")
    try:
        event_changes.withdraw_change_request(pending, current_user)
        flash("Change request withdrawn. The event is unchanged.", "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "overview")


@bp.route("/events/<int:event_id>/delete", methods=["POST"])
@role_required(C.ORGANIZER)
def event_delete(event_id):
    event = _own_event(event_id)
    try:
        event_service.delete_event(event, current_user)
        flash("Draft deleted.", "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
        return redirect(url_for("organizer.event_manage", event_id=event.id))
    return redirect(url_for("organizer.events"))


# ---------------------------------------------------------------------------
# Event hub
# ---------------------------------------------------------------------------
@bp.route("/events/<int:event_id>")
@role_required(C.ORGANIZER)
def event_manage(event_id):
    event = _own_event(event_id)
    tab = request.args.get("tab", "overview")
    if tab not in TABS:
        tab = "overview"
    registrations = Registration.query.filter_by(event_id=event.id) \
        .order_by(Registration.created_at.desc()).all()
    if tab in ("overview", "activity"):
        # Read receipt: the Department can see its remarks were opened.
        activity.mark_remarks_seen(event, current_user)
    return render_template(
        "organizer/event_manage.html", event=event, tab=tab, tabs=TABS,
        timeline=activity.timeline(event) if tab == "activity" else [],
        feedback=feedback_service.summary(event) if tab == "feedback" else None,
        candidates=cert_service.award_candidates(event) if tab == "certificates" else [],
        issued=(sorted(event.certificates, key=lambda c: (c.student.name.lower(), c.issued_at))
                if tab == "certificates" else []),
        review_opened=(activity.under_review(event, C.REVIEW_PROPOSAL)
                       if event.status == C.SUBMITTED else None),
        change_opened=(activity.under_review(event, C.REVIEW_CHANGE)
                       if event.pending_change_request else None),
        stats=analytics.event_stats(event), registrations=registrations,
        readiness=logistics_service.readiness_summary(event),
        can_edit=event_service.can_edit(event, current_user),
        can_request_change=event_service.can_request_change(event, current_user),
        can_adjust_schedule=session_service.can_adjust_live(event, current_user),
        attendance=(attendance_service.attendance_summary(event)
                    if tab in ("attendance", "certificates") else None),
        format_duration=attendance_service.format_duration,
        clashes=(event_service.clashes_for(event)
                 if event.status in C.VENUE_BOOKING_STATUSES or event.status == C.DRAFT else []),
        departments=C.DEPARTMENT_OPTIONS, now_local=now(),
        max_upload_mb=current_app.config["MAX_UPLOAD_MB"],
    )


@bp.route("/events/<int:event_id>/submit", methods=["POST"])
@role_required(C.ORGANIZER)
def event_submit(event_id):
    event = _own_event(event_id)
    try:
        event_service.change_status(event, C.SUBMITTED, current_user)
        flash("Event submitted for Department approval.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "overview")


@bp.route("/events/<int:event_id>/withdraw", methods=["POST"])
@role_required(C.ORGANIZER)
def event_withdraw(event_id):
    event = _own_event(event_id)
    try:
        event_service.change_status(event, C.DRAFT, current_user)
        flash("Proposal withdrawn. It is a draft again.", "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "overview")


@bp.route("/events/<int:event_id>/publish", methods=["POST"])
@role_required(C.ORGANIZER)
def event_publish(event_id):
    event = _own_event(event_id)
    try:
        event_service.change_status(event, C.PUBLISHED, current_user)
        flash("Event published. Students can now find and register for it.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "overview")


@bp.route("/events/<int:event_id>/complete", methods=["POST"])
@role_required(C.ORGANIZER)
def event_complete(event_id):
    event = _own_event(event_id)
    try:
        event_service.change_status(event, C.COMPLETED, current_user)
        flash("Event marked as completed. You can now issue certificates.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "certificates")


# ---------------------------------------------------------------------------
# Documents (official PDFs used by the AI assistant)
# ---------------------------------------------------------------------------
@bp.route("/events/<int:event_id>/documents", methods=["POST"])
@role_required(C.ORGANIZER)
def document_upload(event_id):
    event = _own_event(event_id)
    try:
        document = doc_service.save_document(request.files.get("document"), event, current_user)
        if not current_app.config["AI_ASSISTANT_ENABLED"]:
            flash(f"'{document.original_filename}' uploaded.", "success")
        elif document.has_text:
            flash(f"'{document.original_filename}' uploaded. The AI assistant can now "
                  "answer questions from it.", "success")
        else:
            flash("Uploaded, but no readable text was found (it may be a scanned image). "
                  "The AI assistant cannot use this file.", "warning")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "documents")


@bp.route("/documents/<int:document_id>/delete", methods=["POST"])
@role_required(C.ORGANIZER)
def document_delete(document_id):
    document = db.get_or_404(EventDocument, document_id)
    event = _own_event(document.event_id)
    doc_service.delete_document(document)
    flash("Document removed.", "info")
    return _back_to(event, "documents")


# ---------------------------------------------------------------------------
# Registrations
# ---------------------------------------------------------------------------
@bp.route("/registrations/<int:reg_id>/cancel", methods=["POST"])
@role_required(C.ORGANIZER)
def registration_cancel(reg_id):
    registration = db.get_or_404(Registration, reg_id)
    event = _own_event(registration.event_id)
    try:
        cancel_registration(registration, current_user)
        flash("Registration cancelled.", "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "registrations")


def _csv_safe(value) -> str:
    """Stop spreadsheet apps from running a cell that starts like a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@bp.route("/events/<int:event_id>/registrations.csv")
@role_required(C.ORGANIZER)
def registrations_export(event_id):
    event = _own_event(event_id)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Registration ID", "Name", "Email", "Academic department", "Status",
                     "Registered at", "Attended at"])
    for reg in Registration.query.filter_by(event_id=event.id).order_by(Registration.created_at):
        writer.writerow([
            reg.reg_code, _csv_safe(reg.student.name), _csv_safe(reg.student.email),
            _csv_safe(reg.student.department), reg.status,
            reg.created_at.strftime("%Y-%m-%d %H:%M"),
            reg.attendance.scanned_at.strftime("%Y-%m-%d %H:%M") if reg.attendance else "",
        ])
    return Response(out.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": f'attachment; filename="event-{event.id}-registrations.csv"'})


# ---------------------------------------------------------------------------
# Logistics tasks
# ---------------------------------------------------------------------------
def _task_redirect(event: Event):
    target = request.form.get("next", "")
    if target and is_safe_redirect(target):
        return redirect(target)
    return _back_to(event, "logistics")


@bp.route("/events/<int:event_id>/tasks", methods=["POST"])
@role_required(C.ORGANIZER)
def task_create(event_id):
    event = _own_event(event_id)
    if event.status not in (C.APPROVED, C.PUBLISHED):
        flash("The checklist opens once the Department approves the event.", "warning")
        return _back_to(event, "logistics")
    try:
        logistics_service.add_task(event, current_user, request.form.get("title"),
                                   request.form.get("area"), request.form.get("assigned_to"))
        flash("Task added.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _task_redirect(event)


@bp.route("/tasks/<int:task_id>", methods=["POST"])
@role_required(C.ORGANIZER)
def task_update(task_id):
    task = db.get_or_404(LogisticsTask, task_id)
    event = _own_event(task.event_id)
    try:
        logistics_service.update_task(
            task, current_user, request.form.get("status"),
            request.form.get("notes"), request.form.get("assigned_to"))
        flash("Task updated.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _task_redirect(event)


# ---------------------------------------------------------------------------
# Volunteers, certificates, announcements
# ---------------------------------------------------------------------------
@bp.route("/events/<int:event_id>/opportunities", methods=["POST"])
@role_required(C.ORGANIZER)
def opportunity_create(event_id):
    event = _own_event(event_id)
    try:
        volunteering.create_opportunity(
            event, current_user, request.form.get("title"),
            request.form.get("description"), request.form.get("slots"))
        flash("Volunteer opportunity created.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "volunteers")


@bp.route("/applications/<int:app_id>/<decision>", methods=["POST"])
@role_required(C.ORGANIZER)
def application_decide(app_id, decision):
    application = db.get_or_404(VolunteerApplication, app_id)
    event = _own_event(application.opportunity.event_id) \
        if application.opportunity.event_id else None
    if event is None:
        abort(403)
    try:
        volunteering.decide_application(application, current_user, decision,
                                        request.form.get("assignment"))
        flash(f"Application {application.status}.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "volunteers")


@bp.route("/applications/<int:app_id>/assign", methods=["POST"])
@role_required(C.ORGANIZER)
def application_assign(app_id):
    application = db.get_or_404(VolunteerApplication, app_id)
    if not application.opportunity.event_id:
        abort(403)
    event = _own_event(application.opportunity.event_id)
    try:
        volunteering.assign_volunteer(application, current_user, request.form.get("assignment"))
        flash("Responsibility assigned.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "volunteers")


@bp.route("/events/<int:event_id>/certificates", methods=["POST"])
@role_required(C.ORGANIZER)
def certificates_issue(event_id):
    event = _own_event(event_id)
    try:
        created = cert_service.issue_certificates(event, current_user)
        below = attendance_service.attendance_summary(event)["counts"][C.ATT_BELOW]
        note = (f" {below} student{'s' if below != 1 else ''} below "
                f"{event.min_attendance_percent}% did not qualify." if below else "")
        flash((f"{created} new certificate(s) issued." if created
               else "Every eligible attendee already has a certificate.") + note,
              "success" if created else "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "certificates")


@bp.route("/events/<int:event_id>/certificate-template", methods=["GET", "POST"])
@role_required(C.ORGANIZER)
def certificate_template(event_id):
    event = _own_event(event_id)
    template = event.certificate_template
    current = dict(template.config) if template else dict(C.DEFAULT_CERTIFICATE_CONFIG)
    errors = {}
    if request.method == "GET" and template is not None and template.status == C.TPL_REJECTED:
        activity.mark_remarks_seen(event, current_user)   # the remarks are shown on this page
    if request.method == "POST":
        action = request.form.get("action", "save")
        try:
            if action == "discard":
                template_service.discard(event, current_user)
                flash("Custom design removed. Certificates will use the default design.", "info")
                return _back_to(event, "certificates")
            config, errors = template_service.config_from_form(
                request.form, request.files, current, current_user)
            if not errors:
                template_service.save_draft(event, current_user, config)
                if action == "submit":
                    template_service.submit(event, current_user)
                    flash("Design sent to the Department for approval.", "success")
                    return _back_to(event, "certificates")
                flash("Design saved as a draft. Preview it, then submit it for approval.",
                      "success")
                return redirect(url_for("organizer.certificate_template", event_id=event.id))
            current = config
            flash("Please fix the highlighted fields.", "danger")
        except ServiceError as exc:
            flash(exc.message, "danger")
            if exc.code == "signature_missing":
                return redirect(url_for("organizer.certificate_template", event_id=event.id))
    return render_template(
        "organizer/certificate_template.html", event=event, template=template, config=current,
        errors=errors, faculty=template_service.faculty_signers(),
        locked=template_service.is_locked(event),
        template_opened=(activity.under_review(event, C.REVIEW_TEMPLATE)
                         if template is not None and template.status == C.TPL_PENDING else None),
        ), 400 if errors else 200


@bp.route("/events/<int:event_id>/certificate-template/preview.pdf")
@role_required(C.ORGANIZER)
def certificate_template_preview(event_id):
    event = _own_event(event_id)
    template = event.certificate_template
    pdf = cert_service.preview_pdf(
        event, template.config if template else None,
        url_for("main.verify_certificate", code="CERT-PREVIEW", _external=True),
        request.args.get("type", C.CERT_PARTICIPATION))
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": "inline; filename=certificate-preview.pdf",
                             "Cache-Control": "no-store"})


@bp.route("/visits/<int:visit_id>/exit", methods=["POST"])
@role_required(C.ORGANIZER)
def visit_exit(visit_id):
    """Enter an exit time the scanner never recorded."""
    visit = db.get_or_404(AttendanceVisit, visit_id)
    event = _own_event(visit.attendance.event_id)
    raw = (request.form.get("exit_at") or "").strip()
    try:
        exit_at = datetime.strptime(raw, "%Y-%m-%dT%H:%M") if raw else None
    except ValueError:
        exit_at = None
    try:
        attendance_service.set_missing_exit(visit, current_user, exit_at,
                                            request.form.get("reason", ""))
        flash(f"Exit time saved for {visit.attendance.student.name}.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "attendance")


def _form_datetime(field: str):
    raw = (request.form.get(field) or "").strip()
    try:
        return datetime.strptime(raw, "%Y-%m-%dT%H:%M") if raw else None
    except ValueError:
        return None


@bp.route("/events/<int:event_id>/attendance/<int:reg_id>", methods=["GET", "POST"])
@role_required(C.ORGANIZER)
def attendance_edit(event_id, reg_id):
    """Correct one student's door attendance: change, add or remove visits."""
    event = _own_event(event_id)
    registration = db.get_or_404(Registration, reg_id)
    if registration.event_id != event.id:
        abort(404)
    if request.method == "POST":
        action = request.form.get("action")
        reason = request.form.get("reason", "")
        visit = None
        if action in ("save", "remove"):
            visit = db.get_or_404(AttendanceVisit, request.form.get("visit_id", type=int) or 0)
            if visit.attendance.registration_id != registration.id:
                abort(404)
        try:
            if action == "save":
                attendance_service.edit_visit(visit, current_user, _form_datetime("entry_at"),
                                              _form_datetime("exit_at"), reason)
                flash("Visit updated. The student has been notified.", "success")
            elif action == "remove":
                attendance_service.remove_visit(visit, current_user, reason)
                flash("Visit removed. The student has been notified.", "info")
            elif action == "add":
                attendance_service.add_visit(registration, current_user,
                                             _form_datetime("entry_at"),
                                             _form_datetime("exit_at"), reason)
                flash("Visit added. The student has been notified.", "success")
            else:
                flash("Choose what to do.", "danger")
        except ServiceError as exc:
            db.session.rollback()
            flash(exc.message, "danger")
        return redirect(url_for("organizer.attendance_edit", event_id=event.id,
                                reg_id=registration.id))
    db.session.refresh(registration)
    return render_template(
        "organizer/attendance_edit.html", event=event, registration=registration,
        row=attendance_service.student_attendance(registration),
        format_duration=attendance_service.format_duration,
        locked=attendance_service.edit_locked_reason(registration),
        editable=event.status in (C.PUBLISHED, C.COMPLETED) and registration.is_confirmed,
        now_local=now(),
    )


@bp.route("/events/<int:event_id>/attendance.csv")
@role_required(C.ORGANIZER)
def attendance_export(event_id):
    event = _own_event(event_id)
    summary = attendance_service.attendance_summary(event)
    fmt = attendance_service.format_duration
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Student", "Registration ID", "Academic department", "Visits", "First entry",
                     "Last exit", "Time inside", "Percent of event", "Status"])
    for row in summary["rows"]:
        writer.writerow([
            row["student"].name, row["registration"].reg_code, row["student"].department or "",
            len(row["visits"]),
            row["first_entry"].strftime("%Y-%m-%d %H:%M") if row["first_entry"] else "",
            row["last_exit"].strftime("%Y-%m-%d %H:%M") if row["last_exit"] else "",
            fmt(row["seconds"]) if row["seconds"] is not None else "",
            row["percent"] if row["percent"] is not None else "",
            C.ATTENDANCE_STATE_LABELS[row["state"]],
        ])
    return Response(buffer.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": f"attachment; filename=attendance-event-{event.id}.csv"})


@bp.route("/events/<int:event_id>/announcements", methods=["POST"])
@role_required(C.ORGANIZER)
def announcement_create(event_id):
    event = _own_event(event_id)
    try:
        create_announcement(current_user, request.form.get("title"),
                            request.form.get("message"), event,
                            request.form.get("audience", "students"))
        flash("Announcement published.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "announcements")


@bp.route("/analytics")
@role_required(C.ORGANIZER)
def analytics_page():
    return render_template("organizer/analytics.html",
                           stats=analytics.organizer_stats(current_user))


# ---------------------------------------------------------------------------
# Member verification (only the Organizer may verify students)
# ---------------------------------------------------------------------------
def _student_or_404(student_id: int) -> User:
    student = db.get_or_404(User, student_id)
    if student.role != C.STUDENT:
        abort(404)
    return student


@bp.route("/members")
@role_required(C.ORGANIZER)
def members():
    status = request.args.get("status", C.VERIFY_PENDING).upper()
    if status not in C.VERIFICATION_STATUSES:
        status = C.VERIFY_PENDING
    q = (request.args.get("q") or "").strip()[:80]
    department = request.args.get("department", "")
    page = request.args.get("page", 1, type=int)
    pagination = verification.query_members(status, q, department, page)
    return render_template(
        "organizer/members.html", pagination=pagination, status=status, q=q,
        department=department, counts=verification.member_counts(),
        departments=C.DEPARTMENT_OPTIONS,
    )


@bp.route("/members/<int:student_id>")
@role_required(C.ORGANIZER)
def member_detail(student_id):
    student = _student_or_404(student_id)
    return render_template("organizer/member_detail.html", student=student,
                           profile=student.profile, history=audit.history_for(student),
                           stats=analytics.student_stats(student))


@bp.route("/members/<int:student_id>/<action>", methods=["POST"])
@role_required(C.ORGANIZER)
def member_decide(student_id, action):
    student = _student_or_404(student_id)
    reason = request.form.get("reason", "")
    try:
        if action == "approve":
            verification.approve(student, current_user)
            flash(f"{student.name} is now a Verified CampusHub Member.", "success")
        elif action == "reject":
            verification.reject(student, current_user, reason)
            flash(f"{student.name}'s verification was rejected. They can correct and resubmit.", "info")
        elif action == "correction":
            verification.reject(student, current_user, reason, correction=True)
            flash(f"Correction requested from {student.name}.", "info")
        elif action == "suspend":
            verification.suspend(student, current_user, reason)
            flash(f"{student.name} was suspended.", "warning")
        elif action == "reinstate":
            verification.reinstate(student, current_user)
            flash(f"{student.name} was reinstated.", "success")
        else:
            abort(404)
    except ServiceError as exc:
        flash(exc.message, "danger")
    target = request.form.get("next", "")
    if target and is_safe_redirect(target):
        return redirect(target)
    return redirect(url_for("organizer.member_detail", student_id=student.id))


# ---------------------------------------------------------------------------
# Logistics account (the Organizer manages the ONE Logistics account)
# ---------------------------------------------------------------------------
@bp.route("/logistics-account", methods=["GET", "POST"])
@role_required(C.ORGANIZER)
def logistics_account():
    account = accounts.managed_account(C.LOGISTICS)
    errors = {}
    revealed = None
    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "create":
                accounts.create_staff_account(
                    current_user, C.LOGISTICS, request.form.get("username"),
                    request.form.get("email"), request.form.get("password"),
                    request.form.get("name"))
                flash("Logistics account created.", "success")
            elif action == "details":
                accounts.update_staff_details(current_user, C.LOGISTICS,
                                              request.form.get("username"), request.form.get("email"))
                flash("Logistics username and email updated.", "success")
            elif action == "password":
                accounts.set_staff_password(current_user, C.LOGISTICS,
                                            request.form.get("new_password"),
                                            request.form.get("confirm_password"))
                flash("Logistics password changed. They will be asked to choose their own at the next sign-in.",
                      "success")
            elif action == "reset":
                _acc, revealed = accounts.reset_staff_password(current_user, C.LOGISTICS)
            elif action in ("activate", "deactivate"):
                accounts.set_staff_active(current_user, C.LOGISTICS, action == "activate")
                flash("Logistics access activated." if action == "activate"
                      else "Logistics access deactivated.", "success")
            else:
                abort(400)
            if revealed is None:
                return redirect(url_for("organizer.logistics_account"))
        except ServiceError as exc:
            flash(exc.message, "danger")
            errors["form"] = exc.message
        account = accounts.managed_account(C.LOGISTICS)
    return render_template(
        "organizer/logistics_account.html", account=account, revealed=revealed,
        history=audit.history_for(account) if account else [], errors=errors,
        form=request.form if request.method == "POST" else {},
    ), (400 if errors else 200)


# ---------------------------------------------------------------------------
# Student queries (the Organizing Committee's inbox)
# ---------------------------------------------------------------------------
@bp.route("/queries")
@role_required(C.ORGANIZER)
def queries():
    status = request.args.get("status", "")
    category = request.args.get("category", "")
    q = (request.args.get("q") or "").strip()[:80]
    page = request.args.get("page", 1, type=int)
    pagination = query_service.search(status, category, q).paginate(
        page=page, per_page=20, error_out=False)
    counts = {s: StudentQuery.query.filter_by(status=s).count() for s in C.QUERY_STATUSES}
    return render_template("organizer/queries.html", pagination=pagination, status=status,
                           category=category, q=q, counts=counts)


@bp.route("/queries/<int:query_id>")
@role_required(C.ORGANIZER)
def query_detail(query_id):
    query = db.get_or_404(StudentQuery, query_id)
    query_service.mark_read(query, current_user)
    return render_template("organizer/query_detail.html", query=query,
                           can_reply=query_service.can_reply(query, current_user),
                           context=query_service.linked_context(query))


@bp.route("/queries/<int:query_id>/reply", methods=["POST"])
@role_required(C.ORGANIZER)
def query_reply(query_id):
    query = db.get_or_404(StudentQuery, query_id)
    return query_helpers.reply(query, url_for("organizer.query_detail", query_id=query.id))


@bp.route("/queries/<int:query_id>/resolve", methods=["POST"])
@role_required(C.ORGANIZER)
def query_resolve(query_id):
    query = db.get_or_404(StudentQuery, query_id)
    return query_helpers.resolve(query, url_for("organizer.query_detail", query_id=query.id))


@bp.route("/queries/<int:query_id>/report", methods=["POST"])
@role_required(C.ORGANIZER)
def query_report(query_id):
    query = db.get_or_404(StudentQuery, query_id)
    return query_helpers.report(query, url_for("organizer.query_detail", query_id=query.id))


@bp.route("/events/<int:event_id>/feedback-setting", methods=["POST"])
@role_required(C.ORGANIZER)
def feedback_setting(event_id):
    event = _own_event(event_id)
    required = request.form.get("required") == "1"
    feedback_service.set_required(event, current_user, required)
    flash("Students must now give feedback before downloading their certificate." if required
          else "Certificates can now be downloaded without giving feedback.", "success")
    return _back_to(event, "feedback")


@bp.route("/events/<int:event_id>/awards", methods=["POST"])
@role_required(C.ORGANIZER)
def awards_issue(event_id):
    """Issue Appreciation, Merit or a custom award to the ticked students."""
    event = _own_event(event_id)
    try:
        created, skipped = cert_service.issue_awards(
            event, current_user, request.form.getlist("student_ids"),
            request.form.get("cert_type", ""), request.form.get("achievement", ""),
            request.form.get("award_name", ""))
        message = f"{created} certificate{'s' if created != 1 else ''} issued."
        if skipped:
            message += " Already held by: " + ", ".join(skipped) + "."
        flash(message, "success" if created else "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "certificates")


@bp.route("/certificates/<int:cert_id>/revoke", methods=["POST"])
@role_required(C.ORGANIZER)
def certificate_revoke(cert_id):
    certificate = db.get_or_404(Certificate, cert_id)
    event = _own_event(certificate.event_id)
    try:
        cert_service.revoke(certificate, current_user, request.form.get("reason", ""))
        flash(f"Certificate {certificate.cert_code} revoked. The student has been notified.",
              "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return _back_to(event, "certificates")
