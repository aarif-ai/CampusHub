"""Certificate issuing and PDF generation."""
import io
import secrets

import qrcode
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from app import constants as C
from app.extensions import db
from app.models import Attendance, Certificate, Event
from app.services import achievements, activity
from app.services.errors import ServiceError
from app.services.notifications import notify
from app.utils import now

NAVY = HexColor("#12263f")
GOLD = HexColor("#a67c2d")
GREY = HexColor("#5b6675")
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_cert_code() -> str:
    while True:
        suffix = "".join(secrets.choice(_ALPHABET) for _ in range(8))
        code = f"CERT-{now().year}-{suffix}"
        if not Certificate.query.filter_by(cert_code=code).first():
            return code


def active_certificate(student_id: int, event_id: int, cert_type: str, award_name: str = ""):
    """The student's current (not revoked) certificate of this type, or None."""
    return Certificate.query.filter_by(
        student_id=student_id, event_id=event_id, cert_type=cert_type, award_name=award_name,
        revoked_at=None).first()


def issue_certificates(event: Event, issuer) -> int:
    """Issue a certificate to every eligible attendee who does not have one yet.

    The event must be completed and every exit time must be known. Eligible
    means a verified student who spent at least ``event.min_attendance_percent``
    of the event inside (or who checked in before exit scans existed).
    Returns the number of new certificates.
    """
    from app.services.attendance import attendance_summary
    is_owner = issuer.role == C.ORGANIZER and event.organizer_id == issuer.id
    if not (is_owner or issuer.role == C.FACULTY):
        raise ServiceError("You cannot issue certificates for this event.", "forbidden")
    if event.status != C.COMPLETED:
        raise ServiceError("Certificates can only be issued after the event is marked completed.",
                           "invalid_state")

    attendees = Attendance.query.filter_by(event_id=event.id).all()
    if not attendees:
        raise ServiceError("No attendance has been recorded yet.", "no_attendance")

    summary = attendance_summary(event)
    missing = summary["counts"][C.ATT_EXIT_MISSING]
    if missing:
        raise ServiceError(f"{missing} student{'s have' if missing != 1 else ' has'} no exit time. "
                           "Enter the missing exits on the Attendance tab first, so everyone's "
                           "time is complete.", "exit_missing")
    eligible_ids = {row["attendance"].id for row in summary["rows"]
                    if row["state"] in (C.ATT_ELIGIBLE, C.ATT_LEGACY)}

    from app.services.certificate_templates import issuing_config
    design = issuing_config(event)   # raises if a custom design is not approved

    created = 0
    attendees = [a for a in attendees if a.id in eligible_ids and a.student.is_verified]
    for attendance in attendees:
        exists = active_certificate(attendance.student_id, event.id, C.CERT_PARTICIPATION)
        if exists:
            continue
        db.session.add(Certificate(
            cert_code=generate_cert_code(),
            student_id=attendance.student_id,
            event_id=event.id,
            issued_by_id=issuer.id,
            template_snapshot=design,
        ))
        db.session.flush()
        notify(attendance.student,
               f"Your certificate for '{event.title}' is ready to download.",
               "/student/certificates")
        created += 1
        db.session.flush()
    db.session.flush()
    for attendance in attendees:
        achievements.evaluate_student(attendance.student)
    if created:
        activity.log(event, issuer, C.ACT_CERTIFICATES_ISSUED,
                     f"{created} certificate{'s' if created != 1 else ''}")
    db.session.commit()
    return created


# ---------------------------------------------------------------------------
# Hand-picked awards: Appreciation, Merit and custom awards
# ---------------------------------------------------------------------------
def _require_issuer(event, issuer) -> None:
    is_owner = issuer.role == C.ORGANIZER and event.organizer_id == issuer.id
    if not (is_owner or issuer.role == C.FACULTY):
        raise ServiceError("You cannot issue certificates for this event.", "forbidden")
    if event.status != C.COMPLETED:
        raise ServiceError("Certificates can only be issued after the event is marked completed.",
                           "invalid_state")


