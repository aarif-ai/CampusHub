"""The redesigned UI: self-hosted assets and the labels on event cards."""
from datetime import time

import pytest

from app import constants as C
from app.services.registration import register_student
from tests.conftest import make_event

EXTERNAL_HOSTS = ("cdn.jsdelivr.net", "unpkg.com", "cdn.tailwindcss.com",
                  "fonts.googleapis.com", "fonts.gstatic.com")
VENDOR_FILES = (
    "vendor/bootstrap/bootstrap.min.css", "vendor/bootstrap/bootstrap.bundle.min.js",
    "vendor/bootstrap-icons/bootstrap-icons.min.css",
    "vendor/bootstrap-icons/fonts/bootstrap-icons.woff2",
    "vendor/html5-qrcode/html5-qrcode.min.js",
    "vendor/fonts/inter-variable-latin.woff2",
    "vendor/fonts/bricolage-grotesque-variable-latin.woff2",
)


def test_pages_load_nothing_from_outside_cdns(client, users):
    make_event(users["organizer"], C.PUBLISHED)
    for path in ("/", "/events", "/login"):
        html = client.get(path).data.decode()
        for host in EXTERNAL_HOSTS:
            assert host not in html, f"{path} still loads {host}"


@pytest.mark.parametrize("path", VENDOR_FILES)
def test_vendored_files_are_served(client, path):
    resp = client.get(f"/static/{path}")
    assert resp.status_code == 200 and len(resp.data) > 1000
    resp.close()


def test_countdown_labels(users):
    org = users["organizer"]
    assert make_event(org, C.PUBLISHED, days_ahead=1).countdown_label == "Tomorrow"
    assert make_event(org, C.PUBLISHED, days_ahead=9).countdown_label == "In 9 days"
    assert make_event(org, C.PUBLISHED, days_ahead=0, start_time=time(0, 0),
                      end_time=time(23, 59)).countdown_label == "Happening now"
    assert make_event(org, C.COMPLETED, days_ahead=-3).countdown_label == "Completed"


def test_seats_labels(users):
    roomy = make_event(users["organizer"], C.PUBLISHED, capacity=40)
    assert roomy.seats_label == "40 seats left" and roomy.fill_percent == 0
    small = make_event(users["organizer"], C.PUBLISHED, capacity=6, title="Small Room Talk")
    register_student(users["student"], small)
    register_student(users["student2"], small)
    assert small.fill_percent == 33
    assert small.seats_label == "Almost full · 4 left"     # 5 or fewer seats left


def test_student_pages_render_new_components(client, users):
    from tests.conftest import login
    event = make_event(users["organizer"], C.PUBLISHED, days_ahead=3)
    reg = register_student(users["student"], event)
    login(client, users["student"])
    dashboard = client.get("/student/").data
    assert b"Your next event" in dashboard and b"ch-bottom-nav" in dashboard
    ticket = client.get(f"/student/registrations/{reg.id}").data
    assert b"Admit one" in ticket and reg.reg_code.encode() in ticket
