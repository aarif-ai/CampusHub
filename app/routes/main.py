"""Public pages: landing, event discovery, certificate verification, files."""
from pathlib import Path

from flask import (
    Blueprint, abort, flash, jsonify, redirect, render_template, request,
    send_from_directory, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import constants as C
from app.extensions import db
from app.models import (
    Announcement, Certificate, Club, Event, EventDocument, Notification,
    QueryMessage, Registration, VolunteerOpportunity,
)
from app.decorators import role_required
from app.services import certificate_templates as template_service
from app.services import documents as doc_service
from app.services import queries as query_service
from app.services.errors import ServiceError
from app.utils import now

bp = Blueprint("main", __name__)


@bp.route("/")
def landing():
    today = now().date()
    upcoming = (
        Event.query.filter(Event.status == C.PUBLISHED, Event.event_date >= today)
        .order_by(Event.event_date, Event.start_time).limit(3).all()
    )
    clubs = Club.query.order_by(Club.name).limit(6).all()
    opportunities = (
        VolunteerOpportunity.query.join(Event, isouter=True)
        .filter(VolunteerOpportunity.is_open.is_(True),
                or_(Event.status == C.PUBLISHED, VolunteerOpportunity.event_id.is_(None)))
        .order_by(VolunteerOpportunity.created_at.desc()).limit(3).all()
    )
    return render_template("public/landing.html", upcoming=upcoming,
                           clubs=clubs, opportunities=opportunities)


@bp.route("/dashboard")
@login_required
def dashboard():
    from app import home_endpoint
    return redirect(url_for(home_endpoint(current_user)))


@bp.route("/events")
def events():
    """Public discovery: published events only."""
    q = (request.args.get("q") or "").strip()[:80]
    category = request.args.get("category", "")
    club_id = request.args.get("club", type=int)
    when = request.args.get("when", "upcoming")
    page = request.args.get("page", 1, type=int)

    query = Event.query.filter(Event.status.in_(C.PUBLIC_STATUSES))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Event.title.ilike(like), Event.description.ilike(like),
                                 Event.venue.ilike(like)))
    if category in C.CATEGORIES:
        query = query.filter(Event.category == category)
    if club_id:
        query = query.filter(Event.club_id == club_id)
    today = now().date()
    if when == "past":
        query = query.filter(Event.event_date < today).order_by(Event.event_date.desc())
    elif when == "all":
        query = query.order_by(Event.event_date.desc())
    else:
        when = "upcoming"
        query = query.filter(Event.event_date >= today).order_by(Event.event_date, Event.start_time)

    pagination = query.paginate(page=page, per_page=9, error_out=False)
    return render_template(
        "public/events.html", pagination=pagination, events=pagination.items,
        q=q, category=category, club_id=club_id, when=when,
        clubs=Club.query.order_by(Club.name).all(),
    )


def _can_preview(event: Event) -> bool:
    """Non-published events are visible only to people involved with them."""
    if not current_user.is_authenticated:
        return False
    if current_user.role == C.FACULTY:
        return True
    if current_user.role == C.ORGANIZER:
        return event.organizer_id == current_user.id
    if current_user.role == C.LOGISTICS:
        return event.status in (C.APPROVED, C.PUBLISHED)
    return False


@bp.route("/events/<int:event_id>")
def event_detail(event_id):
    event = db.get_or_404(Event, event_id)
    if not event.is_public and not _can_preview(event):
        abort(404)
    registration = None
    if current_user.is_authenticated and current_user.role == C.STUDENT:
        registration = Registration.query.filter_by(
            student_id=current_user.id, event_id=event.id).first()
    announcements = (
        Announcement.query.filter_by(event_id=event.id)
        .filter(Announcement.audience.in_(["all", "students"]))
        .order_by(Announcement.created_at.desc()).limit(3).all()
        if event.is_public else []
    )
    opportunities = [o for o in event.opportunities if o.is_open] \
        if event.status == C.PUBLISHED else []
    return render_template(
        "public/event_detail.html", event=event, registration=registration,
        announcements=announcements, opportunities=opportunities,
        block_reason=event.registration_block_reason(),
        can_ask=event.is_public or _can_preview(event),
    )