def award_candidates(event) -> list[dict]:
    """Everyone the Organizer may hand an award to: verified students with a
    confirmed registration or an approved volunteer role for this event."""
    from app.models import Registration, VolunteerApplication, VolunteerOpportunity
    from app.services.attendance import student_attendance
    rows: dict[int, dict] = {}
    registrations = Registration.query.filter_by(event_id=event.id, status=C.REG_CONFIRMED).all()
    for registration in registrations:
        rows[registration.student_id] = {
            "student": registration.student, "registration": registration,
            "attendance": student_attendance(registration), "volunteer": None}
    volunteers = (VolunteerApplication.query.join(VolunteerOpportunity)
                  .filter(VolunteerOpportunity.event_id == event.id,
                          VolunteerApplication.status == C.APP_APPROVED).all())
    for application in volunteers:
        row = rows.setdefault(application.student_id, {
            "student": application.student, "registration": None, "attendance": None,
            "volunteer": None})
        row["volunteer"] = application.assignment or application.opportunity.title
    active = Certificate.query.filter_by(event_id=event.id, revoked_at=None).all()
    for row in rows.values():
        row["certificates"] = [c for c in active if c.student_id == row["student"].id]
    result = [r for r in rows.values()
              if r["student"].role == C.STUDENT and r["student"].is_verified]
    # Volunteers first (the usual Appreciation candidates), then by name.
    result.sort(key=lambda r: (r["volunteer"] is None, r["student"].name.lower()))
    return result


def issue_awards(event, issuer, student_ids, cert_type: str, achievement: str = "",
                 award_name: str = "") -> tuple[int, list[str]]:
    """Issue a hand-picked certificate to each chosen student. Returns
    ``(number issued, names skipped because they already hold one)``."""
    from app.models import User
    _require_issuer(event, issuer)
    if cert_type not in C.CERT_AWARD_TYPES:
        raise ServiceError("Choose Appreciation, Merit or a custom award.", "validation")
    achievement = " ".join((achievement or "").split())
    award_name = " ".join((award_name or "").split()) if cert_type == C.CERT_CUSTOM else ""
    if cert_type == C.CERT_CUSTOM and not 3 <= len(award_name) <= 60:
        raise ServiceError("Name the award (3 to 60 characters), e.g. Best Speaker Award.",
                           "validation")
    if cert_type == C.CERT_MERIT and not 3 <= len(achievement) <= 120:
        raise ServiceError("Say what the Merit certificate is for (3 to 120 characters), "
                           "e.g. securing First Prize.", "validation")
    if len(achievement) > 120:
        raise ServiceError("Keep the achievement under 120 characters.", "validation")
    allowed = {row["student"].id for row in award_candidates(event)}
    chosen = {int(s) for s in student_ids if str(s).isdigit()}
    if not chosen:
        raise ServiceError("Tick at least one student.", "validation")
    if not chosen <= allowed:
        raise ServiceError("Certificates can only go to verified students who registered for "
                           "or volunteered at this event.", "validation")

    from app.services.certificate_templates import issuing_config
    design = issuing_config(event)   # raises if a custom design is not approved
    created, skipped, names = 0, [], []
    for student in User.query.filter(User.id.in_(chosen)).order_by(User.name).all():
        if active_certificate(student.id, event.id, cert_type, award_name) is not None:
            skipped.append(student.name)
            continue
        certificate = Certificate(
            cert_code=generate_cert_code(), student_id=student.id, event_id=event.id,
            issued_by_id=issuer.id, template_snapshot=design, cert_type=cert_type,
            award_name=award_name, achievement=achievement or None)
        db.session.add(certificate)
        db.session.flush()
        notify(student, f"You have been awarded a {certificate.title} for '{event.title}'.",
               "/student/certificates")
        achievements.evaluate_student(student)
        created += 1
        names.append(student.name)
    if created:
        label = award_name or C.CERT_TYPE_LABELS[cert_type]
        note = f"{created} {label} certificate{'s' if created != 1 else ''}: {', '.join(names)}"
        if achievement:
            note += f" ({achievement})"
        activity.log(event, issuer, C.ACT_CERTIFICATES_ISSUED, note)
        from app.services import audit
        audit.record(issuer, "certificate.awarded", reason=f"Event #{event.id}: {note}")
    db.session.commit()
    return created, skipped


