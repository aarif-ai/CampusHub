"""Department (institutional oversight) area."""
from flask import (
    Blueprint, Response, abort, flash, redirect, render_template, request, url_for,
)
from flask_login import current_user

from app import constants as C
from app.decorators import role_required
from app.extensions import db
from app.models import (
    CertificateTemplate, Event, EventChangeRequest, Registration, StudentQuery,
)
from app.services import accounts, activity, analytics, audit, event_changes
from app.services import attendance as attendance_service
from app.services import certificate_templates as template_service
from app.services import certificates as cert_service
from app.services import events as event_service
from app.services import logistics as logistics_service
from app.services import feedback as feedback_service
from app.services import queries as query_service
from app.services import sessions as session_service
from app.services.announcements import announcements_for, create_announcement
from app.services.errors import ServiceError
from app.utils import now

bp = Blueprint("faculty", __name__, url_prefix="/department")


@bp.route("/")
@role_required(C.FACULTY)
def dashboard():
    overview = analytics.faculty_overview()
    pending = Event.query.filter_by(status=C.SUBMITTED) \
        .order_by(Event.submitted_at.asc()).limit(5).all()
    upcoming_ready = [
        (e, logistics_service.readiness_summary(e))
        for e in Event.query.filter(Event.status.in_([C.APPROVED, C.PUBLISHED]))
        .order_by(Event.event_date).all() if not e.is_past
    ][:5]
    return render_template("faculty/dashboard.html", overview=overview,
                           organizer_account=accounts.managed_account(C.ORGANIZER),
                           pending=pending, upcoming_ready=upcoming_ready,
                           announcements=announcements_for(current_user, limit=3))


@bp.route("/proposals")
@role_required(C.FACULTY)
def proposals():
    pending = Event.query.filter_by(status=C.SUBMITTED) \
        .order_by(Event.submitted_at.asc()).all()
    recent = Event.query.filter(Event.status.in_([C.APPROVED, C.REJECTED])) \
        .order_by(Event.reviewed_at.desc()).limit(8).all()
    recent_changes = EventChangeRequest.query \
        .filter(EventChangeRequest.status.in_([C.CR_APPROVED, C.CR_REJECTED])) \
        .order_by(EventChangeRequest.reviewed_at.desc()).limit(8).all()
    return render_template("faculty/proposals.html", pending=pending, recent=recent,
                           change_requests=event_changes.pending_requests(),
                           templates=template_service.pending_templates(),
                           recent_changes=recent_changes)


@bp.route("/certificate-templates/<int:template_id>")
@role_required(C.FACULTY)
def template_review(template_id):
    template = db.get_or_404(CertificateTemplate, template_id)
    if template.status == C.TPL_PENDING:
        activity.mark_review_opened(template.event, current_user, C.REVIEW_TEMPLATE)
    resolved, missing = template_service.resolve_signatures(template.config)
    return render_template("faculty/template_review.html", template=template,
                           event=template.event, config=resolved, missing=missing,
                           timeline=activity.timeline(template.event))


@bp.route("/certificate-templates/<int:template_id>/preview.pdf")
@role_required(C.FACULTY)
def template_preview(template_id):
    template = db.get_or_404(CertificateTemplate, template_id)
    pdf = cert_service.preview_pdf(
        template.event, template.config,
        url_for("main.verify_certificate", code="CERT-PREVIEW", _external=True),
        request.args.get("type", C.CERT_PARTICIPATION))
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": "inline; filename=certificate-preview.pdf",
                             "Cache-Control": "no-store"})


@bp.route("/certificate-templates/<int:template_id>/decide", methods=["POST"])
@role_required(C.FACULTY)
def template_decide(template_id):
    template = db.get_or_404(CertificateTemplate, template_id)
    decision, remarks = request.form.get("decision"), request.form.get("remarks", "")
    try:
        if decision == "approve":
            template_service.approve(template, current_user, remarks)
            flash("Certificate design approved.", "success")
        elif decision == "reject":
            template_service.reject(template, current_user, remarks)
            flash("Changes requested from the organizer.", "info")
        else:
            flash("Choose approve or request changes.", "danger")
            return redirect(url_for("faculty.template_review", template_id=template.id))
    except ServiceError as exc:
        flash(exc.message, "danger")
        return redirect(url_for("faculty.template_review", template_id=template.id))
    return redirect(url_for("faculty.proposals"))


