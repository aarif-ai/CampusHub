"""Student queries: raising and answering them, who can see what, attachments,
and the Department's moderation (warn, suspend, restore, block)."""
import io
from datetime import timedelta

import pytest
from PIL import Image

from app import constants as C
from app.extensions import db
from app.models import Notification, QueryModeration, Registration, StudentQuery
from app.services import queries
from app.services.errors import ServiceError
from app.services.registration import register_student
from app.utils import now
from tests.conftest import attend, login, make_event, make_user


def raise_query(student, **over):
    data = dict(subject="Certificate not received", category="certificate",
                body="I attended the workshop but my certificate is missing.")
    data.update(over)
    return queries.create_query(student, **data)


def png(name="proof.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(buffer, "PNG")
    buffer.seek(0)
    return buffer, name


def messages_for(user):
    return [n.message for n in Notification.query.filter_by(user_id=user.id)
            .order_by(Notification.id)]


# ---------------------------------------------------------------------------
# Raising and answering
# ---------------------------------------------------------------------------
def test_student_raises_a_query_and_the_organizer_is_told(users):
    query = raise_query(users["student"])
    assert query.code == f"Q-{now().year}-{query.id:04d}"
    assert query.status == C.QUERY_OPEN and query.organizer_unread and not query.student_unread
    assert len(query.messages) == 1
    assert query.code in messages_for(users["organizer"])[-1]


def test_unverified_students_can_raise_queries(client, app):
    pending = make_user(C.STUDENT, "Pia Pending", verified=False)
    make_user(C.ORGANIZER, "Olive Organizer")
    login(client, pending)
    assert client.get("/student/queries/new").status_code == 200
    resp = client.post("/student/queries/new", data={
        "subject": "When will I be verified?", "category": "other",
        "body": "I completed my profile last week."})
    assert resp.status_code == 302
    assert StudentQuery.query.filter_by(student_id=pending.id).count() == 1


def test_validation_of_a_new_query(users):
    for bad in (dict(subject="Hi"), dict(category="gossip"), dict(body=" "),
                dict(body="x" * (C.QUERY_MAX_MESSAGE_CHARS + 1))):
        with pytest.raises(ServiceError):
            raise_query(users["student"], **bad)
    assert StudentQuery.query.count() == 0


def test_a_query_can_only_be_linked_to_an_event_the_student_registered_for(users):
    mine = make_event(users["organizer"], status=C.PUBLISHED)
    other = make_event(users["organizer"], status=C.PUBLISHED, title="Another Event Title")
    register_student(users["student"], mine)
    assert raise_query(users["student"], event_id=mine.id).event_id == mine.id
    with pytest.raises(ServiceError):
        raise_query(users["student"], event_id=other.id)


def test_daily_limit_on_new_queries(users):
    for _ in range(C.QUERY_MAX_PER_DAY):
        raise_query(users["student"])
    with pytest.raises(ServiceError) as error:
        raise_query(users["student"])
    assert "24 hours" in error.value.message
    # Yesterday's queries no longer count.
    StudentQuery.query.update({"created_at": now() - timedelta(hours=25)})
    db.session.commit()
    raise_query(users["student"])


def test_conversation_flow_and_statuses(users):
    student, organizer = users["student"], users["organizer"]
    query = raise_query(student)

    queries.post_message(query, organizer, "We are checking the attendance record.")
    assert query.status == C.QUERY_ANSWERED and query.first_response_at is not None
    assert query.student_unread and not query.organizer_unread and query.awaiting_since is None
    assert "replied to your query" in messages_for(student)[-1]

    queries.post_message(query, student, "Thank you, any update?")
    assert query.status == C.QUERY_OPEN and query.organizer_unread and query.awaiting_since

    queries.post_message(query, organizer, "It has been reissued.")
    queries.resolve(query, organizer)
    assert query.status == C.QUERY_RESOLVED and query.resolved_at is not None
    with pytest.raises(ServiceError):
        queries.resolve(query, organizer)

    queries.post_message(query, student, "It is still missing.")     # a reply reopens it
    assert query.status == C.QUERY_OPEN and query.resolved_at is None
    assert len(query.messages) == 5


def test_reading_a_thread_clears_the_new_marker(client, users):
    query = raise_query(users["student"])
    assert queries.unread_for(users["organizer"]) == 1
    login(client, users["organizer"])
    assert client.get(f"/organizer/queries/{query.id}").status_code == 200
    assert queries.unread_for(users["organizer"]) == 0
    client.post(f"/organizer/queries/{query.id}/reply", data={"body": "Looking into it."})
    assert queries.unread_for(users["student"]) == 1
    client.post("/logout")
    login(client, users["student"])
    client.get(f"/student/queries/{query.id}")
    assert queries.unread_for(users["student"]) == 0


# ---------------------------------------------------------------------------
# Who can see and do what
# ---------------------------------------------------------------------------
def test_students_only_see_their_own_queries(client, users):
    query = raise_query(users["student"])
    login(client, users["student2"])
    assert client.get(f"/student/queries/{query.id}").status_code == 403
    assert client.post(f"/student/queries/{query.id}/reply", data={"body": "Hello"}).status_code == 403
    assert query.subject not in client.get("/student/queries").get_data(as_text=True)


def test_role_boundaries(client, users):
    query = raise_query(users["student"])
    login(client, users["student"])
    for path in ("/organizer/queries", f"/organizer/queries/{query.id}",
                 "/department/queries", f"/department/queries/{query.id}"):
        assert client.get(path).status_code == 403
    assert client.post(f"/department/queries/{query.id}/moderate",
                       data={"action": "suspend", "reason": "testing"}).status_code == 403
    client.post("/logout")
    login(client, users["logistics"])
    for path in ("/organizer/queries", "/department/queries", "/student/queries"):
        assert client.get(path).status_code == 403
    client.post("/logout")
    login(client, users["organizer"])
    assert client.post(f"/department/queries/{query.id}/moderate",
                       data={"action": "suspend", "reason": "testing"}).status_code == 403


def test_department_reads_everything_but_cannot_reply(client, users):
    query = raise_query(users["student"])
    queries.post_message(query, users["organizer"], "We will fix it today.")
    with pytest.raises(ServiceError):
        queries.post_message(query, users["faculty"], "Stepping in.")
    with pytest.raises(ServiceError):
        queries.resolve(query, users["faculty"])

    login(client, users["faculty"])
    assert client.get("/department/queries").status_code == 200
    page = client.get(f"/department/queries/{query.id}").get_data(as_text=True)
    assert "We will fix it today." in page and "my certificate is missing" in page
    assert 'name="body"' not in page                      # no reply box for the Department
    # Reading does not clear anyone's "new" marker.
    assert query.student_unread


def test_organizer_sees_the_linked_record(client, users):
    event = make_event(users["organizer"], C.COMPLETED, days_ahead=-1)
    registration = Registration(reg_code="CH-TEST-001", student_id=users["student"].id,
                                event_id=event.id)
    db.session.add(registration)
    db.session.commit()
    attend(registration)
    query = raise_query(users["student"], event_id=event.id)

    context = queries.linked_context(query)
    assert context["registration"].reg_code == "CH-TEST-001"
    assert context["time_inside"] == "2h 00m" and context["certificate"] is None

    login(client, users["organizer"])
    page = client.get(f"/organizer/queries/{query.id}").get_data(as_text=True)
    for text in ("Linked event", "CH-TEST-001", "2h 00m inside", "Not issued"):
        assert text in page


# ---------------------------------------------------------------------------
# Attachments
# ---------------------------------------------------------------------------
def test_attachment_is_stored_privately_and_served_to_the_parties(client, users):
    login(client, users["student"])
    resp = client.post("/student/queries/new", data={
        "subject": "Wrong name on certificate", "category": "certificate",
        "body": "See the screenshot.", "attachment": png()},
        content_type="multipart/form-data")
    assert resp.status_code == 302
    query = StudentQuery.query.one()
    message = query.messages[0]
    assert message.attachment_name == "proof.png" and message.attachment_file.endswith(".png")
    assert "proof" not in message.attachment_file           # stored under a random name

    url = f"/queries/messages/{message.id}/attachment"
    assert client.get(url).status_code == 200
    client.post("/logout")
    for allowed in ("organizer", "faculty"):
        login(client, users[allowed])
        assert client.get(url).status_code == 200
        client.post("/logout")
    for refused in ("student2", "logistics"):
        login(client, users[refused])
        assert client.get(url).status_code == 403
        client.post("/logout")
    assert client.get(url).status_code == 302                # signed out: to the login page


def test_bad_attachments_are_refused(users):
    fake_image = (io.BytesIO(b"this is not an image"), "photo.png")
    fake_pdf = (io.BytesIO(b"<html>not a pdf</html>"), "letter.pdf")
    script = (io.BytesIO(b"alert(1)"), "run.js")
    too_big = (io.BytesIO(b"%PDF-" + b"0" * (C.QUERY_ATTACHMENT_MB * 1024 * 1024)), "big.pdf")
    from werkzeug.datastructures import FileStorage
    for stream, name in (fake_image, fake_pdf, script, too_big):
        with pytest.raises(ServiceError):
            raise_query(users["student"], attachment=FileStorage(stream, filename=name))
    assert StudentQuery.query.count() == 0


# ---------------------------------------------------------------------------
# Reports and moderation
# ---------------------------------------------------------------------------
def test_reporting_flags_the_thread_for_the_department(client, users):
    query = raise_query(users["student"])
    queries.post_message(query, users["organizer"], "Stop bothering us.")
    login(client, users["student"])
    client.post(f"/student/queries/{query.id}/report", data={"reason": "The reply was rude."})

    assert query.is_reported and queries.unread_for(users["faculty"]) == 1
    assert "was reported by Sara Student" in messages_for(users["faculty"])[-1]
    entry = QueryModeration.query.one()
    assert entry.action == C.MOD_REPORTED and entry.target_id == users["organizer"].id
    with pytest.raises(ServiceError):                        # one open report at a time
        queries.report(query, users["organizer"], "They started it.")
    client.post("/logout")

    login(client, users["faculty"])
    listing = client.get("/department/queries?view=reported").get_data(as_text=True)
    assert query.subject in listing
    page = client.get(f"/department/queries/{query.id}").get_data(as_text=True)
    assert "Reported by Sara Student" in page and "The reply was rude." in page
    client.post(f"/department/queries/{query.id}/moderate", data={"action": "review"})
    assert not query.is_reported


def test_suspending_stops_both_sides(client, users):
    query = raise_query(users["student"])
    login(client, users["faculty"])
    resp = client.post(f"/department/queries/{query.id}/moderate", data={
        "action": "suspend", "about": "both", "reason": "Abusive language on both sides."})
    assert resp.status_code == 302 and query.is_suspended
    assert "was suspended by the Department." in messages_for(users["student"])[-1]
    assert "Abusive language" not in messages_for(users["student"])[-1]    # reason not shared
    client.post("/logout")

    for side in ("student", "organizer"):
        with pytest.raises(ServiceError):
            queries.post_message(query, users[side], "One more thing")
        with pytest.raises(ServiceError):
            queries.resolve(query, users[side])
    assert len(query.messages) == 1

    login(client, users["student"])
    page = client.get(f"/student/queries/{query.id}").get_data(as_text=True)
    assert "suspended by the Department" in page and 'name="body"' not in page
    assert "Abusive language" not in page
    assert client.post(f"/student/queries/{query.id}/reply",
                       data={"body": "Please"}, follow_redirects=True).status_code == 200
    assert len(query.messages) == 1
    # A suspended thread does not stop the student raising a different query.
    assert queries.cannot_raise_reason(users["student"]) is None


def test_suspension_reason_can_be_shared_and_needs_a_reason(users):
    query = raise_query(users["student"])
    with pytest.raises(ServiceError):
        queries.suspend(query, users["faculty"], "  ")
    with pytest.raises(ServiceError):
        queries.suspend(query, users["organizer"], "Organizers cannot suspend.")
    queries.suspend(query, users["faculty"], "Personal remarks.", C.ABOUT_STUDENT,
                    share_reason=True)
    assert "Reason: Personal remarks." in messages_for(users["student"])[-1]
    assert queries.moderation_counts(users["student"])[C.MOD_SUSPENDED] == 1
    assert queries.moderation_counts(users["organizer"])[C.MOD_SUSPENDED] == 0


def test_restoring_reopens_the_conversation(users):
    query = raise_query(users["student"])
    queries.suspend(query, users["faculty"], "Cooling-off period.")
    with pytest.raises(ServiceError):
        queries.suspend(query, users["faculty"], "Twice is not possible.")
    queries.restore(query, users["faculty"])
    assert not query.is_suspended and query.suspension_reason is None
    queries.post_message(query, users["organizer"], "Sorry about earlier. Here is the answer.")
    assert query.status == C.QUERY_ANSWERED
    assert [m.action for m in query.moderation] == [C.MOD_RESTORED, C.MOD_SUSPENDED, C.MOD_SUSPENDED]


def test_warning_is_recorded_and_sent(users):
    query = raise_query(users["student"])
    queries.report(query, users["organizer"], "Repeated insults.")
    queries.warn(query, users["faculty"], C.ABOUT_STUDENT, "Keep the language respectful.")
    assert not query.is_suspended and not query.is_reported       # acting clears the flag
    assert "issued a warning" in messages_for(users["student"])[-1]
    counts = queries.moderation_counts(users["student"])
    assert counts[C.MOD_WARNED] == 1 and counts[C.MOD_REPORTED] == 1
    queries.post_message(query, users["student"], "Understood.")   # still usable


def test_blocking_stops_new_queries_only(client, users):
    query = raise_query(users["student"])
    login(client, users["faculty"])
    client.post(f"/department/queries/{query.id}/moderate",
                data={"action": "block", "reason": "Raised twelve joke queries."})
    assert users["student"].queries_blocked_at is not None
    with pytest.raises(ServiceError):
        raise_query(users["student"], subject="One more joke query")
    queries.post_message(query, users["student"], "I can still reply here.")
    client.post("/logout")

    login(client, users["student"])
    page = client.get("/student/queries").get_data(as_text=True)
    assert "stopped you from raising new queries" in page and "New query</a>" not in page
    assert client.post("/student/queries/new", data={
        "subject": "Trying anyway", "category": "other", "body": "Hello"}).status_code == 400
    client.post("/logout")

    login(client, users["faculty"])
    client.post(f"/department/queries/{query.id}/moderate", data={"action": "unblock"})
    assert users["student"].queries_blocked_at is None
    raise_query(users["student"], subject="A real question now")


# ---------------------------------------------------------------------------
# Response-time tracking
# ---------------------------------------------------------------------------
def test_overdue_and_response_time_figures(client, users):
    fast = raise_query(users["student"])
    slow = raise_query(users["student2"], subject="Registration problem", category="registration")
    fast.created_at = now() - timedelta(hours=4)
    db.session.commit()
    queries.post_message(fast, users["organizer"], "Done.")
    slow.awaiting_since = now() - timedelta(hours=C.QUERY_OVERDUE_HOURS + 2)
    db.session.commit()

    overview = queries.overview()
    assert overview["total"] == 2 and overview["open"] == 1 and overview["overdue"] == 1
    assert 3.9 <= overview["average_response_hours"] <= 4.1
    assert slow.is_overdue and not fast.is_overdue

    login(client, users["faculty"])
    listing = client.get("/department/queries?view=overdue").get_data(as_text=True)
    assert "Registration problem" in listing and "Certificate not received" not in listing
    assert "Waiting 50h" in listing


def test_inbox_filters(client, users):
    raise_query(users["student"])
    answered = raise_query(users["student2"], subject="Attendance shows absent",
                           category="attendance")
    queries.post_message(answered, users["organizer"], "Corrected.")
    login(client, users["organizer"])
    page = client.get("/organizer/queries?status=open").get_data(as_text=True)
    assert "Certificate not received" in page and "Attendance shows absent" not in page
    page = client.get("/organizer/queries?category=attendance").get_data(as_text=True)
    assert "Attendance shows absent" in page and "Certificate not received" not in page
    page = client.get("/organizer/queries?q=Omar").get_data(as_text=True)
    assert "Attendance shows absent" in page and "Certificate not received" not in page
    assert client.get(f"/organizer/queries?q={answered.code}").status_code == 200
# ---------------------------------------------------------------------------
# The Organizer cannot close a query without answering it
# ---------------------------------------------------------------------------
def test_organizer_cannot_resolve_an_unanswered_query(client, users):
    query = raise_query(users["student"])
    with pytest.raises(ServiceError) as error:
        queries.resolve(query, users["organizer"])
    assert error.value.code == "reply_required" and query.status == C.QUERY_OPEN

    login(client, users["organizer"])
    page = client.get(f"/organizer/queries/{query.id}").get_data(as_text=True)
    assert "Send and mark resolved" in page and "Mark as resolved</button>" not in page
    client.post(f"/organizer/queries/{query.id}/resolve")          # posting directly fails too
    assert query.status == C.QUERY_OPEN


def test_send_and_mark_resolved_answers_and_closes_in_one_step(client, users):
    query = raise_query(users["student"])
    login(client, users["organizer"])
    client.post(f"/organizer/queries/{query.id}/reply",
                data={"body": "Your certificate has been reissued.", "resolve": "1"})
    assert query.status == C.QUERY_RESOLVED and query.resolved_at is not None
    assert query.messages[-1].body == "Your certificate has been reissued."
    assert messages_for(users["student"])[-1].endswith("and marked it resolved.")


def test_organizer_may_resolve_once_the_last_message_is_answered(users):
    query = raise_query(users["student"])
    queries.post_message(query, users["organizer"], "Fixed now.")
    queries.resolve(query, users["organizer"])                       # allowed: student was answered
    assert query.status == C.QUERY_RESOLVED

    queries.post_message(query, users["student"], "Still wrong, sorry.")   # reopens it
    with pytest.raises(ServiceError):
        queries.resolve(query, users["organizer"])


def test_a_student_can_close_their_own_query_any_time(users):
    query = raise_query(users["student"])
    queries.resolve(query, users["student"])
    assert query.status == C.QUERY_RESOLVED


def test_resolve_flag_is_ignored_for_students(client, users):
    query = raise_query(users["student"])
    login(client, users["student"])
    client.post(f"/student/queries/{query.id}/reply", data={"body": "More detail.", "resolve": "1"})
    assert query.status == C.QUERY_OPEN