def revoke(certificate, actor, reason: str) -> None:
    """Withdraw a certificate issued by mistake. It stays on record, and the
    public verification page shows it as revoked."""
    event = certificate.event
    is_owner = actor.role == C.ORGANIZER and event.organizer_id == actor.id
    if not (is_owner or actor.role == C.FACULTY):
        raise ServiceError("You cannot revoke this certificate.", "forbidden")
    if certificate.is_revoked:
        raise ServiceError("This certificate is already revoked.", "invalid_state")
    reason = " ".join((reason or "").split())
    if len(reason) < 5:
        raise ServiceError("Give a reason for revoking (at least 5 characters).", "reason_required")
    certificate.revoked_at = now()
    certificate.revoked_by_id = actor.id
    certificate.revoke_reason = reason[:500]
    note = f"{certificate.student.name}: {certificate.title} {certificate.cert_code}. {reason}"
    activity.log(event, actor, C.ACT_CERTIFICATE_REVOKED, note)
    from app.services import audit
    audit.record(actor, "certificate.revoked", certificate.student, f"Event #{event.id}: {note}")
    notify(certificate.student, f"Your {certificate.title} for '{event.title}' "
           f"({certificate.cert_code}) was revoked. Reason: {reason}"[:300], "/student/certificates")
    db.session.commit()


def _hex(value: str):
    return HexColor(value)


def _draw_image(pdf, filename, x, y, max_w, max_h, align="center"):
    """Draw a stored template image scaled into the box; skip it if missing."""
    from app.services.certificate_templates import asset_path
    path = asset_path(filename)
    if path is None:
        return False
    reader = ImageReader(str(path))
    iw, ih = reader.getSize()
    scale = min(max_w / iw, max_h / ih)
    w, h = iw * scale, ih * scale
    left = {"center": x - w / 2, "left": x, "right": x - w}[align]
    pdf.drawImage(reader, left, y, w, h, mask="auto")
    return True


