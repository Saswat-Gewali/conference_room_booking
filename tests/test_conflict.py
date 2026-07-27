"""
Tests for utils.conflict.check_overlap.

check_overlap uses strict < / > comparisons on purpose, so the interesting
cases are the boundaries: an exact match conflicts, but a booking that starts
precisely when another ends does not. See utils/conflict.py for the rule.

All fixtures come from tests/conftest.py — the database starts with one room,
one employee and no bookings.
"""
from datetime import datetime

from app import db
from models import Booking
from utils.conflict import check_overlap

# Every booking in this module lives on the same arbitrary day, so the tests
# only have to talk about times.
TEST_DAY = datetime(2026, 8, 3)


def _at(hour, minute):
    """Return a datetime at the given time on TEST_DAY."""
    return TEST_DAY.replace(hour=hour, minute=minute)


def _add_booking(seed_ids, start, end, status='scheduled'):
    """
    Persist a booking on the seeded room so check_overlap has something to
    find.

    Args:
        seed_ids: the seed_ids fixture — supplies room_id and organizer_id
        start:    booking start (datetime)
        end:      booking end (datetime)
        status:   booking status; only 'scheduled' bookings block a slot

    Returns:
        The committed Booking.
    """
    booking = Booking(
        room_id=seed_ids['room_id'],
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


def test_no_overlap_on_empty_schedule(seed_ids):
    """An empty schedule can never conflict."""
    assert check_overlap(seed_ids['room_id'], _at(9, 0), _at(9, 30)) is False


def test_exact_overlap(seed_ids):
    """Identical start and end times conflict."""
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    assert check_overlap(seed_ids['room_id'], _at(9, 0), _at(9, 30)) is True


def test_partial_overlap(seed_ids):
    """Existing 09:00-09:30, new 09:25-09:45 — five minutes of collision."""
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    assert check_overlap(seed_ids['room_id'], _at(9, 25), _at(9, 45)) is True


def test_back_to_back_is_not_a_conflict(seed_ids):
    """
    Existing 09:00-09:30, new 09:30-10:00 — touching but not overlapping, so
    the slot is free. The mirror case (new booking ending exactly when the
    existing one starts) is the same rule seen from the other side.
    """
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    assert check_overlap(seed_ids['room_id'], _at(9, 30), _at(10, 0)) is False
    assert check_overlap(seed_ids['room_id'], _at(8, 30), _at(9, 0)) is False


def test_new_booking_fully_contains_existing(seed_ids):
    """New 08:30-10:00 swallows an existing 09:00-09:30."""
    _add_booking(seed_ids, _at(9, 0), _at(9, 30))

    assert check_overlap(seed_ids['room_id'], _at(8, 30), _at(10, 0)) is True
