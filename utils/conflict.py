from models import Booking
from datetime import timedelta

def check_overlap(room_id, start_time, end_time, exclude_id=None):
    """
    Check whether a proposed booking slot overlaps with any existing
    scheduled bookings for a given conference room.

    Two bookings overlap when one starts before the other ends AND ends
    after the other starts. This uses strict less-than comparisons so that
    back-to-back bookings (e.g. 09:00-09:30 followed by 09:30-10:00)
    are correctly allowed.

    Args:
        room_id:     ID of the conference room whose schedule to check
        start_time:  Proposed booking start (datetime)
        end_time:    Proposed booking end (datetime)
        exclude_id:  Optional booking ID to ignore (used during rescheduling)

    Returns:
        True if an overlap exists, False if the slot is free
    """
    query = Booking.query.filter(
        Booking.room_id == room_id,
        Booking.status == 'scheduled',
        Booking.start_time < end_time,
        Booking.end_time > start_time,
    )
    if exclude_id:
        query = query.filter(Booking.id != exclude_id)
    return query.first() is not None

def find_open_slots(room_id, window_start, window_end, slot_minutes):
    """
    Split a time window into fixed-length slots and return the ones that are
    free for a given conference room.

    A slot is free when no scheduled booking overlaps it, using the same
    strict comparisons as check_overlap so that a slot starting exactly when
    a booking ends still counts as open. Bookings are matched against the
    whole window rather than by calendar date, so a meeting that runs across
    midnight still blocks the slots it covers.

    Args:
        room_id:       ID of the conference room whose schedule to check
        window_start:  Start of the search window (datetime)
        window_end:    End of the search window (datetime)
        slot_minutes:  Length of each candidate slot, in minutes

    Returns:
        List of {'start_time': iso, 'end_time': iso} dicts, in ascending order.
        A trailing remainder shorter than slot_minutes is not returned.
    """
    bookings = Booking.query.filter(
        Booking.room_id == room_id,
        Booking.status == 'scheduled',
        Booking.start_time < window_end,
        Booking.end_time > window_start,
    ).all()

    step = timedelta(minutes=slot_minutes)
    slots = []
    slot_start = window_start
    while slot_start + step <= window_end:
        slot_end = slot_start + step
        taken = any(b.start_time < slot_end and b.end_time > slot_start for b in bookings)
        if not taken:
            slots.append({'start_time': slot_start.isoformat(), 'end_time': slot_end.isoformat()})
        slot_start = slot_end
    return slots
