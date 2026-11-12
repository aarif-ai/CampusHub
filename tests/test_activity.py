"""The activity trail: every step of the Department's review is recorded once,
shown to both sides and announced to the Organizer."""
from app import constants as C
from app.extensions import db
from app.models import Event, EventActivity, Notification
from app.services import activity
from app.services import event_changes as changes
from app.services import events as event_service
from tests.conftest import login, make_event, make_user


def actions(event):
    """Recorded actions, oldest first."""
    return [a.action for a in EventActivity.query.filter_by(event_id=event.id)
            .order_by(EventActivity.id)]


def messages_for(user):
    return [n.message for n in Notification.query.filter_by(user_id=user.id)
            .order_by(Notification.id)]


def submitted(users):
    event = make_event(users["organizer"])
    event_service.change_status(event, C.SUBMITTED, users["organizer"])
    return event


# ---------------------------------------------------------------------------
# "Under review"
# ---------------------------------------------------------------------------
def test_opening_a_proposal_tells_the_organizer_once(client, users):
    event = submitted(users)
    assert activity.under_review(event) is None

    login(client, users["faculty"])
    for _ in range(3):                      # refreshing the page changes nothing
        assert client.get(f"/department/events/{event.id}/review").status_code == 200

    assert actions(event) == [C.ACT_SUBMITTED, C.ACT_REVIEW_OPENED]
    notes = messages_for(users["organizer"])
    assert len(notes) == 1
    assert "under review by Fiona Faculty (Department)" in notes[0]
    assert activity.under_review(event).actor_id == users["faculty"].id


def test_each_reviewer_is_recorded_once(client, users):
    event = submitted(users)
    second = make_user(C.FACULTY, "Dev Second")
    login(client, users["faculty"])
    client.get(f"/department/events/{event.id}/review")
    client.post("/logout")
    login(client, second)
    client.get(f"/department/events/{event.id}/review")
    client.get(f"/department/events/{event.id}/review")

    opened = EventActivity.query.filter_by(event_id=event.id, action=C.ACT_REVIEW_OPENED).all()
    assert {a.actor_id for a in opened} == {users["faculty"].id, second.id}
    assert len(opened) == 2
    # "Under review by" names whoever opened it first.
    assert activity.under_review(event).actor_id == users["faculty"].id


def test_a_resubmitted_proposal_starts_a_new_round(client, users):
    event = submitted(users)
    login(client, users["faculty"])
    client.get(f"/department/events/{event.id}/review")
    client.post(f"/department/events/{event.id}/decide",
                data={"decision": "reject", "remarks": "Pick another venue."})
    event_service.change_status(db.session.get(Event, event.id), C.SUBMITTED, users["organizer"])
    assert activity.under_review(event) is None          # nobody has opened round two yet

    client.get(f"/department/events/{event.id}/review")
    assert actions(event) == [C.ACT_SUBMITTED, C.ACT_REVIEW_OPENED, C.ACT_REJECTED,
                              C.ACT_SUBMITTED, C.ACT_REVIEW_OPENED]


def test_looking_at_a_decided_proposal_records_nothing(client, users):
    event = make_event(users["organizer"], status=C.APPROVED)
    login(client, users["faculty"])
    assert client.get(f"/department/events/{event.id}/review").status_code == 200
    assert actions(event) == []
    assert messages_for(users["organizer"]) == []


def test_organizer_sees_under_review(client, users):
    event = submitted(users)
    login(client, users["organizer"])
    page = client.get(f"/organizer/events/{event.id}").get_data(as_text=True)
    assert "Waiting for Department review" in page and "Under review" not in page

    activity.mark_review_opened(event, users["faculty"])
    page = client.get(f"/organizer/events/{event.id}").get_data(as_text=True)
    assert "Under review" in page and "Fiona Faculty (Department) opened your proposal" in page


# ---------------------------------------------------------------------------
# Decisions, remarks and read receipts
# ---------------------------------------------------------------------------
def test_decisions_are_recorded_with_remarks_and_reviewer_name(users):
    event = submitted(users)
    event_service.change_status(event, C.REJECTED, users["faculty"], "Budget is missing.")
    entry = EventActivity.query.filter_by(event_id=event.id, action=C.ACT_REJECTED).one()
    assert entry.note == "Budget is missing." and entry.actor_id == users["faculty"].id
    assert "rejected by Fiona Faculty" in messages_for(users["organizer"])[-1]

    event_service.change_status(event, C.SUBMITTED, users["organizer"])
    event_service.change_status(event, C.APPROVED, users["faculty"], "Good to go.")
    event_service.change_status(event, C.PUBLISHED, users["organizer"])
    assert actions(event)[-3:] == [C.ACT_SUBMITTED, C.ACT_APPROVED, C.ACT_PUBLISHED]
    assert "approved by Fiona Faculty" in messages_for(users["organizer"])[-2]


def test_read_receipt_when_organizer_opens_the_remarks(client, users):
    event = submitted(users)
    event_service.change_status(event, C.REJECTED, users["faculty"], "Budget is missing.")
    assert activity.unread_remarks(event) is not None

    login(client, users["organizer"])
    client.get(f"/organizer/events/{event.id}")
    client.get(f"/organizer/events/{event.id}")          # only the first visit counts
    assert actions(event).count(C.ACT_REMARKS_SEEN) == 1
    assert activity.unread_remarks(event) is None
    client.post("/logout")

    login(client, users["faculty"])
    page = client.get(f"/department/events/{event.id}/review").get_data(as_text=True)
    assert "Remarks read by the organizer" in page and "Budget is missing." in page


