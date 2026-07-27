from flask import Blueprint, request, jsonify
from app import db
from models import ConferenceRoom, Booking
from utils.conflict import find_open_slots
from datetime import datetime

# Defaults used by /rooms/<id>/open-slots when the caller does not override them.
DEFAULT_DAY_START = '09:00'
DEFAULT_DAY_END = '18:00'
DEFAULT_SLOT_MINUTES = 30

rooms_bp = Blueprint('rooms', __name__)

@rooms_bp.route('/rooms', methods=['GET'])
def get_rooms():
    rooms = ConferenceRoom.query.all()
    return jsonify({'data': [r.to_dict() for r in rooms], 'error': None, 'status': 200})

@rooms_bp.route('/rooms/<int:room_id>', methods=['GET'])
def get_room(room_id):
    room = ConferenceRoom.query.get(room_id)
    if not room:
        return jsonify({'data': None, 'error': 'Room not found', 'status': 404}), 404
    return jsonify({'data': room.to_dict(), 'error': None, 'status': 200})

@rooms_bp.route('/rooms/<int:room_id>/availability', methods=['GET'])
def get_availability(room_id):
    """
    Returns a room's booked time slots, optionally filtered by date.
    Optional query param: ?date=YYYY-MM-DD
    """
    date_str = request.args.get('date', type=str)
    query = Booking.query.filter(
        Booking.room_id == room_id,
        Booking.status == 'scheduled'
    )
    if date_str:
        try:
            target_date = datetime.fromisoformat(date_str).date()
            query = query.filter(db.func.date(Booking.start_time) == target_date)
        except ValueError:
            return jsonify({'data': None, 'error': 'Invalid date format. Use YYYY-MM-DD.', 'status': 400}), 400
    bookings = query.all()
    return jsonify({'data': [b.to_dict() for b in bookings], 'error': None, 'status': 200})

@rooms_bp.route('/rooms/<int:room_id>/open-slots', methods=['GET'])
def get_open_slots(room_id):
    """
    Returns the time slots that are still free for a room on a given day.

    Required query param: ?date=YYYY-MM-DD
    Optional query params:
        ?start=HH:MM          start of the working day (default 09:00)
        ?end=HH:MM            end of the working day (default 18:00)
        ?slot_minutes=N       slot length in minutes (default 30)
    """
    room = ConferenceRoom.query.get(room_id)
    if not room:
        return jsonify({'data': None, 'error': 'Room not found', 'status': 404}), 404

    date_str = request.args.get('date', type=str)
    if not date_str:
        return jsonify({'data': None, 'error': 'Missing required query param: date', 'status': 400}), 400

    start_str = request.args.get('start', default=DEFAULT_DAY_START, type=str)
    end_str = request.args.get('end', default=DEFAULT_DAY_END, type=str)
    try:
        target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        window_start = datetime.combine(target_date, datetime.strptime(start_str, '%H:%M').time())
        window_end = datetime.combine(target_date, datetime.strptime(end_str, '%H:%M').time())
    except ValueError:
        return jsonify({'data': None, 'error': 'Invalid date or time format. Use date=YYYY-MM-DD and start/end=HH:MM.', 'status': 400}), 400

    if window_end <= window_start:
        return jsonify({'data': None, 'error': 'end must be after start', 'status': 400}), 400

    slot_minutes = request.args.get('slot_minutes', default=DEFAULT_SLOT_MINUTES, type=int)
    if not slot_minutes or slot_minutes <= 0:
        return jsonify({'data': None, 'error': 'slot_minutes must be a positive integer', 'status': 400}), 400

    slots = find_open_slots(room_id, window_start, window_end, slot_minutes)
    return jsonify({'data': slots, 'error': None, 'status': 200})
