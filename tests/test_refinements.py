"""Small hardening changes: AI rate limit, database driver, seat locking."""
from app import config as app_config
from app import constants as C
from app.routes.api import ASK_LIMIT
from app.services.registration import register_student
from tests.conftest import login, make_event


def test_ai_assistant_is_rate_limited_per_user(client, users):
    event = make_event(users["organizer"], C.PUBLISHED)
    login(client, users["student"])
    url = f"/api/events/{event.id}/ask"
    for _ in range(ASK_LIMIT):
        assert client.post(url, json={"question": "Where is the venue?"}).status_code == 200
    resp = client.post(url, json={"question": "Where is the venue?"})
    assert resp.status_code == 429 and "wait a few minutes" in resp.get_json()["error"]
    # Other users are not affected.
    client.post("/logout")
    login(client, users["student2"])
    assert client.post(url, json={"question": "Where is the venue?"}).status_code == 200


def test_postgres_urls_use_the_psycopg3_driver(monkeypatch):
    for given in ("postgres://u:p@host/db", "postgresql://u:p@host/db"):
        monkeypatch.setenv("DATABASE_URL", given)
        assert app_config._database_uri() == "postgresql+psycopg://u:p@host/db"
    monkeypatch.setenv("DATABASE_URL", "")
    assert app_config._database_uri() == "sqlite:///collegehub.db"


def test_registration_still_respects_capacity_with_the_row_lock(app, users):
    event = make_event(users["organizer"], C.PUBLISHED, capacity=1)
    register_student(users["student"], event)
    import pytest
    from app.services.errors import ServiceError
    with pytest.raises(ServiceError) as error:
        register_student(users["student2"], event)
    assert "full" in error.value.message


def test_footer_certificate_lookup(client, users):
    from app.extensions import db
    from app.models import Certificate
    event = make_event(users["organizer"], C.COMPLETED, days_ahead=-1)
    db.session.add(Certificate(cert_code="CERT-2026-FOOTER01", student_id=users["student"].id,
                               event_id=event.id))
    db.session.commit()
    page = client.get("/").get_data(as_text=True)
    assert "Verify a certificate" in page and 'action="/verify"' in page
    resp = client.get("/verify?code= cert-2026-footer01 ")
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/verify/CERT-2026-FOOTER01")
    assert "Certificate verified" in client.get(resp.headers["Location"]).get_data(as_text=True)
    lookup = client.get("/verify")
    assert lookup.status_code == 200 and "Verify a certificate" in lookup.get_data(as_text=True)
    missing = client.get("/verify/CERT-NOPE").get_data(as_text=True)
    assert "Certificate not found" in missing and 'name="code"' in missing


def test_signed_in_footer(client, users):
    login(client, users["student"])
    html = client.get("/student/").get_data(as_text=True)
    assert "Aarif Mushtaq" in html and "Verify a certificate" in html and ">Help<" in html
