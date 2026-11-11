"""Custom certificate designs, staff e-signatures, Department approval and the
design snapshot stored on every issued certificate."""
import io

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader

from app import constants as C
from app.extensions import db
from app.models import Certificate, Notification, Registration
from app.services import certificate_templates as tpl
from app.services import certificates as certs
from app.services.errors import ServiceError
from app.services.registration import generate_reg_code
from tests.conftest import attend, login, make_event


def image(name="signature.jpg", fmt="JPEG", size=(300, 100)):
    picture = Image.new("RGB", size, "white")
    ImageDraw.Draw(picture).line((20, 70, 280, 30), fill="black", width=6)
    buffer = io.BytesIO()
    picture.save(buffer, fmt)
    buffer.seek(0)
    return buffer, name


def design(**over):
    data = {"title": "Certificate of Appreciation", "intro": "This is to certify that",
            "body": "has volunteered at {event_title} on {event_date}.", "theme": "maroon",
            "sig_kind_0": "self", "sig_designation_0": "Event Organizer",
            "sig_kind_1": "external", "sig_name_1": "Prof. Asha Khan",
            "sig_designation_1": "Head of Department", "sig_image_1": image(),
            "action": "save"}
    data.update(over)
    return data


@pytest.fixture()
def event(users):
    """A completed event with one eligible, verified attendee."""
    ev = make_event(users["organizer"], C.COMPLETED, days_ahead=-1)
    reg = Registration(reg_code=generate_reg_code(ev.id), student_id=users["student"].id,
                       event_id=ev.id)
    db.session.add(reg)
    db.session.commit()
    attend(reg)
    return ev


def save(client, ev, **over):
    return client.post(f"/organizer/events/{ev.id}/certificate-template", data=design(**over),
                       content_type="multipart/form-data")


def give_signature(user):
    from werkzeug.datastructures import FileStorage
    buffer, name = image()
    tpl.set_signature(user, FileStorage(buffer, filename=name))


def pdf_text(pdf: bytes) -> str:
    return PdfReader(io.BytesIO(pdf)).pages[0].extract_text()


# ---------------------------------------------------------------------------
def test_default_design_needs_no_approval(users, event):
    assert certs.issue_certificates(event, users["organizer"]) == 1
    cert = Certificate.query.one()
    assert cert.template_snapshot is None
    assert "Certificate of Participation" in pdf_text(certs.certificate_pdf(cert, "http://x/verify"))


def test_saved_draft_blocks_issuing_until_approved(client, users, event):
    login(client, users["organizer"])
    assert save(client, event).status_code == 302
    template = event.certificate_template
    assert template.status == C.TPL_DRAFT and template.config["theme"] == "maroon"
    external = template.config["signatories"][1]
    # The uploaded JPG was re-encoded as PNG with its white background removed.
    stored = Image.open(tpl.asset_path(external["image"]))
    assert stored.format == "PNG" and stored.getpixel((2, 2))[3] == 0
    with pytest.raises(ServiceError) as exc:
        certs.issue_certificates(event, users["organizer"])
    assert exc.value.code == "template_not_approved"


def test_submit_needs_every_signature_image(client, users, event):
    login(client, users["organizer"])
    save(client, event, action="submit")                 # organizer has no e-signature yet
    assert event.certificate_template.status == C.TPL_DRAFT
    give_signature(users["organizer"])
    save(client, event, action="submit", sig_image_1=image())
    assert event.certificate_template.status == C.TPL_PENDING
    assert Notification.query.filter_by(user_id=users["faculty"].id).count() == 1


def test_approval_snapshot_and_custom_pdf(client, users, event):
    give_signature(users["organizer"])
    login(client, users["organizer"])
    save(client, event, action="submit")
    template = event.certificate_template
    client.post("/logout")
    login(client, users["faculty"])
    assert client.get(f"/department/certificate-templates/{template.id}").status_code == 200
    assert client.get(f"/department/certificate-templates/{template.id}/preview.pdf").mimetype == \
        "application/pdf"
    client.post(f"/department/certificate-templates/{template.id}/decide", data={"decision": "approve"})
    assert template.status == C.TPL_APPROVED and template.approved_config["title"] == \
        "Certificate of Appreciation"

    assert certs.issue_certificates(event, users["organizer"]) == 1
    cert = Certificate.query.one()
    assert cert.template_snapshot == template.approved_config
    text = pdf_text(certs.certificate_pdf(cert, "http://x/verify"))
    for expected in ("Certificate of Appreciation", "Prof. Asha Khan", "Head of Department",
                     f"has volunteered at {event.title}", cert.cert_code):
        assert expected in text


