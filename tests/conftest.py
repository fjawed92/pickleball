"""Shared test fixtures: an in-memory app + database with seed-like data."""
import pytest

from app import create_app
from app.extensions import db as _db
from app.models import Court, Facility, MembershipPlan, Subscription, User
from config import TestConfig


@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        _db.create_all()

        _db.session.add(Facility(name="Test Facility", timezone="America/Chicago"))

        member = User(email="member@example.com", first_name="Pat", last_name="Player")
        member.set_password("password123")
        nonmember = User(email="guest@example.com", first_name="Gail", last_name="Guest")
        nonmember.set_password("password123")
        _db.session.add_all([member, nonmember])

        court = Court(name="Court 1", price_cents_per_slot=2000)
        _db.session.add(court)

        plan = MembershipPlan(
            name="Basic",
            price_cents=4900,
            included_hours_per_month=4,
            booking_discount_percent=10,
            advance_booking_days=14,
            stripe_price_id="price_test_basic",
        )
        _db.session.add(plan)
        _db.session.flush()

        sub = Subscription(
            user_id=member.id,
            plan_id=plan.id,
            stripe_subscription_id="sub_test_1",
            status="active",
            hours_used_this_period=0,
        )
        _db.session.add(sub)
        _db.session.commit()

        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def db(app):
    return _db


@pytest.fixture()
def member(db):
    return User.query.filter_by(email="member@example.com").one()


@pytest.fixture()
def nonmember(db):
    return User.query.filter_by(email="guest@example.com").one()


@pytest.fixture()
def court(db):
    return Court.query.filter_by(name="Court 1").one()


def tomorrow_first_slot(court, days_ahead=1):
    """A valid, definitely-in-the-future slot start for tests.

    Use days_ahead=2 when the test needs the slot to be safely more than
    24 hours away (the free-cancellation cutoff).
    """
    from datetime import timedelta

    from app.bookings.services import slots_for_court_on_date
    from app.utils import timezones as tzu

    local_date = tzu.to_facility(tzu.utc_now()).date() + timedelta(days=days_ahead)
    slots = slots_for_court_on_date(court, local_date)
    return next(s["start_utc"] for s in slots if s["status"] == "available")