@bp.route("/change-requests/<int:request_id>")
@role_required(C.FACULTY)
def change_review(request_id):
    change = db.get_or_404(EventChangeRequest, request_id)
    if change.status == C.CR_PENDING:
        activity.mark_review_opened(change.event, current_user, C.REVIEW_CHANGE)
    return render_template(
        "faculty/change_review.html", change=change, event=change.event,
        timeline=activity.timeline(change.event),
        clashes=event_changes.proposed_clashes(change) if change.status == C.CR_PENDING else [],
        registered=change.event.registered_count,
    )


@bp.route("/change-requests/<int:request_id>/decide", methods=["POST"])
@role_required(C.FACULTY)
def change_decide(request_id):
    change = db.get_or_404(EventChangeRequest, request_id)
    decision = request.form.get("decision")
    remarks = request.form.get("remarks", "")
    try:
        if decision == "approve":
            event_changes.approve_change_request(change, current_user, remarks)
            flash("Changes approved and applied to the event. Registered students "
                  "have been notified.", "success")
        elif decision == "reject":
            event_changes.reject_change_request(change, current_user, remarks)
            flash("Changes rejected. The event is unchanged.", "info")
        else:
            flash("Choose approve or reject.", "danger")
            return redirect(url_for("faculty.change_review", request_id=change.id))
    except ServiceError as exc:
        flash(exc.message, "danger")
        return redirect(url_for("faculty.change_review", request_id=change.id))
    return redirect(url_for("faculty.proposals"))


@bp.route("/events/<int:event_id>/review")
@role_required(C.FACULTY)
def review(event_id):
    event = db.get_or_404(Event, event_id)
    if event.status == C.SUBMITTED:
        # Opening a waiting proposal starts the review: the Organizer is told once.
        activity.mark_review_opened(event, current_user, C.REVIEW_PROPOSAL)
    organizer = event.organizer
    past = [e for e in organizer.organized_events
            if e.id != event.id and e.status in C.PUBLIC_STATUSES]
    return render_template(
        "faculty/review.html", event=event, organizer=organizer,
        past_events=past, past_stats={e.id: analytics.event_stats(e) for e in past},
        clashes=event_service.clashes_for(event),
        timeline=activity.timeline(event),
    )


