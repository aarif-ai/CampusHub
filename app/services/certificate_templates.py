"""Custom certificate designs and staff e-signatures.

* The organizer designs a template per event: title, wording (with a fixed
  set of placeholders), colour theme, logos, optional background and up to
  three signatures.
* Signatures: the organizer's own and Department members' own e-signatures come
  from their profiles; outside signatories (HOD, Principal ...) are uploaded
  by the organizer and vouched for by the Department when it approves the template.
* The Department approves the template. Editing an approved template sends it back
  for approval; the last approved version stays usable meanwhile.
* Each certificate stores the approved design it was issued with, so later
  edits never change it. Once certificates exist the template is locked.

Images live in a private folder (never under ``static``) and are re-encoded
as PNG with Pillow, which also rejects anything that is not a real image.
"""
import re
import uuid
from pathlib import Path

from flask import current_app
from PIL import Image, ImageChops, UnidentifiedImageError

from app import constants as C
from app.extensions import db
from app.models import CertificateTemplate, User
from app.services import activity, audit
from app.services.errors import ServiceError
from app.services.notifications import notify
from app.utils import now

_ASSET_NAME = re.compile(r"^[0-9a-f]{32}\.png$")
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
# kind: (max bytes, max width, max height)
_ASSET_LIMITS = {
    "signature": (1 * 1024 * 1024, 900, 300),
    "logo": (2 * 1024 * 1024, 600, 600),
    "background": (3 * 1024 * 1024, 2400, 1700),
}


# ---------------------------------------------------------------------------
# Private image store
# ---------------------------------------------------------------------------
def asset_directory() -> Path:
    folder = Path(current_app.config["UPLOAD_FOLDER"]) / "certificate-assets"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def asset_path(filename: str | None) -> Path | None:
    """Absolute path of a stored asset, or None if the name is not ours or
    the file is gone (e.g. wiped by a free host's ephemeral disk)."""
    if not filename or not _ASSET_NAME.match(filename):
        return None
    path = asset_directory() / filename
    return path if path.is_file() else None


def _remove_white_background(image: Image.Image) -> Image.Image:
    """Make near-white pixels transparent, so a signature photographed on
    paper sits cleanly on the certificate."""
    image = image.convert("RGBA")
    # Brightness above 230 (of 255) counts as paper: make it fully transparent.
    paper = image.convert("L").point(lambda value: 0 if value > 230 else 255)
    image.putalpha(ImageChops.multiply(image.getchannel("A"), paper))
    return image


def save_asset(file_storage, kind: str) -> str:
    """Validate an uploaded image and store it as a new PNG. Returns its name.
    Files are never overwritten, so approved templates keep their images."""
    max_bytes, max_w, max_h = _ASSET_LIMITS[kind]
    if file_storage is None or not file_storage.filename:
        raise ServiceError("Choose an image to upload.", "validation")
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in ("png", "jpg", "jpeg", "webp"):
        raise ServiceError("Images must be PNG, JPG or WEBP.", "validation")
    data = file_storage.stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ServiceError(f"That image is too large (maximum {max_bytes // (1024 * 1024)} MB).",
                           "validation")
    try:
        from io import BytesIO
        with Image.open(BytesIO(data)) as probe:
            probe.verify()
        image = Image.open(BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, ValueError):
        raise ServiceError("That file is not a valid image.", "validation")

    if kind == "signature":
        has_alpha = image.mode in ("RGBA", "LA") or "transparency" in image.info
        image = image.convert("RGBA") if has_alpha else _remove_white_background(image)
    else:
        image = image.convert("RGBA")
    image.thumbnail((max_w, max_h))
    name = f"{uuid.uuid4().hex}.png"
    image.save(asset_directory() / name, format="PNG", optimize=True)
    return name