def render_certificate(config: dict | None, *, student_name: str, event: Event, cert_code: str,
                       issued_at, verify_url: str, issuer=None,
                       cert_type: str = C.CERT_PARTICIPATION, award_name: str = "",
                       achievement: str | None = None) -> bytes:
    """Draw a landscape A4 certificate from a template ``config``
    (``None`` = the default CollegeHub design) and return PDF bytes."""
    from app.services.certificate_templates import fill
    from app.utils import certificate_wording
    title, body_text = certificate_wording(config, cert_type, award_name=award_name)
    config = {**C.DEFAULT_CERTIFICATE_CONFIG, **(config or {}), "title": title, "body": body_text}
    _label, primary_hex, accent_hex = C.CERTIFICATE_THEMES.get(
        config["theme"], C.CERTIFICATE_THEMES["navy_gold"])
    primary, accent = _hex(primary_hex), _hex(accent_hex)

    width, height = landscape(A4)
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(width, height))
    pdf.setTitle(f"{config['title']} - {event.title}")
    pdf.setAuthor("CollegeHub")

    # Background image, or the default double border
    if not _draw_image(pdf, config.get("background"), width / 2, 0, width, height):
        pdf.setStrokeColor(primary)
        pdf.setLineWidth(3)
        pdf.rect(24, 24, width - 48, height - 48)
        pdf.setStrokeColor(accent)
        pdf.setLineWidth(1)
        pdf.rect(34, 34, width - 68, height - 68)

    _draw_image(pdf, config.get("logo_left"), 60, height - 125, 80, 80, align="left")
    _draw_image(pdf, config.get("logo_right"), width - 60, height - 125, 80, 80, align="right")

    centre = width / 2
    pdf.setFillColor(primary)
    pdf.setFont("Helvetica-Bold", 20)
    pdf.drawCentredString(centre, height - 88, "CollegeHub")
    pdf.setFillColor(GREY)
    pdf.setFont("Helvetica", 10)
    pdf.drawCentredString(centre, height - 104, "COLLEGE EVENT, ENGAGEMENT AND OPERATIONS PLATFORM")

    title_size = 38
    while stringWidth(config["title"], "Times-Bold", title_size) > width - 200 and title_size > 22:
        title_size -= 1
    pdf.setFillColor(primary)
    pdf.setFont("Times-Bold", title_size)
    pdf.drawCentredString(centre, height - 165, config["title"])
    pdf.setStrokeColor(accent)
    pdf.setLineWidth(1.5)
    pdf.line(centre - 90, height - 180, centre + 90, height - 180)

    if config.get("intro"):
        pdf.setFillColor(GREY)
        pdf.setFont("Times-Italic", 15)
        pdf.drawCentredString(centre, height - 215, config["intro"])

    # Student name, shrunk to fit the page if it is long
    size = 34
    while stringWidth(student_name, "Times-BoldItalic", size) > width - 140 and size > 16:
        size -= 1
    pdf.setFillColor(primary)
    pdf.setFont("Times-BoldItalic", size)
    pdf.drawCentredString(centre, height - 258, student_name)

    values = {
        "student_name": student_name, "event_title": event.title,
        "event_date": event.event_date.strftime("%d %B %Y"), "venue": event.venue,
        "club": event.club.name if event.club else "CollegeHub",
        "award_name": award_name or "",
        "achievement": achievement or (C.CERT_DEFAULT_ACHIEVEMENT
                                      if cert_type == C.CERT_APPRECIATION else ""),
    }
    body = " ".join(fill(config["body"], values).split())   # tidy an empty {achievement}
    pdf.setFillColor(GREY)
    pdf.setFont("Times-Roman", 15)
    y = height - 292
    for line in simpleSplit(body, "Times-Roman", 15, width - 180)[:4]:
        pdf.drawCentredString(centre, y, line)
        y -= 21

    # Footer: verification QR and certificate ID on the left
    qr_img = qrcode.make(verify_url)
    qr_buf = io.BytesIO()
    qr_img.save(qr_buf, format="PNG")
    qr_buf.seek(0)
    pdf.drawImage(ImageReader(qr_buf), 64, 70, 58, 58)
    pdf.setFillColor(GREY)
    pdf.setFont("Helvetica", 7)
    pdf.drawCentredString(93, 62, "Scan to verify")
    pdf.setFont("Helvetica", 9)
    pdf.drawString(132, 104, f"Certificate ID: {cert_code}")
    pdf.drawString(132, 90, f"Issued on: {issued_at.strftime('%d %B %Y')}")

    signatories = config.get("signatories") or []
    if not signatories:      # default design: the issuer, without an image
        signer = issuer or event.organizer
        role = C.ROLE_LABELS.get(signer.role, "Organizer") if signer else "Organizer"
        signatories = [{"name": signer.name if signer else "", "image": None,
                        "designation": f"Authorized by {role}, CollegeHub"}]
    left_edge, right_edge = 330, width - 60
    slot_w = (right_edge - left_edge) / len(signatories)
    for index, slot in enumerate(signatories):
        x = left_edge + slot_w * (index + 0.5)
        line_w = min(170, slot_w - 20)
        _draw_image(pdf, slot.get("image"), x, 96, line_w, 46)
        pdf.setStrokeColor(primary)
        pdf.setLineWidth(0.8)
        pdf.line(x - line_w / 2, 92, x + line_w / 2, 92)
        pdf.setFillColor(primary)
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawCentredString(x, 78, slot.get("name") or "")
        pdf.setFillColor(GREY)
        pdf.setFont("Helvetica", 8.5)
        pdf.drawCentredString(x, 65, (slot.get("designation") or "")[:60])

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def certificate_pdf(certificate: Certificate, verify_url: str) -> bytes:
    """The PDF for an issued certificate, in the design it was issued with."""
    return render_certificate(
        certificate.template_snapshot, student_name=certificate.student.name,
        event=certificate.event, cert_code=certificate.cert_code,
        issued_at=certificate.issued_at, verify_url=verify_url, issuer=certificate.issued_by,
        cert_type=certificate.cert_type, award_name=certificate.award_name,
        achievement=certificate.achievement)


PREVIEW_SAMPLES = {
    C.CERT_PARTICIPATION: ("", None),
    C.CERT_APPRECIATION: ("", "volunteering at the registration desk"),
    C.CERT_MERIT: ("", "securing First Prize"),
    C.CERT_CUSTOM: ("Best Speaker Award", "For an outstanding closing argument."),
}


def preview_pdf(event: Event, config: dict | None, verify_url: str,
                cert_type: str = C.CERT_PARTICIPATION) -> bytes:
    """A sample certificate with a placeholder name, for checking a design."""
    from app.services.certificate_templates import resolve_signatures
    if config is not None:
        config, _missing = resolve_signatures(config)
    if cert_type not in C.CERT_TYPES:
        cert_type = C.CERT_PARTICIPATION
    award_name, achievement = PREVIEW_SAMPLES[cert_type]
    return render_certificate(config, student_name="Sample Student Name", event=event,
                              cert_code="CERT-PREVIEW", issued_at=now(),
                              verify_url=verify_url, cert_type=cert_type,
                              award_name=award_name, achievement=achievement)
