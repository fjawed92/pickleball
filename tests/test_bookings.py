"""Money-path tests: double booking, included hours, cancellation."""
from decimal import Decimal

import pytest

from app.bookings import services
from tests.conftest import tomorrow_first_slot


def test_double_booking_is_rejected(app, db, member, nonmember, court):
    start = tomorrow_first_slot(court)

    first = services.create_booking(member, court, start)
    assert first.status == "confirmed"  # member has included hours

    # A second person trying the exact same slot must be turned away.
    with pytest.raises(services.SlotTakenError):
        services.create_booking(nonmember, court, start)


def test_database_index_blocks_simultaneous_booking(app, db, member, court):
    """Even if application code misses the conflict, the DB index catches it."""
    from sqlalchemy.exc import IntegrityError

    from app.models import Booking

    start = tomorrow_first_slot(court).replace(tzinfo=None)
    end = start
    db.session.add(Booking(user_id=member.id, court_id=court.id,
                           start_time=start, end_time=end, status="confirmed"))
    db.session.commit()

    db.session.add(Booking(user_id=member.id, court_id=court.id,
                           start_time=start, end_time=end, status="confirmed"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_included_hours_are_deducted_and_returned(app, db, member, court):
    sub = member.active_subscription
    assert float(sub.hours_used_this_period) == 0

    # Book 2 days out so the cancellation is safely outside the 24h cutoff.
    start = tomorrow_first_slot(court, days_ahead=2)
    booking = services.create_booking(member, court, start)

    # Confirmed instantly, free, and one hour burned.
    assert booking.status == "confirmed"
    assert booking.used_included_hours is True
    assert booking.price_cents_charged == 0
    assert float(sub.hours_used_this_period) == 1.0

    # Free cancellation (>24h ahead) gives the hour back.
    result = services.cancel_booking(booking)
    assert result["hours_returned"] is True
    assert float(sub.hours_used_this_period) == 0


def test_member_out_of_hours_pays_discounted_rate(app, db, member, court):
    sub = member.active_subscription
    sub.hours_used_this_period = Decimal(sub.plan.included_hours_per_month)  # all used up
    db.session.commit()

    start = tomorrow_first_slot(court)
    booking = services.create_booking(member, court, start)

    # 10% member discount on the $20.00 slot = $18.00, pending payment.
    assert booking.status == "pending_payment"
    assert booking.price_cents_charged == 1800
    assert booking.used_included_hours is False


def test_nonmember_pays_full_price(app, db, nonmember, court):
    start = tomorrow_first_slot(court)
    booking = services.create_booking(nonmember, court, start)
    assert booking.status == "pending_payment"
    assert booking.price_cents_charged == 2000


def test_nonmember_cannot_book_past_their_window(app, db, nonmember, court):
    from datetime import timedelta

    start = tomorrow_first_slot(court) + timedelta(days=10)  # beyond 7-day window
    with pytest.raises(services.BookingError):
        services.create_booking(nonmember, court, start)