# ---------------------------------------------------------------------------
# Staff e-signatures
# ---------------------------------------------------------------------------
def set_signature(user, file_storage) -> None:
    if user.role not in (C.ORGANIZER, C.FACULTY):
        raise ServiceError("Only the Organizer and the Department sign certificates.", "forbidden")
    user.signature_file = save_asset(file_storage, "signature")
    audit.record(user, "signature.updated", user)
    db.session.commit()


def remove_signature(user) -> None:
    # The file itself is kept: approved templates and issued certificates may use it.
    user.signature_file = None
    db.session.commit()


# ---------------------------------------------------------------------------
# Reading the form
# ---------------------------------------------------------------------------
def fill(text: str, values: dict) -> str:
    """Replace the allowed placeholders. Plain text only, never a template engine."""
    return _PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), m.group(0))), text or "")


def placeholder_errors(text: str) -> list[str]:
    unknown = sorted({p for p in _PLACEHOLDER.findall(text or "")
                      if p not in C.CERTIFICATE_PLACEHOLDERS})
    return [f"Unknown placeholder {{{p}}}." for p in unknown]


def faculty_signers():
    return (User.query.filter_by(role=C.FACULTY, account_status=C.ACCOUNT_ACTIVE)
            .order_by(User.name).all())


def config_from_form(form, files, current: dict, actor) -> tuple[dict, dict]:
    """Build a template config from the editor. Returns ``(config, errors)``."""
    errors: dict[str, str] = {}
    config = dict(C.DEFAULT_CERTIFICATE_CONFIG)

    title = (form.get("title_custom") or "").strip() if form.get("title") == "custom" \
        else (form.get("title") or "").strip()
    if not 3 <= len(title) <= 80:
        errors["title"] = "The title must be 3 to 80 characters."
    config["title"] = title

    intro = (form.get("intro") or "").strip()
    if len(intro) > 120:
        errors["intro"] = "The opening line is limited to 120 characters."
    config["intro"] = intro

    body = (form.get("body") or "").strip()
    problems = placeholder_errors(body)
    if not 10 <= len(body) <= 400:
        problems.insert(0, "The wording must be 10 to 400 characters.")
    if problems:
        errors["body"] = " ".join(problems)
    config["body"] = body

    # Wording of the hand-picked types (Appreciation, Merit, custom awards).
    types = {}
    for cert_type in C.CERT_AWARD_TYPES:
        default = C.CERT_TYPE_DEFAULT_WORDING[cert_type]
        type_title = default["title"] if cert_type == C.CERT_CUSTOM else \
            (form.get(f"type_title_{cert_type}") or "").strip() or default["title"]
        type_body = (form.get(f"type_body_{cert_type}") or "").strip() or default["body"]
        label = C.CERT_TYPE_LABELS[cert_type]
        type_problems = placeholder_errors(type_body)
        if not 3 <= len(type_title) <= 80:
            type_problems.insert(0, f"{label}: the title must be 3 to 80 characters.")
        if not 10 <= len(type_body) <= 400:
            type_problems.insert(0, f"{label}: the wording must be 10 to 400 characters.")
        if type_problems:
            errors[f"type_{cert_type}"] = " ".join(type_problems)
        types[cert_type] = {"title": type_title, "body": type_body}
    config["types"] = types

    theme = form.get("theme")
    if theme not in C.CERTIFICATE_THEMES:
        errors["theme"] = "Choose a colour theme from the list."
    config["theme"] = theme

    for key, kind in (("logo_left", "logo"), ("logo_right", "logo"), ("background", "background")):
        upload = files.get(key)
        if form.get(f"remove_{key}"):
            config[key] = None
        elif upload and upload.filename:
            try:
                config[key] = save_asset(upload, kind)
            except ServiceError as exc:
                errors[key] = exc.message
                config[key] = current.get(key)
        else:
            config[key] = current.get(key)

    faculty_ids = {u.id for u in faculty_signers()}
    previous = current.get("signatories") or []
    signatories = []
    for i in range(C.MAX_SIGNATORIES):
        kind = form.get(f"sig_kind_{i}") or ""
        if kind not in C.SIGNATORY_KINDS:
            continue
        designation = (form.get(f"sig_designation_{i}") or "").strip()
        slot = {"kind": kind, "user_id": None, "name": "", "designation": designation,
                "image": None}
        label = f"Signature {i + 1}"
        if kind == C.SIGNATORY_SELF:
            slot.update(user_id=actor.id, name=actor.name)
        elif kind == C.SIGNATORY_FACULTY:
            raw = form.get(f"sig_faculty_{i}") or ""
            user_id = int(raw) if raw.isdigit() else None
            if user_id not in faculty_ids:
                errors[f"sig_{i}"] = f"{label}: choose a Department member."
            else:
                slot.update(user_id=user_id, name=db.session.get(User, user_id).name)
        else:
            slot["name"] = (form.get(f"sig_name_{i}") or "").strip()
            if not 3 <= len(slot["name"]) <= 80:
                errors[f"sig_{i}"] = f"{label}: enter the signatory's name."
            upload = files.get(f"sig_image_{i}")
            old = previous[i] if i < len(previous) else {}
            if upload and upload.filename:
                try:
                    slot["image"] = save_asset(upload, "signature")
                except ServiceError as exc:
                    errors[f"sig_{i}"] = f"{label}: {exc.message}"
            elif old.get("kind") == C.SIGNATORY_EXTERNAL and old.get("name") == slot["name"]:
                slot["image"] = old.get("image")      # keep the uploaded image
        if not 2 <= len(designation) <= 80:
            errors.setdefault(f"sig_{i}", f"{label}: enter a designation, e.g. Head of Department.")
        signatories.append(slot)
    config["signatories"] = signatories
    return config, errors