@bp.route("/verify")
def verify_lookup():
    """The footer's 'Verify a certificate' box: go to that certificate's page."""
    code = "".join((request.args.get("code") or "").split()).upper()[:40]
    if not code:
        return render_template("public/verify.html", certificate=None, code="", lookup=True)
    return redirect(url_for("main.verify_certificate", code=code))


@bp.route("/verify/<code>")
def verify_certificate(code):
    certificate = Certificate.query.filter_by(cert_code=code.strip().upper()).first()
    return render_template("public/verify.html", certificate=certificate, code=code), (
        200 if certificate else 404
    )


@bp.route("/media/covers/<path:filename>")
def cover(filename):
    """Event cover images are public (they appear on the public event pages)."""
    return send_from_directory(doc_service.cover_directory(), filename, max_age=3600)


@bp.route("/media/avatars/<path:filename>")
@login_required
def avatar(filename):
    """Profile photos are only shown to signed-in users."""
    return send_from_directory(doc_service.avatar_directory(), filename, max_age=3600)


@bp.route("/media/certificate-assets/<filename>")
@role_required(C.ORGANIZER, C.FACULTY)
def certificate_asset(filename):
    """Certificate logos and e-signatures: never public, staff who design or
    approve certificates only. Students only ever see them inside a PDF."""
    path = template_service.asset_path(filename)
    if path is None:
        abort(404)
    response = send_from_directory(path.parent, path.name, max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.route("/account/signature", methods=["GET", "POST"])
@role_required(C.ORGANIZER, C.FACULTY)
def signature():
    """The signed-in Organizer's or Department member's own e-signature."""
    if request.method == "POST":
        try:
            if request.form.get("action") == "remove":
                template_service.remove_signature(current_user)
                flash("Your e-signature was removed. Certificates already approved or "
                      "issued keep the old one.", "info")
            else:
                template_service.set_signature(current_user, request.files.get("signature"))
                flash("E-signature saved.", "success")
        except ServiceError as exc:
            flash(exc.message, "danger")
        return redirect(url_for("main.signature"))
    return render_template("shared/signature.html")


@bp.route("/documents/<int:document_id>")
@login_required
def document_download(document_id):
    """Official PDFs are private: only the owning organizer, faculty and logistics."""
    document = db.get_or_404(EventDocument, document_id)
    event = document.event
    allowed = (
        current_user.role in (C.FACULTY, C.LOGISTICS)
        or (current_user.role == C.ORGANIZER and event.organizer_id == current_user.id)
    )
    if not allowed:
        abort(403)
    path = doc_service.absolute_path(document.file_path)
    if not Path(path).exists():
        abort(404)
    return send_from_directory(
        path.parent, path.name, as_attachment=True,
        download_name=document.original_filename, mimetype="application/pdf",
    )


@bp.route("/queries/messages/<int:message_id>/attachment")
@login_required
def query_attachment(message_id):
    """A file attached to a query message: private to the student who owns
    the thread, the Organizer and the Department."""
    message = db.get_or_404(QueryMessage, message_id)
    if not query_service.can_view(message.query_, current_user):
        abort(403)
    path = query_service.attachment_path(message)
    if path is None:
        abort(404)
    response = send_from_directory(path.parent, path.name, as_attachment=True,
                                   download_name=message.attachment_name or path.name)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.route("/notifications")
@login_required
def notifications():
    items = Notification.query.filter_by(user_id=current_user.id) \
        .order_by(Notification.created_at.desc()).limit(50).all()
    return render_template("shared/notifications.html", items=items)


@bp.route("/notifications/read", methods=["POST"])
@login_required
def notifications_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False) \
        .update({"is_read": True})
    db.session.commit()
    return redirect(url_for("main.notifications"))


@bp.route("/faculty/", defaults={"rest": ""}, methods=["GET", "POST"])
@bp.route("/faculty/<path:rest>", methods=["GET", "POST"])
def old_faculty_urls(rest):
    """The Department area used to live under /faculty. Old bookmarks and
    links in old notifications are sent to the new address."""
    target = f"/department/{rest}"
    if request.query_string:
        target += "?" + request.query_string.decode("utf-8", "ignore")
    return redirect(target, code=308 if request.method != "GET" else 301)


@bp.route("/healthz")
def health():
    """Used by hosting platforms to check the app is up."""
    db.session.execute(db.text("SELECT 1"))
    return jsonify(status="ok")
