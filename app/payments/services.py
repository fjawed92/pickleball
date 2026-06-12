"""
Stripe integration: creating Checkout sessions and processing webhooks.

The golden rule: the WEBHOOK is the source of truth. A booking only
becomes 'confirmed' and a subscription only becomes 'active' when Stripe
tells us the money actually moved — never on the success-page redirect
(users can close the tab, or fake the URL).
"""
from datetime import datetime, timezone

import stripe
from flask import current_app, url_for
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Booking, Facility, MembershipPlan, Payment, Subscription, User
from app.utils import timezones as tzu


def _init_stripe():
    stripe.api_key = current_app.config["STRIPE_SECRET_KEY"]


def get_or_create_stripe_customer(user: User) -> str:
    """Every paying user gets one Stripe customer record, reused forever."""
    _init_stripe()
    if user.stripe_customer_id:
        return user.stripe_customer_id
    customer = stripe.Customer.create(
        email=user.email,
        name=f"{user.first_name} {user.last_name}",
        metadata={"user_id": user.id},
    )
    user.stripe_customer_id = customer.id
    db.session.commit()
    return customer.id


# --------------------------------------------------------------------------
# Checkout sessions
# --------------------------------------------------------------------------

def create_booking_checkout_session(booking: Booking) -> str:
    """One-time payment for a court slot. Returns the Stripe-hosted URL."""
    _init_stripe()
    facility = Facility.get()
    customer_id = get_or_create_stripe_customer(booking.user)

    session = stripe.checkout.Session.create(
        mode="payment",
        customer=customer_id,
        line_items=[
            {
                "price_data": {
                    "currency": "usd",
                    "unit_amount": booking.price_cents_charged,
                    "product_data": {
                        "name": f"{booking.court.name} — {tzu.fmt_dt(booking.start_time)}",
                        "description": f"Court booking at {facility.name}" if facility else "Court booking",
                    },
                },
                "quantity": 1,
            }
        ],
        # Tie the Stripe session back to our booking so the webhook knows
        # which booking to confirm.
        metadata={"kind": "booking", "booking_id": str(booking.id)},
        success_url=url_for("bookings.success", booking_id=booking.id, _external=True),
        cancel_url=url_for("bookings.calendar", _external=True),
        # Stripe expires the checkout page after 30 minutes, matching our
        # pending-booking cleanup job.
        expires_at=int(tzu.utc_now().timestamp()) + 30 * 60,
    )
    booking.stripe_checkout_session_id = session.id
    db.session.commit()
    return session.url


def create_subscription_checkout_session(user: User, plan: MembershipPlan) -> str:
    """Stripe Checkout in subscription mode for a membership plan."""
    _init_stripe()
    if not plan.stripe_price_id:
        raise ValueError("This plan has no Stripe price ID configured yet.")

    customer_id = get_or_create_stripe_customer(user)
    session = stripe.checkout.Session.create(
        mode="subscription",
        customer=customer_id,
        line_items=[{"price": plan.stripe_price_id, "quantity": 1}],
        metadata={"kind": "subscription", "user_id": str(user.id), "plan_id": str(plan.id)},
        success_url=url_for("memberships.manage", _external=True) + "?checkout=success",
        cancel_url=url_for("memberships.plans", _external=True),
    )
    return session.url


def create_billing_portal_session(user: User) -> str:
    """Stripe's hosted billing portal — card updates and cancellations
    happen there so we don't have to build any of it."""
    _init_stripe()
    customer_id = get_or_create_stripe_customer(user)
    session = stripe.billing_portal.Session.create(
        customer=customer_id,
        return_url=url_for("memberships.manage", _external=True),
    )
    return session.url


# --------------------------------------------------------------------------
# Webhook processing
# --------------------------------------------------------------------------

def _ts_to_naive_utc(ts) -> datetime | None:
    """Stripe sends Unix timestamps; we store naive-UTC datetimes."""
    if not ts:
        return None
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).replace(tzinfo=None)


def _record_event(event, *, user_id=None, booking_id=None, subscription_id=None,
                  amount_cents=0, type_="booking", status="succeeded") -> bool:
    """Insert the Payment row that marks this event as processed.

    Returns False if this exact Stripe event was already processed
    (webhooks can be delivered twice) — callers must then skip all work.
    """
    payment = Payment(
        user_id=user_id,
        booking_id=booking_id,
        subscription_id=subscription_id,
        amount_cents=amount_cents,
        type=type_,
        stripe_event_id=event["id"],
        status=status,
    )
    db.session.add(payment)
    try:
        db.session.commit()
        return True
    except IntegrityError:
        db.session.rollback()
        return False


def handle_event(event) -> str:
    """Dispatch a verified Stripe event. Returns a short result string
    (handy for logs and tests)."""
    # Skip duplicates BEFORE doing any work.
    if Payment.query.filter_by(stripe_event_id=event["id"]).first():
        return "duplicate"

    handlers = {
        "checkout.session.completed": _handle_checkout_completed,
        "invoice.paid": _handle_invoice_paid,
        "customer.subscription.updated": _handle_subscription_updated,
        "customer.subscription.deleted": _handle_subscription_deleted,
        "charge.refunded": _handle_charge_refunded,
    }
    handler = handlers.get(event["type"])
    if handler is None:
        return "ignored"
    return handler(event)