def resolve_signatures(config: dict) -> tuple[dict, list[str]]:
    """Fill in Organizer/Department signature images from their profiles.
    Returns ``(resolved_config, missing)``; ``missing`` names unsigned slots."""
    resolved = dict(config)
    slots, missing = [], []
    for slot in config.get("signatories") or []:
        slot = dict(slot)
        if slot["kind"] in (C.SIGNATORY_SELF, C.SIGNATORY_FACULTY):
            user = db.session.get(User, slot["user_id"]) if slot.get("user_id") else None
            slot["image"] = user.signature_file if user else None
        if not asset_path(slot.get("image")):
            who = slot.get("name") or "a signatory"
            hint = (" (they upload it under My e-signature)" if slot["kind"] != C.SIGNATORY_EXTERNAL
                    else " (upload their signature image)")
            missing.append(who + hint)
        slots.append(slot)
    resolved["signatories"] = slots
    return resolved, missing


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------
def is_locked(event) -> bool:
    """Issued certificates freeze the template."""
    return bool(event.certificates)


def can_edit(event, actor) -> bool:
    return (actor.role == C.ORGANIZER and event.organizer_id == actor.id
            and not is_locked(event))


def get_or_create(event) -> CertificateTemplate:
    if event.certificate_template is None:
        event.certificate_template = CertificateTemplate(
            config=dict(C.DEFAULT_CERTIFICATE_CONFIG), status=C.TPL_DRAFT)
        db.session.flush()
    return event.certificate_template


def save_draft(event, actor, config: dict) -> CertificateTemplate:
    if not (actor.role == C.ORGANIZER and event.organizer_id == actor.id):
        raise ServiceError("Only the event's organizer designs its certificate.", "forbidden")
    if is_locked(event):
        raise ServiceError("Certificates have been issued, so the design is locked.", "locked")
    template = get_or_create(event)
    template.config = config
    template.status = C.TPL_DRAFT      # any edit needs a fresh approval
    db.session.commit()
    return template


