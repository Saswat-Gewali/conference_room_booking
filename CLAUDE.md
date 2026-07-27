# Conference Room Booking System

## Project Overview
A small JSON REST API for booking shared conference rooms across an office. Employees
(or the internal tools acting on their behalf — a booking UI, a Slack bot, a calendar
sync job) use it to list rooms, check when a room is free, and reserve a time slot
without double-booking anyone. The server owns the conflict rules: every create and
reschedule is checked against existing reservations for that room and rejected with a
`409` if the slot overlaps.

CRUD coverage:
- **Bookings — full CRUD.** Create (`POST /bookings`), read one or many with optional
  `room_id` / `organizer_id` filters, reschedule (`PUT /bookings/<id>`, start/end only),
  and cancel (`DELETE /bookings/<id>`). Cancel is a **soft delete** — the row stays and
  `status` flips to `cancelled`.
- **Rooms — read-only.** List, fetch one, plus two derived views: `availability`
  (the room's booked slots) and `open-slots` (the free slots in a working-day window).
  There is no route to create, edit, or delete a room; rooms come from the seed script.
- **Employees — no routes.** The model and seed data exist, and bookings reference
  employees by `organizer_id`, but nothing is exposed over HTTP yet.

There is no authentication, no pagination, and no timezone handling — all datetimes are
naive ISO 8601 strings.

## Tech Stack
- Language: Python 3.11
- Framework: Flask 3.0
- ORM: Flask-SQLAlchemy 3.1
- Database: SQLite (db/bookings.db)
- Tests: pytest 8.2 + pytest-cov (the `tests/` package is currently empty)

## Project Structure
```
conference_room_booking/
├── app.py                  # App factory (create_app), SQLAlchemy instance `db`,
│                           #   blueprint registration, /health route, module-level `app`
├── models.py               # ConferenceRoom, Employee, Booking — each with .to_dict()
├── requirements.txt        # Pinned deps (Flask, Flask-SQLAlchemy, SQLAlchemy, pytest)
├── .env.example            # FLASK_ENV / FLASK_DEBUG template (.env is gitignored)
│
├── routes/                 # One blueprint per resource, registered in create_app()
│   ├── __init__.py
│   ├── bookings.py         # bookings_bp — GET/POST /bookings, GET/PUT/DELETE /bookings/<id>
│   └── rooms.py            # rooms_bp — GET /rooms, /rooms/<id>,
│                           #   /rooms/<id>/availability, /rooms/<id>/open-slots
│
├── utils/                  # Pure-ish business logic, no Flask imports
│   ├── __init__.py
│   └── conflict.py         # check_overlap() and find_open_slots() — the scheduling rules
│
├── db/
│   ├── __init__.py
│   ├── seed_data.py        # Drops + recreates + seeds 5 rooms, 10 employees, 20 bookings
│   └── bookings.db         # SQLite file, gitignored — regenerate with the seed script
│
└── tests/                  # pytest package (empty — no tests written yet)
```

Dependency direction is one-way: `routes/` → `utils/` → `models.py` → `app.py`.
Nothing in `utils/` imports Flask, and nothing imports back "up" the chain.

## Coding Conventions
Rules the existing code follows consistently — match them in new code.

1. **Every JSON response uses the same envelope**, success or failure:
   `{'data': ..., 'error': ..., 'status': <int>}`. On success `error` is `None`; on
   failure `data` is `None` and `error` is a human-readable string.
2. **The HTTP status is returned in two places.** It goes in the envelope's `status`
   field *and* as the second element of the Flask return tuple — e.g.
   `return jsonify({...,'status': 404}), 404`. The one exception is plain `200`
   responses, which omit the tuple and rely on Flask's default.
3. **Validate before you touch the session.** Routes check in a fixed order: payload
   present → required fields present → parse datetimes → `end > start` → conflict check
   → only then build the model and `db.session.commit()`. Keep that order; it means a
   bad request never partially writes.
4. **Blueprints are named `<resource>_bp`** and live in `routes/<resource>.py`, one
   blueprint per file, registered in `create_app()`. Routes are unprefixed
   (`/bookings`, not `/api/v1/bookings`).
5. **Every model exposes `to_dict()`**, and routes serialize *only* through it — no
   hand-built dicts in route handlers. Datetimes are emitted with `.isoformat()`.
6. **Business logic lives in `utils/`, not in routes.** Route functions parse and
   validate input, then delegate the actual scheduling decision. `utils/conflict.py`
   imports models directly and never imports Flask.
7. **Snake_case everywhere** for fields, query params, and JSON keys — the JSON keys
   are the model attribute names verbatim (`room_id`, `start_time`, `meeting_title`).
8. **Tunable defaults are module-level constants**, uppercase, with a comment saying
   where they apply — see `DEFAULT_DAY_START` / `DEFAULT_DAY_END` /
   `DEFAULT_SLOT_MINUTES` in `routes/rooms.py:8-10`.
9. **Non-obvious functions get a docstring** listing Args/Returns and, where it matters,
   the reasoning behind the rule (see `utils/conflict.py`). Inline comments are rare.

## Do Not Touch
- **`utils/conflict.py` — the overlap comparison operators.** `check_overlap()` and
  `find_open_slots()` both use *strict* `<` / `>` (`start_time < end` AND
  `end_time > start`). Loosening either to `<=` / `>=` would reject back-to-back
  bookings — a 09:00–09:30 meeting followed by 09:30–10:00 must stay legal. Both
  functions must be changed together; they encode the same rule.
- **The `{'data', 'error', 'status'}` response envelope.** Clients parse it directly.
  Changing the key names or dropping the envelope on any single route breaks every
  consumer, so don't "simplify" a handler to return a bare object.
- **`db/seed_data.py` calls `db.drop_all()`** before reseeding (`db/seed_data.py:16`).
  Never run it against anything but a throwaway local database, and don't repurpose it
  as a migration or top-up script — it destroys all existing data by design.
- **`Booking.status` and the soft-delete on cancel.** `DELETE /bookings/<id>` sets
  `status = 'cancelled'` rather than removing the row, and both conflict functions plus
  `/rooms/<id>/availability` filter on `status == 'scheduled'`. Switching to a hard
  delete would silently change what those queries see. `'scheduled'` and `'cancelled'`
  are the only two values in use.

## Useful Context
- **Run it.** `pip install -r requirements.txt`, then `python db/seed_data.py` from the
  project root (it inserts `..` on `sys.path` itself, so it must be invoked as
  `python db/seed_data.py`, not from inside `db/`), then `python app.py` → serves on
  `http://127.0.0.1:5000` with `debug=True`. `GET /health` is the smoke test.
  `db/bookings.db` is gitignored, so a fresh clone has no database until you seed —
  and `create_app()` calls `db.create_all()` at import time, so an unseeded run gives
  you empty tables rather than an error.
- **Imports assume the project root is the working directory.** `app.py` does
  `from routes.bookings import bookings_bp` and `models.py` does `from app import db` —
  absolute, root-relative imports with no package prefix. Running a module from a
  subdirectory, or renaming the top-level files, breaks the import graph. There's a
  deliberate circular-import dance here: `app.py` defines `db`, `models.py` imports it,
  and `create_app()` imports the blueprints *inside* the function body so the module is
  fully loaded first. Keep those imports function-local.
- **`PUT /bookings/<id>` only reschedules.** It reads `start_time` and `end_time` and
  ignores everything else in the payload — you cannot change `meeting_title`,
  `attendees`, `room_id`, or `organizer_id` through the API. Both time fields are also
  effectively required: the handler indexes `data['start_time']` directly, so omitting
  one raises `KeyError` and returns a 500 rather than a clean 400.
- **Foreign keys aren't validated on create.** `POST /bookings` never checks that
  `room_id` or `organizer_id` exist, and SQLite doesn't enforce FKs by default — a
  booking for room 999 will be accepted. Validate explicitly if you need it.
- **`/rooms/<id>/open-slots` walks the window in fixed steps** and drops a trailing
  remainder shorter than `slot_minutes` (a 09:00–18:00 window at 50-minute slots loses
  the last 10 minutes). It also matches bookings against the whole window rather than by
  calendar date, so a meeting running past midnight still blocks the slots it covers —
  unlike `/rooms/<id>/availability`, which filters with `db.func.date(start_time)`.
- **`SECRET_KEY` is hardcoded** to `'workshop-secret-key'` in `app.py:12`. Fine for the
  workshop, not for anything real. `.env.example` exists but nothing loads a `.env` yet
  (there's no `python-dotenv` dependency) — the `FLASK_ENV`/`FLASK_DEBUG` values are
  aspirational.

## API Examples
Assumes the server is running on `http://localhost:5000` and the DB has been seeded.

```bash
# Health check
curl http://localhost:5000/health

# List all rooms
curl http://localhost:5000/rooms

# Get one room
curl http://localhost:5000/rooms/1

# What's already booked in room 1 on a given day
curl "http://localhost:5000/rooms/1/availability?date=2025-07-01"

# Free 30-minute slots in room 1, default 09:00–18:00 working day
curl "http://localhost:5000/rooms/1/open-slots?date=2025-07-01"

# Free 60-minute slots in a custom window
curl "http://localhost:5000/rooms/1/open-slots?date=2025-07-01&start=08:00&end=20:00&slot_minutes=60"

# List all bookings, or filter by room / organizer
curl http://localhost:5000/bookings
curl "http://localhost:5000/bookings?room_id=1"
curl "http://localhost:5000/bookings?room_id=1&organizer_id=2"

# Get one booking
curl http://localhost:5000/bookings/1

# Create a booking (201 on success, 409 if the slot overlaps)
curl -X POST http://localhost:5000/bookings \
  -H "Content-Type: application/json" \
  -d '{
        "room_id": 1,
        "organizer_id": 2,
        "start_time": "2025-08-01T14:00:00",
        "end_time": "2025-08-01T15:00:00",
        "meeting_title": "Q3 Planning",
        "attendees": 8
      }'

# Reschedule a booking — start_time and end_time only, both required
curl -X PUT http://localhost:5000/bookings/1 \
  -H "Content-Type: application/json" \
  -d '{"start_time": "2025-08-01T16:00:00", "end_time": "2025-08-01T17:00:00"}'

# Cancel a booking (soft delete — returns the booking with status "cancelled")
curl -X DELETE http://localhost:5000/bookings/1
```

Typical success shape:
```json
{"data": {"id": 21, "room_id": 1, "organizer_id": 2,
          "start_time": "2025-08-01T14:00:00", "end_time": "2025-08-01T15:00:00",
          "meeting_title": "Q3 Planning", "attendees": 8, "status": "scheduled"},
 "error": null, "status": 201}
```

Typical error shape:
```json
{"data": null, "error": "Time slot conflicts with existing booking", "status": 409}
```