def _handle_checkout_completed(event) -> str:
    session = event["data"]["object"]
    meta = session.get("metadata") or {}

    if meta.get("kind") == "booking":
        booking = db.session.get(Booking, int(meta["booking_id"]))
        if booking is None:
            return "booking-not-found"
        if not _record_event(
            event,
            user_id=booking.user_id,
            booking_id=booking.id,
            amount_cents=session.get("amount_total") or booking.price_cents_charged,
            type_="booking",
        ):
            return "duplicate"
        # Money confirmed — NOW the booking is real.
        booking.status = "confirmed"
        booking.stripe_payment_intent_id = session.get("payment_intent")
        db.session.commit()
        return "booking-confirmed"

    if meta.get("kind") == "subscription":
        user = db.session.get(User, int(meta["user_id"]))
        plan = db.session.get(MembershipPlan, int(meta["plan_id"]))
        if user is None or plan is None:
            return "subscription-target-not-found"

        stripe_sub_id = session.get("subscription")
        sub = Subscription.query.filter_by(stripe_subscription_id=stripe_sub_id).first()
        if sub is None:
            sub = Subscription(
                user_id=user.id,
                plan_id=plan.id,
                stripe_subscription_id=stripe_sub_id,
                status="active",
                hours_used_this_period=0,
            )
            db.session.add(sub)
            db.session.flush()

        if not _record_event(
            event,
            user_id=user.id,
            subscription_id=sub.id,
            amount_cents=session.get("amount_total") or plan.price_cents,
            type_="subscription",
        ):
            return "duplicate"
        sub.status = "active"
        db.session.commit()
        return "subscription-activated"

    return "ignored"


def _handle_invoice_paid(event) -> str:
    """A subscription invoice was paid — start of a new billing period.

    This is where we reset the member's included-hours counter.
    """
    invoice = event["data"]["object"]
    stripe_sub_id = invoice.get("subscription")
    if not stripe_sub_id:
        return "ignored"

    sub = Subscription.query.filter_by(stripe_subscription_id=stripe_sub_id).first()
    if sub is None:
        return "subscription-not-found"

    if not _record_event(
        event,
        user_id=sub.user_id,
        subscription_id=sub.id,
        amount_cents=invoice.get("amount_paid") or 0,
        type_="subscription",
    ):
        return "duplicate"

    sub.status = "active"
    # Pull period dates off the invoice line if present.
    lines = (invoice.get("lines") or {}).get("data") or []
    period = (lines[0].get("period") if lines else None) or {}
    new_start = _ts_to_naive_utc(period.get("start"))
    new_end = _ts_to_naive_utc(period.get("end"))

    # Only reset hours when the period actually moved forward (the very
    # first invoice and each renewal), so a duplicate-ish event mid-period
    # can't hand out free hours.
    if new_start and (sub.current_period_start is None or new_start > sub.current_period_start):
        sub.hours_used_this_period = 0
        sub.current_period_start = new_start
        sub.current_period_end = new_end
    db.session.commit()
    return "invoice-processed"


def _handle_subscription_updated(event) -> str:
    stripe_sub = event["data"]["object"]
    sub = Subscription.query.filter_by(stripe_subscription_id=stripe_sub["id"]).first()
    if sub is None:
        return "subscription-not-found"
    if not _record_event(event, user_id=sub.user_id, subscription_id=sub.id,
                         amount_cents=0, type_="subscription", status="info"):
        return "duplicate"

    # Map Stripe's statuses onto ours.
    status_map = {
        "active": "active",
        "past_due": "past_due",
        "canceled": "canceled",
        "unpaid": "past_due",
        "incomplete": "incomplete",
        "incomplete_expired": "canceled",
        "trialing": "active",
    }
    sub.status = status_map.get(stripe_sub.get("status"), sub.status)
    if stripe_sub.get("current_period_start"):
        sub.current_period_start = _ts_to_naive_utc(stripe_sub["current_period_start"])
        sub.current_period_end = _ts_to_naive_utc(stripe_sub["current_period_end"])
    db.session.commit()
    return "subscription-updated"


def _handle_subscription_deleted(event) -> str:
    stripe_sub = event["data"]["object"]
    sub = Subscription.query.filter_by(stripe_subscription_id=stripe_sub["id"]).first()
    if sub is None:
        return "subscription-not-found"
    if not _record_event(event, user_id=sub.user_id, subscription_id=sub.id,
                         amount_cents=0, type_="subscription", status="info"):
        return "duplicate"
    sub.status = "canceled"
    db.session.commit()
    return "subscription-canceled"


def _handle_charge_refunded(event) -> str:
    """Record refunds (issued from our cancel flow or the Stripe dashboard)."""
    charge = event["data"]["object"]
    intent_id = charge.get("payment_intent")
    booking = (
        Booking.query.filter_by(stripe_payment_intent_id=intent_id).first()
        if intent_id
        else None
    )
    if not _record_event(
        event,
        user_id=booking.user_id if booking else None,
        booking_id=booking.id if booking else None,
        amount_cents=-(charge.get("amount_refunded") or 0),  # negative = money out
        type_="booking",
        status="refunded",
    ):
        return "duplicate"
    # If the refund came from the Stripe dashboard (not our cancel flow),
    # make sure the booking is released too.
    if booking and booking.status in ("confirmed", "pending_payment"):
        booking.status = "canceled"
        booking.canceled_at = tzu.utc_now().replace(tzinfo=None)
    db.session.commit()
    return "refund-recorded"
