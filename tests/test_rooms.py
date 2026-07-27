"""
Endpoint tests for routes/rooms.py, plus the /health route from app.py.

Covers all four room routes, each with at least one success and one failure
case:
    GET /rooms
    GET /rooms/<id>
    GET /rooms/<id>/availability
    GET /rooms/<id>/open-slots

Note the route is open-slots, not free-slots — there is no free-slots route.

Tests named test_*_documents_* lock in behaviour that is arguably a bug rather
than behaviour that is correct — see the docstring on each one.

All fixtures come from tests/conftest.py — the database starts with one room,
one employee and no bookings.
"""
from datetime import datetime

from app import db
from models import Booking, ConferenceRoom

# Every booking in this module lives on the same arbitrary day, so the tests
# only have to talk about times.
TEST_DAY = datetime(2026, 8, 3)
TEST_DATE = TEST_DAY.strftime('%Y-%m-%d')

# Mirrors the defaults in routes/rooms.py — a 09:00-18:00 day in 30 minute
# slots is 18 slots.
DEFAULT_SLOT_COUNT = 18


def _at(hour, minute):
    """Return a datetime at the given time on TEST_DAY."""
    return TEST_DAY.replace(hour=hour, minute=minute)


def _iso(hour, minute):
    """Return the ISO 8601 string the API emits for a time on TEST_DAY."""
    return _at(hour, minute).isoformat()


def _add_booking(seed_ids, start, end, status='scheduled', room_id=None):
    """
    Persist a booking directly, for arranging state a test depends on.

    Args:
        seed_ids: the seed_ids fixture — supplies room_id and organizer_id
        start:    booking start (datetime)
        end:      booking end (datetime)
        status:   booking status; only 'scheduled' bookings block a slot
        room_id:  override the room, for tests that need a second room

    Returns:
        The committed Booking.
    """
    booking = Booking(
        room_id=room_id if room_id is not None else seed_ids['room_id'],
        organizer_id=seed_ids['organizer_id'],
        start_time=start,
        end_time=end,
        meeting_title='Existing Meeting',
        attendees=4,
        status=status,
    )
    db.session.add(booking)
    db.session.commit()
    return booking


def _slot_starts(body):
    """Pull the start_time strings out of an open-slots response body."""
    return [slot['start_time'] for slot in body['data']]


# --------------------------------------------------------------------------
# GET /rooms
# --------------------------------------------------------------------------

def test_get_rooms_success(client):
    resp = client.get('/rooms')

    assert resp.status_code == 200
    body = resp.get_json()
    assert body['error'] is None
    assert len(body['data']) == 1
    assert body['data'][0] == {
        'id': 1,
        'name': 'Test Room',
        'capacity': 10,
        'location': 'Building A, Floor 1',
    }


def test_get_rooms_empty(client):
    """
    The closest thing this route has to an error case: with no rooms it still
    returns 200 and an empty list rather than a 404.
    """
    ConferenceRoom.query.delete()
    db.session.commit()

    resp = client.get('/rooms')

    assert resp.status_code == 200
    assert resp.get_json()['data'] == []


# --------------------------------------------------------------------------
# GET /rooms/<id>
# --------------------------------------------------------------------------

def test_get_room_success(client, seed_ids):
    resp = client.get(f'/rooms/{seed_ids["room_id"]}')

    assert resp.status_code == 200
    assert resp.get_json()['data']['name'] == 'Test Room'


def test_get_room_not_found(client):
    resp = client.get('/rooms/9999')

    assert resp.status_code == 404
    assert resp.get_json() == {'data': None, 'error': 'Room not found', 'status': 404}


def test_get_room_non_integer_id(client):
    """The <int:room_id> converter rejects a non-numeric id at routing time."""
    assert client.get('/rooms/abc').status_code == 404


# --------------------------------------------------------------------------
# GET /rooms/<id>/availability
# --------------------------------------------------------------------------

def test_get_availability_success(client, seed_ids):
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    resp = client.get(f'/rooms/{seed_ids["room_id"]}/availability')

    assert resp.status_code == 200
    body = resp.get_json()
    assert len(body['data']) == 1
    assert body['data'][0]['start_time'] == _iso(9, 0)


def test_get_availability_filters_by_date(client, seed_ids):
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))
    _add_booking(seed_ids, _at(11, 0), _at(11, 30))
    other_day = datetime(2026, 8, 4, 9, 0)
    _add_booking(seed_ids, other_day, other_day.replace(hour=10))

    on_test_day = client.get(f'/rooms/{seed_ids["room_id"]}/availability?date={TEST_DATE}').get_json()

    assert len(on_test_day['data']) == 2
    assert all(slot['start_time'].startswith(TEST_DATE) for slot in on_test_day['data'])


def test_get_availability_excludes_cancelled(client, seed_ids):
    """Only 'scheduled' bookings count as occupied time."""
    _add_booking(seed_ids, _at(9, 0), _at(9, 30), status='cancelled')

    body = client.get(f'/rooms/{seed_ids["room_id"]}/availability').get_json()

    assert body['data'] == []


def test_get_availability_invalid_date_format(client, seed_ids):
    resp = client.get(f'/rooms/{seed_ids["room_id"]}/availability?date=03-08-2026')

    assert resp.status_code == 400
    assert resp.get_json() == {
        'data': None,
        'error': 'Invalid date format. Use YYYY-MM-DD.',
        'status': 400,
    }


def test_get_availability_unknown_room_documents_missing_check(client, seed_ids):
    """
    Documents a gap, not correct behaviour: unlike every other room route, this
    one never looks the room up, so an unknown room id returns 200 with an
    empty list instead of a 404. If a room check is added, expect a 404 here.
    """
    resp = client.get('/rooms/9999/availability')

    assert resp.status_code == 200
    assert resp.get_json()['data'] == []


