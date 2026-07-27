"""
Endpoint tests for routes/bookings.py.

Covers all five booking routes, each with at least one success and one failure
case:
    GET    /bookings
    GET    /bookings/<id>
    POST   /bookings
    PUT    /bookings/<id>
    DELETE /bookings/<id>

Tests named test_*_documents_* lock in behaviour that is arguably a bug rather
than behaviour that is correct — see the docstring on each one.

All fixtures come from tests/conftest.py — the database starts with one room,
one employee and no bookings.
"""
from datetime import datetime

import pytest

from app import db
from models import Booking

# Every booking in this module lives on the same arbitrary day, so the tests
# only have to talk about times.
TEST_DAY = datetime(2026, 8, 3)


def _at(hour, minute):
    """Return a datetime at the given time on TEST_DAY."""
    return TEST_DAY.replace(hour=hour, minute=minute)


def _iso(hour, minute):
    """Return the ISO 8601 string the API expects for a time on TEST_DAY."""
    return _at(hour, minute).isoformat()


def _add_booking(seed_ids, start, end, status='scheduled', title='Existing Meeting'):
    """
    Persist a booking directly, for arranging state a test depends on.

    Args:
        seed_ids: the seed_ids fixture — supplies room_id and organizer_id
        start:    booking start (datetime)
        end:      booking end (datetime)
        status:   booking status; only 'scheduled' bookings block a slot
        title:    meeting_title

    Returns:
        The committed Booking.
    """
    booking = Booking(
        room_id=seed_ids['room_id'],
        organizer_id=seed_ids['organizer_id'],
        start_time=start,
        end_time=end,
        meeting_title=title,
        attendees=4,
        status=status,
    )
    db.session.add(booking)
    db.session.commit()
    return booking


def _valid_payload(seed_ids, start=(14, 0), end=(15, 0), **overrides):
    """Return a POST /bookings body that would succeed, with optional overrides."""
    payload = {
        'room_id': seed_ids['room_id'],
        'organizer_id': seed_ids['organizer_id'],
        'start_time': _iso(*start),
        'end_time': _iso(*end),
        'meeting_title': 'Q3 Planning',
        'attendees': 8,
    }
    payload.update(overrides)
    return payload


# --------------------------------------------------------------------------
# GET /bookings
# --------------------------------------------------------------------------

def test_get_bookings_empty(client):
    """A fresh database returns an empty list, not a 404."""
    resp = client.get('/bookings')

    assert resp.status_code == 200
    assert resp.get_json() == {'data': [], 'error': None, 'status': 200}


def test_get_bookings_returns_all(client, seed_ids):
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))
    _add_booking(seed_ids, _at(11, 0), _at(11, 30))

    body = client.get('/bookings').get_json()

    assert len(body['data']) == 2
    assert body['error'] is None


def test_get_bookings_filters_by_room_and_organizer(client, seed_ids):
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    assert len(client.get(f'/bookings?room_id={seed_ids["room_id"]}').get_json()['data']) == 1
    assert len(client.get(f'/bookings?organizer_id={seed_ids["organizer_id"]}').get_json()['data']) == 1


def test_get_bookings_unknown_filter_returns_empty_list(client, seed_ids):
    """
    The closest thing this route has to an error case: filtering on a room that
    has no bookings still succeeds, it just matches nothing.
    """
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.get('/bookings?room_id=999')

    assert resp.status_code == 200
    assert resp.get_json()['data'] == []


def test_get_bookings_includes_cancelled(client, seed_ids):
    """The list route does not filter on status, unlike the conflict checks."""
    _add_booking(seed_ids, _at(9, 0), _at(9, 30), status='cancelled')

    assert len(client.get('/bookings').get_json()['data']) == 1


# --------------------------------------------------------------------------
# GET /bookings/<id>
# --------------------------------------------------------------------------

def test_get_booking_success(client, seed_ids):
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.get(f'/bookings/{booking.id}')

    assert resp.status_code == 200
    body = resp.get_json()
    assert body['data']['id'] == booking.id
    assert body['data']['start_time'] == _iso(9, 0)
    assert body['error'] is None


def test_get_booking_not_found(client):
    resp = client.get('/bookings/9999')

    assert resp.status_code == 404
    assert resp.get_json() == {'data': None, 'error': 'Booking not found', 'status': 404}