def submit(event, actor) -> CertificateTemplate:
    template = event.certificate_template
    if template is None or not (actor.role == C.ORGANIZER and event.organizer_id == actor.id):
        raise ServiceError("Save the design before submitting it.", "invalid_state")
    if is_locked(event):
        raise ServiceError("Certificates have been issued, so the design is locked.", "locked")
    resolved, missing = resolve_signatures(template.config)
    if missing:
        raise ServiceError("Every chosen signature needs an image before submitting. Missing: "
                           + "; ".join(missing) + ".", "signature_missing")
    template.config = resolved
    template.status = C.TPL_PENDING
    template.submitted_at = now()
    template.faculty_remarks = None
    audit.record(actor, "certificate_template.submitted", reason=f"Event #{event.id} '{event.title}'")
    activity.log(event, actor, C.ACT_TEMPLATE_SUBMITTED)
    for faculty in faculty_signers():
        notify(faculty, f"Certificate design for '{event.title}' is waiting for approval.",
               f"/department/certificate-templates/{template.id}")
    db.session.commit()
    return template


def _require_pending(template, actor):
    if actor.role != C.FACULTY:
        raise ServiceError("Only the Department approves certificate designs.", "forbidden")
    if template.status != C.TPL_PENDING:
        raise ServiceError("This design is not waiting for approval.", "invalid_state")


def approve(template, actor, remarks: str | None = None) -> None:
    _require_pending(template, actor)
    _resolved, missing = resolve_signatures(template.config)
    if missing:
        raise ServiceError("A signature image is missing: " + "; ".join(missing) + ".",
                           "signature_missing")
    template.approved_config = dict(template.config)
    template.status = C.TPL_APPROVED
    template.reviewed_by_id = actor.id
    template.reviewed_at = now()
    template.faculty_remarks = (remarks or "").strip()[:1000] or None
    event = template.event
    audit.record(actor, "certificate_template.approved", reason=f"Event #{event.id} '{event.title}'")
    activity.log(event, actor, C.ACT_TEMPLATE_APPROVED, template.faculty_remarks)
    notify(event.organizer, f"Certificate design for '{event.title}' was approved by {actor.name}.",
           f"/organizer/events/{event.id}?tab=certificates")
    db.session.commit()


def reject(template, actor, remarks: str) -> None:
    _require_pending(template, actor)
    remarks = (remarks or "").strip()
    if not remarks:
        raise ServiceError("Please explain what should change.", "remarks_required")
    template.status = C.TPL_REJECTED
    template.reviewed_by_id = actor.id
    template.reviewed_at = now()
    template.faculty_remarks = remarks[:1000]
    event = template.event
    audit.record(actor, "certificate_template.rejected", reason=f"Event #{event.id}: {remarks}")
    activity.log(event, actor, C.ACT_TEMPLATE_REJECTED, remarks)
    notify(event.organizer, f"{actor.name} (Department) asked for changes to the certificate design for "
           f"'{event.title}'.", f"/organizer/events/{event.id}/certificate-template")
    db.session.commit()


def issuing_config(event):
    """The design certificates are issued with: None for the default design,
    or the last approved custom design. Raises if a custom design exists but
    has never been approved."""
    template = event.certificate_template
    if template is None:
        return None
    if template.approved_config:
        return dict(template.approved_config)
    raise ServiceError("The custom certificate design has not been approved by the Department yet. "
                       "Submit it for approval (or remove it to use the default design).",
                       "template_not_approved")


def discard(event, actor) -> None:
    """Go back to the default design (only while nothing has been issued)."""
    if not (actor.role == C.ORGANIZER and event.organizer_id == actor.id):
        raise ServiceError("Only the event's organizer can change its certificate.", "forbidden")
    if is_locked(event):
        raise ServiceError("Certificates have been issued, so the design is locked.", "locked")
    if event.certificate_template is not None:
        db.session.delete(event.certificate_template)
        event.certificate_template = None
    db.session.commit()


def pending_templates():
    return (CertificateTemplate.query.filter_by(status=C.TPL_PENDING)
            .order_by(CertificateTemplate.submitted_at).all())
