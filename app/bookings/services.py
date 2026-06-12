"""
Booking business logic — every rule about money and court time lives here.

Routes call these functions; they never touch pricing or availability
logic themselves. That keeps the rules testable and in one place.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Booking, Court, User
from app.models.booking import BOOKING_ACTIVE_STATUSES
from app.utils import timezones as tzu


class BookingError(Exception):
    """A booking rule was violated; .args[0] is a user-friendly message."""


class SlotTakenError(BookingError):
    """Someone grabbed the slot first (caught at the database level)."""


# --------------------------------------------------------------------------
# Availability / slot grid
# --------------------------------------------------------------------------

def booking_window_days(user) -> int:
    """How many days ahead this user may book.

    Members get their plan's advance_booking_days (e.g. 14 or 21);
    everyone else gets the non-member default (7).
    """
    default_days = current_app.config["NON_MEMBER_ADVANCE_BOOKING_DAYS"]
    if user is not None and getattr(user, "is_authenticated", False):
        sub = user.active_subscription
        if sub and sub.status == "active":
            return sub.plan.advance_booking_days
    return default_days


def slots_for_court_on_date(court: Court, local_date: date) -> list[dict]:
    """Build the slot grid for one court on one facility-local date.

    Each slot: {"start_utc", "end_utc", "label", "status"} where status is
    'available', 'booked', or 'past'.
    """
    slots = []
    # Walk from opening to closing time in slot-sized steps, in LOCAL time,
    # converting each slot start to UTC (this also handles daylight-saving
    # days correctly, since the conversion happens per-slot).
    cursor = datetime.combine(local_date, court.open_time)
    closing = datetime.combine(local_date, court.close_time)
    now = tzu.utc_now()

    # All non-canceled bookings for this court on this date, keyed by start.
    day_start_utc = tzu.facility_to_utc(datetime.combine(local_date, court.open_time))
    day_end_utc = tzu.facility_to_utc(closing)
    booked_starts = {
        b.start_time.replace(tzinfo=timezone.utc)
        for b in court.bookings.filter(
            Booking.status.in_(BOOKING_ACTIVE_STATUSES),
            Booking.start_time >= day_start_utc.replace(tzinfo=None),
            Booking.start_time < day_end_utc.replace(tzinfo=None),
        )
    }

    step = timedelta(minutes=court.slot_minutes)
    while cursor + step <= closing:
        start_utc = tzu.facility_to_utc(cursor)
        if start_utc <= now:
            status = "past"
        elif start_utc in booked_starts:
            status = "booked"
        else:
            status = "available"
        slots.append(
            {
                "start_utc": start_utc,
                "end_utc": start_utc + step,
                "label": cursor.strftime("%-I:%M %p"),
                "status": status,
            }
        )
        cursor += step
    return slots


# --------------------------------------------------------------------------
# Pricing
# --------------------------------------------------------------------------

def quote_booking(user: User, court: Court, start_utc: datetime) -> dict:
    """Work out what this booking will cost this user.

    Returns {"price_cents", "uses_included_hours", "discount_percent"}.
      * Active member with enough included hours left -> free, hours deducted.
      * Active member out of hours -> court price minus their plan discount.
      * Everyone else -> full court price.
    """
    slot_hours = court.slot_minutes / 60
    sub = user.active_subscription if user else None

    if sub and sub.status == "active":
        if sub.hours_remaining >= slot_hours:
            return {"price_cents": 0, "uses_included_hours": True, "discount_percent": 0}
        discount = sub.plan.booking_discount_percent
        price = round(court.price_cents_per_slot * (100 - discount) / 100)
        return {"price_cents": price, "uses_included_hours": False, "discount_percent": discount}

    return {
        "price_cents": court.price_cents_per_slot,
        "uses_included_hours": False,
        "discount_percent": 0,
    }


# --------------------------------------------------------------------------
# Creating a booking
# --------------------------------------------------------------------------

def _validate_slot(user: User, court: Court, start_utc: datetime) -> None:
    """Make sure the requested slot is a real, bookable slot for this user."""
    if not court.is_active:
        raise BookingError("That court is not currently available.")

    now = tzu.utc_now()
    if start_utc <= now:
        raise BookingError("That time slot has already passed.")

    window = booking_window_days(user)
    local_today = tzu.to_facility(now).date()
    local_slot_date = tzu.to_facility(start_utc).date()
    if (local_slot_date - local_today).days > window:
        raise BookingError(
            f"You can book up to {window} days in advance. "
            "Members on higher plans can book further ahead."
        )

    # The slot must exactly match the court's grid (catches tampered form
    # values and slots outside opening hours).
    valid_starts = {
        s["start_utc"] for s in slots_for_court_on_date(court, local_slot_date)
    }
    if start_utc not in valid_starts:
        raise BookingError("That is not a valid time slot for this court.")


def create_booking(user: User, court: Court, start_utc: datetime,
                   paid_in_person: bool = False) -> Booking:
    """Create a booking, enforcing every rule. May raise BookingError.

    The returned booking is either:
      * status 'confirmed'        — covered by included hours or paid in person
      * status 'pending_payment'  — caller must send the user to Stripe Checkout
    """
    start_utc = tzu.as_utc(start_utc)
    _validate_slot(user, court, start_utc)

    # Friendly availability check first...
    conflict = Booking.query.filter(
        Booking.court_id == court.id,
        Booking.start_time == start_utc.replace(tzinfo=None),
        Booking.status.in_(BOOKING_ACTIVE_STATUSES),
    ).first()
    if conflict:
        raise SlotTakenError("Sorry, that slot was just booked by someone else.")

    quote = quote_booking(user, court, start_utc)
    end_utc = start_utc + timedelta(minutes=court.slot_minutes)

    booking = Booking(
        user_id=user.id,
        court_id=court.id,
        start_time=start_utc.replace(tzinfo=None),
        end_time=end_utc.replace(tzinfo=None),
        price_cents_charged=quote["price_cents"],
        used_included_hours=quote["uses_included_hours"],
        paid_in_person=paid_in_person,
    )

    if quote["uses_included_hours"]:
        # Covered by the membership: confirm instantly and burn the hours.
        booking.status = "confirmed"
        sub = user.active_subscription
        sub.hours_used_this_period = (
            Decimal(sub.hours_used_this_period) + Decimal(court.slot_minutes) / 60
        )
    elif paid_in_person or quote["price_cents"] == 0:
        booking.status = "confirmed"
    else:
        booking.status = "pending_payment"

    db.session.add(booking)
    try:
        # ...but the database's unique index is the real guarantee: if two
        # people hit "book" at the same instant, exactly one commit wins.
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise SlotTakenError("Sorry, that slot was just booked by someone else.")

    return booking


# --------------------------------------------------------------------------
# Cancellation + refunds
# --------------------------------------------------------------------------

def can_cancel_free(booking: Booking) -> bool:
    """Free cancellation up to FREE_CANCEL_HOURS (24) before start time."""
    cutoff_hours = current_app.config["FREE_CANCEL_HOURS"]
    start = booking.start_time.replace(tzinfo=timezone.utc)
    return tzu.utc_now() <= start - timedelta(hours=cutoff_hours)


def cancel_booking(booking: Booking, by_admin: bool = False) -> dict:
    """Cancel a booking, refunding money / returning hours when allowed.

    Returns {"refunded": bool, "hours_returned": bool} for the flash message.
    Admins may always cancel (and we refund/return hours regardless of the
    24-hour rule — the owner canceling on someone shouldn't cost them money).
    """
    if booking.status not in ("pending_payment", "confirmed"):
        raise BookingError("This booking can no longer be canceled.")

    start = booking.start_time.replace(tzinfo=timezone.utc)
    if start <= tzu.utc_now() and not by_admin:
        raise BookingError("This booking has already started.")

    refund_allowed = by_admin or can_cancel_free(booking)
    result = {"refunded": False, "hours_returned": False}

    if refund_allowed:
        if booking.used_included_hours:
            # Give the member their hours back.
            sub = booking.user.active_subscription
            if sub:
                hours = Decimal(str(booking.duration_hours))
                sub.hours_used_this_period = max(
                    Decimal(sub.hours_used_this_period) - hours, Decimal(0)
                )
                result["hours_returned"] = True
        elif booking.stripe_payment_intent_id and booking.price_cents_charged > 0:
            # Paid by card: issue a Stripe refund. The charge.refunded
            # webhook will record it in the payments table.
            import stripe

            stripe.api_key = current_app.config["STRIPE_SECRET_KEY"]
            stripe.Refund.create(payment_intent=booking.stripe_payment_intent_id)
            result["refunded"] = True

    booking.status = "canceled"
    booking.canceled_at = tzu.utc_now().replace(tzinfo=None)
    db.session.commit()
    return result


# --------------------------------------------------------------------------
# Background cleanup (run by APScheduler every 5 minutes)
# --------------------------------------------------------------------------

def expire_stale_pending_bookings() -> int:
    """Cancel pending_payment bookings older than 30 minutes.

    If someone starts checkout and never pays, this frees the slot back up.
    Returns the number of bookings expired.
    """
    minutes = current_app.config["PENDING_BOOKING_EXPIRY_MINUTES"]
    cutoff = (tzu.utc_now() - timedelta(minutes=minutes)).replace(tzinfo=None)
    stale = Booking.query.filter(
        Booking.status == "pending_payment",
        Booking.created_at < cutoff,
    ).all()
    for booking in stale:
        booking.status = "canceled"
        booking.canceled_at = tzu.utc_now().replace(tzinfo=None)

    # Housekeeping while we're here: mark confirmed bookings whose time has
    # passed as 'completed' so history pages read nicely.
    now_naive = tzu.utc_now().replace(tzinfo=None)
    finished = Booking.query.filter(
        Booking.status == "confirmed", Booking.end_time < now_naive
    ).all()
    for booking in finished:
        booking.status = "completed"

    if stale or finished:
        db.session.commit()
    return len(stale)