# --------------------------------------------------------------------------
# POST /bookings
# --------------------------------------------------------------------------

def test_create_booking_success(client, seed_ids):
    resp = client.post('/bookings', json=_valid_payload(seed_ids))

    assert resp.status_code == 201
    body = resp.get_json()
    assert body['status'] == 201
    assert body['error'] is None
    assert body['data']['status'] == 'scheduled'
    assert body['data']['meeting_title'] == 'Q3 Planning'
    assert body['data']['attendees'] == 8
    assert Booking.query.count() == 1


def test_create_booking_applies_defaults(client, seed_ids):
    """meeting_title and attendees are optional and fall back to '' and 1."""
    payload = _valid_payload(seed_ids)
    del payload['meeting_title']
    del payload['attendees']

    body = client.post('/bookings', json=payload).get_json()

    assert body['data']['meeting_title'] == ''
    assert body['data']['attendees'] == 1


def test_create_booking_missing_required_field(client, seed_ids):
    payload = _valid_payload(seed_ids)
    del payload['organizer_id']

    resp = client.post('/bookings', json=payload)

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'Missing field: organizer_id'


def test_create_booking_empty_body(client):
    """
    An empty JSON object is falsy, so it trips the 'No data provided' guard
    before the per-field check ever runs.
    """
    resp = client.post('/bookings', json={})

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'No data provided'


def test_create_booking_invalid_datetime(client, seed_ids):
    resp = client.post('/bookings', json=_valid_payload(seed_ids, start_time='03-08-2026 14:00'))

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'Invalid datetime format. Use ISO 8601.'


def test_create_booking_end_before_start(client, seed_ids):
    resp = client.post('/bookings', json=_valid_payload(seed_ids, start=(15, 0), end=(14, 0)))

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'end_time must be after start_time'


def test_create_booking_zero_length(client, seed_ids):
    """Equal start and end is rejected by the same guard — end must be after start."""
    resp = client.post('/bookings', json=_valid_payload(seed_ids, start=(14, 0), end=(14, 0)))

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'end_time must be after start_time'


def test_create_booking_conflict(client, seed_ids):
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.post('/bookings', json=_valid_payload(seed_ids, start=(9, 15), end=(9, 45)))

    assert resp.status_code == 409
    assert resp.get_json() == {
        'data': None,
        'error': 'Time slot conflicts with existing booking',
        'status': 409,
    }
    assert Booking.query.count() == 1


def test_create_booking_back_to_back_allowed(client, seed_ids):
    """Starting exactly when another booking ends is not a conflict."""
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.post('/bookings', json=_valid_payload(seed_ids, start=(9, 30), end=(10, 0)))

    assert resp.status_code == 201


def test_create_booking_ignores_cancelled_bookings(client, seed_ids):
    """A cancelled booking frees its slot — check_overlap only sees 'scheduled'."""
    _add_booking(seed_ids, _at(9, 0), _at(9, 30), status='cancelled')

    resp = client.post('/bookings', json=_valid_payload(seed_ids, start=(9, 0), end=(9, 30)))

    assert resp.status_code == 201


def test_create_booking_unknown_room_documents_missing_validation(client, seed_ids):
    """
    Documents a gap, not correct behaviour: POST /bookings never checks that
    room_id exists, and SQLite does not enforce foreign keys by default, so a
    booking for a nonexistent room is accepted with a 201. If room validation
    is added, this test should be changed to expect a 404.
    """
    resp = client.post('/bookings', json=_valid_payload(seed_ids, room_id=9999))

    assert resp.status_code == 201
    assert resp.get_json()['data']['room_id'] == 9999


def test_create_booking_unknown_organizer_documents_missing_validation(client, seed_ids):
    """Same gap as above, for organizer_id."""
    resp = client.post('/bookings', json=_valid_payload(seed_ids, organizer_id=9999))

    assert resp.status_code == 201
    assert resp.get_json()['data']['organizer_id'] == 9999


def test_create_booking_without_json_content_type(client):
    """
    Flask raises UnsupportedMediaType before the handler runs, so a form-encoded
    POST gets a 415 rather than the handler's own 400.
    """
    resp = client.post('/bookings', data='room_id=1')

    assert resp.status_code == 415


# --------------------------------------------------------------------------
# PUT /bookings/<id>
# --------------------------------------------------------------------------

