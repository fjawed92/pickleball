"""Webhook tests: idempotency (the same Stripe event must only act once)."""
from decimal import Decimal

from app.models import Payment
from app.payments import services as payment_services
from tests.conftest import tomorrow_first_slot


def _checkout_completed_event(booking, event_id="evt_test_1"):
    """A minimal checkout.session.completed event, like Stripe would send."""
    return {
        "id": event_id,
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_test_1",
                "payment_intent": "pi_test_1",
                "amount_total": booking.price_cents_charged,
                "metadata": {"kind": "booking", "booking_id": str(booking.id)},
            }
        },
    }


def test_checkout_webhook_confirms_booking_exactly_once(app, db, nonmember, court):
    from app.bookings import services as booking_services

    start = tomorrow_first_slot(court)
    booking = booking_services.create_booking(nonmember, court, start)
    assert booking.status == "pending_payment"

    event = _checkout_completed_event(booking)

    # First delivery: booking confirmed, one payment row recorded.
    assert payment_services.handle_event(event) == "booking-confirmed"
    assert booking.status == "confirmed"
    assert booking.stripe_payment_intent_id == "pi_test_1"
    assert Payment.query.count() == 1

    # Stripe redelivers the same event: nothing happens twice.
    assert payment_services.handle_event(event) == "duplicate"
    assert Payment.query.count() == 1


def test_invoice_paid_resets_hours_only_for_new_period(app, db, member):
    sub = member.active_subscription
    sub.hours_used_this_period = Decimal("3.0")
    db.session.commit()

    event = {
        "id": "evt_invoice_1",
        "type": "invoice.paid",
        "data": {
            "object": {
                "subscription": "sub_test_1",
                "amount_paid": 4900,
                "lines": {"data": [{"period": {"start": 1893456000, "end": 1896134400}}]},
            }
        },
    }

    assert payment_services.handle_event(event) == "invoice-processed"
    assert float(sub.hours_used_this_period) == 0  # new period -> fresh hours
    assert sub.status == "active"

    # Duplicate delivery is skipped entirely.
    sub.hours_used_this_period = Decimal("2.0")
    db.session.commit()
    assert payment_services.handle_event(event) == "duplicate"
    assert float(sub.hours_used_this_period) == 2.0  # untouched