def test_approval_without_remarks_needs_no_receipt(client, users):
    event = submitted(users)
    event_service.change_status(event, C.APPROVED, users["faculty"])
    login(client, users["organizer"])
    client.get(f"/organizer/events/{event.id}")
    assert C.ACT_REMARKS_SEEN not in actions(event)


def test_other_tabs_do_not_count_as_reading_the_remarks(client, users):
    event = submitted(users)
    event_service.change_status(event, C.REJECTED, users["faculty"], "Budget is missing.")
    login(client, users["organizer"])
    client.get(f"/organizer/events/{event.id}?tab=schedule")
    assert C.ACT_REMARKS_SEEN not in actions(event)


# ---------------------------------------------------------------------------
# Withdrawing during review
# ---------------------------------------------------------------------------
def test_withdrawing_during_review_tells_the_reviewer(client, users):
    event = submitted(users)
    activity.mark_review_opened(event, users["faculty"])
    before = len(messages_for(users["faculty"]))

    login(client, users["organizer"])
    assert client.post(f"/organizer/events/{event.id}/withdraw").status_code == 302

    assert db.session.get(Event, event.id).status == C.DRAFT
    assert actions(event)[-1] == C.ACT_WITHDRAWN
    new = messages_for(users["faculty"])[before:]
    assert len(new) == 1 and "withdrawn by the organizer while you were reviewing" in new[0]


def test_withdrawing_before_anyone_looked_notifies_nobody(users):
    event = submitted(users)
    before = len(messages_for(users["faculty"]))
    event_service.change_status(event, C.DRAFT, users["organizer"])
    assert len(messages_for(users["faculty"])) == before


# ---------------------------------------------------------------------------
# Change requests and the timeline pages
# ---------------------------------------------------------------------------
def _request_change(event, organizer, **over):
    form = event_service.event_form_values(event)
    form.update(over)
    _data, errors = changes.validate(event, form)
    assert errors == {}
    return changes.submit_change_request(event, organizer, form)


def test_change_request_review_is_tracked(client, users):
    event = make_event(users["organizer"], status=C.PUBLISHED, venue="Seminar Hall")
    request_ = _request_change(event, users["organizer"], venue="Main Auditorium")

    login(client, users["faculty"])
    client.get(f"/department/change-requests/{request_.id}")
    client.get(f"/department/change-requests/{request_.id}")
    assert "requested changes to 'Test Workshop Event' are now under review by Fiona Faculty" \
        in messages_for(users["organizer"])[-1]

    client.post(f"/department/change-requests/{request_.id}/decide",
                data={"decision": "approve", "remarks": "Fine."})
    assert actions(event) == [C.ACT_CHANGE_REQUESTED, C.ACT_CHANGE_OPENED, C.ACT_CHANGE_APPROVED]
    client.post("/logout")

    login(client, users["organizer"])
    page = client.get(f"/organizer/events/{event.id}?tab=activity").get_data(as_text=True)
    for text in ("Changes requested by the organizer", "Requested changes opened for review",
                 "Requested changes approved", "Fine."):
        assert text in page


def test_an_updated_change_request_can_be_opened_again(client, users):
    event = make_event(users["organizer"], status=C.PUBLISHED, venue="Seminar Hall")
    request_ = _request_change(event, users["organizer"], venue="Main Auditorium")
    login(client, users["faculty"])
    client.get(f"/department/change-requests/{request_.id}")
    _request_change(event, users["organizer"], venue="Open Air Theatre")
    client.get(f"/department/change-requests/{request_.id}")
    assert actions(event) == [C.ACT_CHANGE_REQUESTED, C.ACT_CHANGE_OPENED,
                              C.ACT_CHANGE_UPDATED, C.ACT_CHANGE_OPENED]


def test_activity_tab_is_private_to_the_events_organizer(client, users):
    event = submitted(users)
    login(client, users["student"])
    assert client.get(f"/organizer/events/{event.id}?tab=activity").status_code == 403


def test_deleting_a_draft_removes_its_trail(users):
    event = submitted(users)
    event_service.change_status(event, C.DRAFT, users["organizer"])
    event_id = event.id
    assert EventActivity.query.filter_by(event_id=event_id).count() == 2
    event_service.delete_event(event, users["organizer"])
    assert EventActivity.query.filter_by(event_id=event_id).count() == 0


def test_certificate_design_review_is_tracked(client, users):
    from tests.test_certificate_templates import give_signature, save
    event = make_event(users["organizer"], C.COMPLETED, days_ahead=-1)
    give_signature(users["organizer"])
    login(client, users["organizer"])
    save(client, event, action="submit")
    template = event.certificate_template
    page = client.get(f"/organizer/events/{event.id}/certificate-template").get_data(as_text=True)
    assert "Waiting for Department approval" in page
    client.post("/logout")

    login(client, users["faculty"])
    client.get(f"/department/certificate-templates/{template.id}")
    client.get(f"/department/certificate-templates/{template.id}")
    client.post(f"/department/certificate-templates/{template.id}/decide",
                data={"decision": "reject", "remarks": "Use the college logo."})
    assert actions(event) == [C.ACT_TEMPLATE_SUBMITTED, C.ACT_TEMPLATE_OPENED,
                              C.ACT_TEMPLATE_REJECTED]
    assert any("certificate design for 'Test Workshop Event' is now under review" in m
               for m in messages_for(users["organizer"]))
    client.post("/logout")

    # Opening the design page, where the remarks are shown, is the read receipt.
    login(client, users["organizer"])
    client.get(f"/organizer/events/{event.id}/certificate-template")
    assert actions(event)[-1] == C.ACT_REMARKS_SEEN
