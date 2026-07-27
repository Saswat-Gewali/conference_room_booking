"""
Shared pytest fixtures for the conference room booking API.

Every test gets its own Flask app bound to a fresh in-memory SQLite database,
so tests never touch db/bookings.db and never see each other's writes.

The test app is assembled here rather than by calling app.create_app() because
create_app() hardcodes the on-disk SQLite path (app.py:10) and Flask-SQLAlchemy
builds its engines eagerly inside init_app(), so the URI cannot be swapped after
the fact. The db instance, models and blueprints are imported from the real
modules, so the code under test is the production code — only the config differs.
If create_app() ever gains routes or config, mirror them in _make_test_app().

Run from the project root: pytest
"""
import pytest
from flask import Flask

from app import db
from models import ConferenceRoom, Employee
from routes.bookings import bookings_bp
from routes.rooms import rooms_bp

# Flask-SQLAlchemy applies StaticPool + check_same_thread=False automatically for
# in-memory SQLite, so the app and the test share a single connection.
TEST_DATABASE_URI = 'sqlite://'

# The single room and employee every test starts with. Seeded into an empty
# database, so they always land on id 1.
SEED_ROOM = {'name': 'Test Room', 'capacity': 10, 'location': 'Building A, Floor 1'}
SEED_EMPLOYEE = {'name': 'Test Organizer', 'email': 'test.organizer@corp.com', 'department': 'Engineering'}


def _make_test_app():
    """
    Build a Flask app wired exactly like create_app(), but pointed at an
    in-memory database and flagged for testing.

    Returns:
        An unconfigured-for-request Flask app with both blueprints registered.
    """
    app = Flask(__name__)
    app.config['SQLALCHEMY_DATABASE_URI'] = TEST_DATABASE_URI
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'test-secret-key'
    app.config['TESTING'] = True

    db.init_app(app)
    app.register_blueprint(bookings_bp)
    app.register_blueprint(rooms_bp)

    @app.route('/health')
    def health():
        return {'status': 'ok', 'service': 'conference-room-booking'}

    return app


@pytest.fixture
def app():
    """
    A Flask app on a fresh in-memory database, seeded with one conference room
    and one employee and no bookings.

    The app context stays pushed for the duration of the test, so a test can
    query models directly without pushing its own context.

    Yields:
        The configured Flask app.
    """
    app = _make_test_app()

    with app.app_context():
        db.create_all()
        db.session.add(ConferenceRoom(**SEED_ROOM))
        db.session.add(Employee(**SEED_EMPLOYEE))
        db.session.commit()

        yield app

        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    """
    Flask test client backed by the seeded in-memory database.

    Returns:
        A werkzeug test client — call .get()/.post()/.put()/.delete() on it.
    """
    return app.test_client()


@pytest.fixture
def seed_ids(app):
    """
    Primary keys of the seeded row(s), so tests don't hardcode 1.

    Returns:
        {'room_id': int, 'organizer_id': int}
    """
    return {
        'room_id': ConferenceRoom.query.filter_by(name=SEED_ROOM['name']).one().id,
        'organizer_id': Employee.query.filter_by(email=SEED_EMPLOYEE['email']).one().id,
    }