@bp.route("/events/<int:event_id>/decide", methods=["POST"])
@role_required(C.FACULTY)
def decide(event_id):
    event = db.get_or_404(Event, event_id)
    decision = request.form.get("decision")
    remarks = request.form.get("remarks", "")
    target = {"approve": C.APPROVED, "reject": C.REJECTED}.get(decision)
    if target is None:
        flash("Choose approve or reject.", "danger")
        return redirect(url_for("faculty.review", event_id=event.id))
    try:
        event_service.change_status(event, target, current_user, remarks)
        flash("Event approved. Logistics checklist created." if target == C.APPROVED
              else "Event rejected. The organizer has been notified.",
              "success" if target == C.APPROVED else "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
        return redirect(url_for("faculty.review", event_id=event.id))
    return redirect(url_for("faculty.proposals"))


@bp.route("/events/<int:event_id>/publish", methods=["POST"])
@role_required(C.FACULTY)
def publish(event_id):
    event = db.get_or_404(Event, event_id)
    try:
        event_service.change_status(event, C.PUBLISHED, current_user)
        flash("Event published.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return redirect(url_for("faculty.report", event_id=event.id))


@bp.route("/events/<int:event_id>/complete", methods=["POST"])
@role_required(C.FACULTY)
def complete(event_id):
    event = db.get_or_404(Event, event_id)
    try:
        event_service.change_status(event, C.COMPLETED, current_user)
        flash("Event marked as completed.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return redirect(url_for("faculty.report", event_id=event.id))


@bp.route("/events/<int:event_id>/schedule/edit", methods=["GET", "POST"])
@role_required(C.FACULTY)
def schedule_edit(event_id):
    """The Department adjusts, adds or removes sessions of a live event directly."""
    event = db.get_or_404(Event, event_id)
    if not session_service.can_adjust_live(event, current_user):
        flash("Only approved or published events can be adjusted here.", "warning")
        return redirect(url_for("faculty.report", event_id=event.id))
    if request.method == "POST":
        try:
            changed = session_service.update_live_schedule(event, current_user, request.form)
            flash("Schedule updated. The organizer has been notified." if changed
                  else "Nothing was changed.", "success" if changed else "info")
            return redirect(url_for("faculty.report", event_id=event.id))
        except ServiceError as exc:
            flash(exc.message, "danger")
        rows = session_service.rows_from_form(request.form)
    else:
        rows = session_service.rows_from_event(event)
    return render_template("shared/schedule_edit.html", event=event, session_rows=rows,
                           can_add_remove=True,
                           back_url=url_for("faculty.report", event_id=event.id))


@bp.route("/events")
@role_required(C.FACULTY)
def monitor():
    status = request.args.get("status", "")
    query = Event.query
    if status in C.EVENT_STATUSES:
        query = query.filter_by(status=status)
    rows = [(e, analytics.event_stats(e)) for e in
            query.order_by(Event.event_date.desc()).all()]
    return render_template("faculty/monitor.html", rows=rows, status=status)


@bp.route("/events/<int:event_id>/report")
@role_required(C.FACULTY)
def report(event_id):
    event = db.get_or_404(Event, event_id)
    registrations = Registration.query.filter_by(event_id=event.id) \
        .order_by(Registration.created_at).all()
    return render_template(
        "faculty/report.html", event=event, stats=analytics.event_stats(event),
        attendance=attendance_service.attendance_summary(event),
        format_duration=attendance_service.format_duration,
        readiness=logistics_service.readiness_summary(event),
        registrations=registrations, now_local=now(),
        timeline=activity.timeline(event),
        feedback=feedback_service.summary(event),
        issued=sorted(event.certificates, key=lambda c: (c.student.name.lower(), c.issued_at)),
    )


@bp.route("/announcements", methods=["GET", "POST"])
@role_required(C.FACULTY)
def announcements():
    if request.method == "POST":
        event_id = request.form.get("event_id", type=int)
        event = db.session.get(Event, event_id) if event_id else None
        try:
            create_announcement(current_user, request.form.get("title"),
                                request.form.get("message"), event,
                                request.form.get("audience", "all"))
            flash("Announcement published.", "success")
            return redirect(url_for("faculty.announcements"))
        except ServiceError as exc:
            flash(exc.message, "danger")
    events = Event.query.filter(Event.status == C.PUBLISHED) \
        .order_by(Event.event_date.desc()).all()
    from app.models import Announcement
    items = Announcement.query.order_by(Announcement.created_at.desc()).limit(30).all()
    event_options = [(e.id, e.title) for e in events]
    return render_template("faculty/announcements.html", event_options=event_options, items=items)


@bp.route("/clubs")
@role_required(C.FACULTY)
def clubs():
    return render_template("faculty/clubs.html", rows=analytics.club_overview())


# ---------------------------------------------------------------------------
# Organizer account (the Department manages the ONE Organizer account)
# ---------------------------------------------------------------------------
@bp.route("/organizer-account", methods=["GET", "POST"])
@role_required(C.FACULTY)
def organizer_account():
    account = accounts.managed_account(C.ORGANIZER)
    errors = {}
    revealed = None
    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "create":
                accounts.create_staff_account(
                    current_user, C.ORGANIZER, request.form.get("username"),
                    request.form.get("email"), request.form.get("password"),
                    request.form.get("name"))
                flash("Organizer account created.", "success")
            elif action == "details":
                accounts.update_staff_details(current_user, C.ORGANIZER,
                                              request.form.get("username"), request.form.get("email"))
                flash("Organizer username and email updated.", "success")
            elif action == "password":
                accounts.set_staff_password(current_user, C.ORGANIZER,
                                            request.form.get("new_password"),
                                            request.form.get("confirm_password"))
                flash("Organizer password changed. They will be asked to choose their own at the next sign-in.",
                      "success")
            elif action == "reset":
                _acc, revealed = accounts.reset_staff_password(current_user, C.ORGANIZER)
            elif action in ("activate", "deactivate"):
                accounts.set_staff_active(current_user, C.ORGANIZER, action == "activate")
                flash("Organizer access activated." if action == "activate"
                      else "Organizer access deactivated.", "success")
            else:
                abort(400)
            if revealed is None:
                return redirect(url_for("faculty.organizer_account"))
        except ServiceError as exc:
            flash(exc.message, "danger")
            errors["form"] = exc.message
        account = accounts.managed_account(C.ORGANIZER)
    return render_template(
        "faculty/organizer_account.html", account=account, revealed=revealed,
        history=audit.history_for(account) if account else [], errors=errors,
        logistics_account=accounts.managed_account(C.LOGISTICS),
        form=request.form if request.method == "POST" else {},
    ), (400 if errors else 200)


# ---------------------------------------------------------------------------
# Student queries: the Department reads everything and moderates, never replies
# ---------------------------------------------------------------------------
@bp.route("/queries")
@role_required(C.FACULTY)
def queries():
    view = request.args.get("view", "")
    status = request.args.get("status", "")
    category = request.args.get("category", "")
    q = (request.args.get("q") or "").strip()[:80]
    page = request.args.get("page", 1, type=int)
    pagination = query_service.search(status, category, q, view).paginate(
        page=page, per_page=20, error_out=False)
    return render_template("faculty/queries.html", pagination=pagination, view=view,
                           status=status, category=category, q=q,
                           overview=query_service.overview())


@bp.route("/queries/<int:query_id>")
@role_required(C.FACULTY)
def query_detail(query_id):
    query = db.get_or_404(StudentQuery, query_id)
    organizer = accounts.managed_account(C.ORGANIZER)
    return render_template(
        "faculty/query_detail.html", query=query, organizer=organizer,
        context=query_service.linked_context(query),
        student_history=query_service.moderation_counts(query.student),
        organizer_history=query_service.moderation_counts(organizer),
    )


@bp.route("/queries/<int:query_id>/moderate", methods=["POST"])
@role_required(C.FACULTY)
def query_moderate(query_id):
    query = db.get_or_404(StudentQuery, query_id)
    action = request.form.get("action")
    reason = request.form.get("reason", "")
    about = request.form.get("about", C.ABOUT_BOTH)
    try:
        if action == "warn":
            query_service.warn(query, current_user, about, reason)
            flash("Warning sent.", "success")
        elif action == "suspend":
            query_service.suspend(query, current_user, reason, about,
                                  share_reason=request.form.get("share_reason") == "1")
            flash("Conversation suspended. Neither side can add messages.", "info")
        elif action == "restore":
            query_service.restore(query, current_user, reason)
            flash("Conversation restored. Both sides can reply again.", "success")
        elif action == "review":
            query_service.review_report(query, current_user, reason)
            flash("Report marked as reviewed.", "success")
        elif action == "block":
            query_service.block_student(query.student, current_user, reason, query)
            flash("The student can no longer raise new queries.", "info")
        elif action == "unblock":
            query_service.unblock_student(query.student, current_user, query)
            flash("The student can raise queries again.", "success")
        else:
            flash("Choose an action.", "danger")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return redirect(url_for("faculty.query_detail", query_id=query.id))


@bp.route("/certificates/<int:cert_id>/revoke", methods=["POST"])
@role_required(C.FACULTY)
def certificate_revoke(cert_id):
    from app.models import Certificate
    certificate = db.get_or_404(Certificate, cert_id)
    try:
        cert_service.revoke(certificate, current_user, request.form.get("reason", ""))
        flash(f"Certificate {certificate.cert_code} revoked. The student and the organizer "
              "can see why.", "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return redirect(url_for("faculty.report", event_id=certificate.event_id))
