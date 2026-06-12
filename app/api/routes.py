"""
JSON API (v1) for the future mobile app.

Uses the same session auth as the website for now. When we add token
auth in Phase 2, only the `api_auth_required` decorator below needs to
change — every endpoint already goes through it.
"""
from datetime import date
from functools import wraps

from flask import jsonify, request
from flask_login import current_user

from app.api import api_bp
from app.bookings import services as booking_services
from app.models import Booking, Court
from app.utils import timezones as tzu


def api_auth_required(view):
    """Session-based auth that returns JSON 401 instead of a login redirect.

    Phase 2: swap the inside of this decorator for token auth (e.g. check
    an Authorization header) without touching any endpoint code.
    """
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({"error": "authentication required"}), 401
        return view(*args, **kwargs)
    return wrapped


def _booking_json(b: Booking) -> dict:
    return {
        "id": b.id,
        "court": b.court.name,
        "court_id": b.court_id,
        "start_time_utc": tzu.as_utc(b.start_time).isoformat(),
        "end_time_utc": tzu.as_utc(b.end_time).isoformat(),
        "start_time_local": tzu.fmt_dt(b.start_time),
        "status": b.status,
        "price_cents": b.price_cents_charged,
        "used_included_hours": b.used_included_hours,
    }


@api_bp.route("/courts")
def courts():
    active = Court.query.filter_by(is_active=True).order_by(Court.name).all()
    return jsonify(
        [
            {
                "id": c.id,
                "name": c.name,
                "open_time": c.open_time.strftime("%H:%M"),
                "close_time": c.close_time.strftime("%H:%M"),
                "slot_minutes": c.slot_minutes,
                "price_cents_per_slot": c.price_cents_per_slot,
            }
            for c in active
        ]
    )


@api_bp.route("/availability")
def availability():
    """Slot availability for every active court on ?date=YYYY-MM-DD."""
    try:
        local_date = date.fromisoformat(request.args.get("date", ""))
    except ValueError:
        local_date = tzu.to_facility(tzu.utc_now()).date()

    result = []
    for court in Court.query.filter_by(is_active=True).order_by(Court.name):
        slots = booking_services.slots_for_court_on_date(court, local_date)
        result.append(
            {
                "court_id": court.id,
                "court": court.name,
                "slots": [
                    {
                        "start_utc": s["start_utc"].isoformat(),
                        "label": s["label"],
                        "status": s["status"],
                    }
                    for s in slots
                ],
            }
        )
    return jsonify({"date": local_date.isoformat(), "timezone": tzu.zone_label(), "courts": result})


@api_bp.route("/my/bookings")
@api_auth_required
def my_bookings():
    bookings = current_user.bookings.order_by(Booking.start_time.desc()).limit(100).all()
    return jsonify([_booking_json(b) for b in bookings])


@api_bp.route("/my/membership")
@api_auth_required
def my_membership():
    sub = current_user.active_subscription
    if sub is None:
        return jsonify({"membership": None})
    return jsonify(
        {
            "membership": {
                "plan": sub.plan.name,
                "status": sub.status,
                "included_hours_per_month": sub.plan.included_hours_per_month,
                "hours_used_this_period": float(sub.hours_used_this_period),
                "hours_remaining": sub.hours_remaining,
                "booking_discount_percent": sub.plan.booking_discount_percent,
                "advance_booking_days": sub.plan.advance_booking_days,
                "current_period_end_utc": (
                    tzu.as_utc(sub.current_period_end).isoformat()
                    if sub.current_period_end
                    else None
                ),
            }
        }
    )