def test_editing_an_approved_design_keeps_using_the_approved_one(users, event):
    give_signature(users["organizer"])
    template = tpl.save_draft(event, users["organizer"], {
        **C.DEFAULT_CERTIFICATE_CONFIG, "title": "Certificate of Merit",
        "signatories": [{"kind": "self", "user_id": users["organizer"].id,
                         "name": users["organizer"].name, "designation": "Organizer", "image": None}]})
    tpl.submit(event, users["organizer"])
    tpl.approve(template, users["faculty"])
    tpl.save_draft(event, users["organizer"], {**template.config, "title": "Changed Again Title"})
    assert template.status == C.TPL_DRAFT
    certs.issue_certificates(event, users["organizer"])
    assert Certificate.query.one().template_snapshot["title"] == "Certificate of Merit"
    with pytest.raises(ServiceError) as exc:                       # now locked
        tpl.save_draft(event, users["organizer"], template.config)
    assert exc.value.code == "locked"


def test_rejection_needs_remarks(users, event):
    tpl.save_draft(event, users["organizer"], dict(C.DEFAULT_CERTIFICATE_CONFIG))
    template = tpl.submit(event, users["organizer"])
    with pytest.raises(ServiceError):
        tpl.reject(template, users["faculty"], " ")
    with pytest.raises(ServiceError):
        tpl.approve(template, users["organizer"])                  # not the Department
    tpl.reject(template, users["faculty"], "Use the college logo on the left")
    assert template.status == C.TPL_REJECTED and template.approved_config is None


@pytest.mark.parametrize("field,value,error_key", [
    ("body", "has attended {event_title} as {role}.", "body"),     # unknown placeholder
    ("body", "short", "body"),
    ("title", "custom", "title"),                                 # custom title left empty
    ("theme", "neon", "theme"),
    ("sig_name_1", "", "sig_1"),
])
def test_design_validation(client, users, event, field, value, error_key):
    login(client, users["organizer"])
    resp = save(client, event, **{field: value})
    assert resp.status_code == 400
    assert event.certificate_template is None


def test_fake_image_is_rejected(client, users, event):
    login(client, users["organizer"])
    resp = save(client, event, sig_image_1=(io.BytesIO(b"not an image at all"), "sig.png"))
    assert resp.status_code == 400 and b"not a valid image" in resp.data


def test_placeholders_are_plain_text():
    assert tpl.fill("{student_name} at {event_title} {unknown} {{x}}",
                    {"student_name": "Sara", "event_title": "Expo"}) == "Sara at Expo {unknown} {{x}}"


def test_signature_page_and_private_assets(client, users):
    login(client, users["faculty"])
    resp = client.post("/account/signature", data={"signature": image()},
                       content_type="multipart/form-data")
    assert resp.status_code == 302 and users["faculty"].signature_file
    asset = client.get(f"/media/certificate-assets/{users['faculty'].signature_file}")
    assert asset.status_code == 200 and "no-store" in asset.headers["Cache-Control"]
    client.post("/logout")
    login(client, users["student"])
    assert client.get(f"/media/certificate-assets/{users['faculty'].signature_file}").status_code == 403
    assert client.get("/account/signature").status_code == 403
    assert client.get("/media/certificate-assets/../../secret.png").status_code in (403, 404)


def test_discard_returns_to_default(client, users, event):
    login(client, users["organizer"])
    save(client, event)
    client.post(f"/organizer/events/{event.id}/certificate-template", data={"action": "discard"})
    db.session.refresh(event)
    assert event.certificate_template is None
    assert certs.issue_certificates(event, users["organizer"]) == 1


def test_organizer_preview_pdf(client, users, event):
    login(client, users["organizer"])
    resp = client.get(f"/organizer/events/{event.id}/certificate-template/preview.pdf")
    assert resp.mimetype == "application/pdf" and "Sample Student Name" in pdf_text(resp.data)