# --------------------------------------------------------------------------
# GET /rooms/<id>/open-slots
# --------------------------------------------------------------------------

def test_get_open_slots_success(client, seed_ids):
    """An empty schedule yields the whole 09:00-18:00 day in 30 minute slots."""
    resp = client.get(f'/rooms/{seed_ids["room_id"]}/open-slots?date={TEST_DATE}')

    assert resp.status_code == 200
    body = resp.get_json()
    assert body['error'] is None
    assert len(body['data']) == DEFAULT_SLOT_COUNT
    assert body['data'][0] == {'start_time': _iso(9, 0), 'end_time': _iso(9, 30)}
    assert body['data'][-1] == {'start_time': _iso(17, 30), 'end_time': _iso(18, 0)}


def test_get_open_slots_excludes_booked_time(client, seed_ids):
    _add_booking(seed_ids, _at(10, 0), _at(11, 0))

    body = client.get(f'/rooms/{seed_ids["room_id"]}/open-slots?date={TEST_DATE}').get_json()

    starts = _slot_starts(body)
    assert len(body['data']) == DEFAULT_SLOT_COUNT - 2
    assert _iso(10, 0) not in starts
    assert _iso(10, 30) not in starts
    # The slot ending exactly when the booking starts is still free.
    assert _iso(9, 30) in starts
    assert _iso(11, 0) in starts


def test_get_open_slots_honours_custom_window_and_slot_length(client, seed_ids):
    resp = client.get(
        f'/rooms/{seed_ids["room_id"]}/open-slots'
        f'?date={TEST_DATE}&start=08:00&end=10:00&slot_minutes=60'
    )

    body = resp.get_json()
    assert _slot_starts(body) == [_iso(8, 0), _iso(9, 0)]


def test_get_open_slots_drops_trailing_remainder(client, seed_ids):
    """A window that is not a whole number of slots loses the short tail."""
    resp = client.get(
        f'/rooms/{seed_ids["room_id"]}/open-slots'
        f'?date={TEST_DATE}&start=09:00&end=10:00&slot_minutes=50'
    )

    body = resp.get_json()
    assert _slot_starts(body) == [_iso(9, 0)]


def test_get_open_slots_ignores_cancelled_bookings(client, seed_ids):
    _add_booking(seed_ids, _at(10, 0), _at(11, 0), status='cancelled')

    body = client.get(f'/rooms/{seed_ids["room_id"]}/open-slots?date={TEST_DATE}').get_json()

    assert len(body['data']) == DEFAULT_SLOT_COUNT


def test_get_open_slots_room_not_found(client):
    resp = client.get(f'/rooms/9999/open-slots?date={TEST_DATE}')

    assert resp.status_code == 404
    assert resp.get_json()['error'] == 'Room not found'


def test_get_open_slots_missing_date(client, seed_ids):
    resp = client.get(f'/rooms/{seed_ids["room_id"]}/open-slots')

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'Missing required query param: date'


def test_get_open_slots_invalid_date_format(client, seed_ids):
    resp = client.get(f'/rooms/{seed_ids["room_id"]}/open-slots?date=03-08-2026')

    assert resp.status_code == 400
    assert resp.get_json()['error'] == (
        'Invalid date or time format. Use date=YYYY-MM-DD and start/end=HH:MM.'
    )


def test_get_open_slots_invalid_time_format(client, seed_ids):
    resp = client.get(f'/rooms/{seed_ids["room_id"]}/open-slots?date={TEST_DATE}&start=9am')

    assert resp.status_code == 400
    assert resp.get_json()['error'] == (
        'Invalid date or time format. Use date=YYYY-MM-DD and start/end=HH:MM.'
    )


def test_get_open_slots_end_before_start(client, seed_ids):
    resp = client.get(
        f'/rooms/{seed_ids["room_id"]}/open-slots?date={TEST_DATE}&start=18:00&end=09:00'
    )

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'end must be after start'


def test_get_open_slots_non_positive_slot_minutes(client, seed_ids):
    resp = client.get(
        f'/rooms/{seed_ids["room_id"]}/open-slots?date={TEST_DATE}&slot_minutes=0'
    )

    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'slot_minutes must be a positive integer'


def test_get_open_slots_non_numeric_slot_minutes_documents_silent_fallback(client, seed_ids):
    """
    Documents a gap, not correct behaviour: Werkzeug's type=int coercion falls
    back to the supplied default when the value will not parse, so junk is
    silently treated as the 30 minute default instead of being rejected. The
    explicit guard in the handler only catches values that do parse, like 0 or
    a negative number. If the handler starts validating this, expect a 400.
    """
    resp = client.get(
        f'/rooms/{seed_ids["room_id"]}/open-slots?date={TEST_DATE}&slot_minutes=abc'
    )

    assert resp.status_code == 200
    assert len(resp.get_json()['data']) == DEFAULT_SLOT_COUNT


def test_free_slots_route_does_not_exist(client, seed_ids):
    """
    There is no /rooms/<id>/free-slots route — the implemented name is
    open-slots. This test exists so the naming confusion fails loudly rather
    than silently if someone codes against the wrong URL.
    """
    assert client.get(f'/rooms/{seed_ids["room_id"]}/free-slots?date={TEST_DATE}').status_code == 404


# --------------------------------------------------------------------------
# GET /health (defined in app.py, not the rooms blueprint)
# --------------------------------------------------------------------------

def test_health_success(client):
    resp = client.get('/health')

    assert resp.status_code == 200
    assert resp.get_json() == {'status': 'ok', 'service': 'conference-room-booking'}


def test_health_rejects_post(client):
    """The route is GET-only, so anything else is a 405."""
    assert client.post('/health').status_code == 405