def test_reschedule_booking_success(client, seed_ids):
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.put(f'/bookings/{booking.id}', json={
        'start_time': _iso(16, 0),
        'end_time': _iso(17, 0),
    })

    assert resp.status_code == 200
    body = resp.get_json()
    assert body['data']['start_time'] == _iso(16, 0)
    assert body['data']['end_time'] == _iso(17, 0)
    assert body['error'] is None


def test_reschedule_booking_onto_its_own_slot(client, seed_ids):
    """The booking being moved is excluded from its own conflict check."""
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.put(f'/bookings/{booking.id}', json={
        'start_time': _iso(9, 0),
        'end_time': _iso(9, 30),
    })

    assert resp.status_code == 200


def test_reschedule_booking_not_found(client):
    resp = client.put('/bookings/9999', json={
        'start_time': _iso(16, 0),
        'end_time': _iso(17, 0),
    })

    assert resp.status_code == 404
    assert resp.get_json()['error'] == 'Booking not found'


def test_reschedule_booking_invalid_datetime(client, seed_ids):
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.put(f'/bookings/{booking.id}', json={
        'start_time': 'not-a-datetime',
        'end_time': _iso(17, 0),
    })

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'Invalid datetime format. Use ISO 8601.'


def test_reschedule_booking_end_before_start(client, seed_ids):
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.put(f'/bookings/{booking.id}', json={
        'start_time': _iso(17, 0),
        'end_time': _iso(16, 0),
    })

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'end_time must be after start_time'


def test_reschedule_booking_conflict(client, seed_ids):
    first = _add_booking(seed_ids, _at(9, 0), _at(9, 30))
    _add_booking(seed_ids, _at(11, 0), _at(11, 30))

    resp = client.put(f'/bookings/{first.id}', json={
        'start_time': _iso(11, 15),
        'end_time': _iso(11, 45),
    })

    assert resp.status_code == 409
    assert resp.get_json()['error'] == 'New time slot conflicts with existing booking'


def test_reschedule_booking_empty_body(client, seed_ids):
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.put(f'/bookings/{booking.id}', json={})

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'No data provided'


def test_reschedule_booking_ignores_other_fields(client, seed_ids):
    """PUT only reschedules — title, attendees and room are read-only here."""
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30), title='Original Title')

    body = client.put(f'/bookings/{booking.id}', json={
        'start_time': _iso(16, 0),
        'end_time': _iso(17, 0),
        'meeting_title': 'Renamed',
        'attendees': 99,
        'room_id': 9999,
    }).get_json()

    assert body['data']['meeting_title'] == 'Original Title'
    assert body['data']['attendees'] == 4
    assert body['data']['room_id'] == seed_ids['room_id']


def test_reschedule_booking_missing_field_documents_crash(client, seed_ids):
    """
    Documents a gap, not correct behaviour: the handler indexes
    data['start_time'] directly, so omitting a time field raises KeyError
    instead of returning a 400. With TESTING enabled the exception propagates
    out of the test client; in production it surfaces as a 500. If the handler
    starts validating these fields, change this to expect a 400.
    """
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    with pytest.raises(KeyError):
        client.put(f'/bookings/{booking.id}', json={'start_time': _iso(16, 0)})


# --------------------------------------------------------------------------
# DELETE /bookings/<id>
# --------------------------------------------------------------------------

def test_cancel_booking_success(client, seed_ids):
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.delete(f'/bookings/{booking.id}')

    assert resp.status_code == 200
    assert resp.get_json()['data']['status'] == 'cancelled'


def test_cancel_booking_is_a_soft_delete(client, seed_ids):
    """The row survives cancellation and is still readable."""
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    client.delete(f'/bookings/{booking.id}')

    assert Booking.query.count() == 1
    assert client.get(f'/bookings/{booking.id}').status_code == 200


def test_cancel_booking_not_found(client):
    resp = client.delete('/bookings/9999')

    assert resp.status_code == 404
    assert resp.get_json() == {'data': None, 'error': 'Booking not found', 'status': 404}


def test_cancel_booking_twice_is_idempotent(client, seed_ids):
    """Cancelling an already-cancelled booking succeeds again rather than 404ing."""
    booking = _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    client.delete(f'/bookings/{booking.id}')
    resp = client.delete(f'/bookings/{booking.id}')

    assert resp.status_code == 200
    assert resp.get_json()['data']['status'] == 'cancelled'
