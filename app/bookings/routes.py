"""Booking routes: calendar, confirm-and-book, my bookings, cancel.

All business rules live in services.py — these routes just parse input,
call a service function, and render a template.
"""
from datetime import date, datetime, timedelta, timezone

from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.bookings import bookings_bp
from app.bookings import services
from app.extensions import db
from app.models import Booking, Court
from app.utils import timezones as tzu


def _parse_date(value: str | None) -> date:
    """Parse ?date=YYYY-MM-DD, falling back to today (facility time)."""
    today = tzu.to_facility(tzu.utc_now()).date()
    if not value:
        return today
    try:
        return date.fromisoformat(value)
    except ValueError:
        return today


def _parse_start(value: str | None) -> datetime:
    """Parse the slot start time the form sends (UTC ISO string)."""
    try:
        # A '+' in a query string decodes to a space; undo that so
        # '2026-06-12T22:00:00 00:00' parses as the UTC offset it really is.
        parsed = datetime.fromisoformat(value.strip().replace(" 00:00", "+00:00"))
    except (TypeError, ValueError):
        abort(400, "Invalid slot time.")
    return tzu.as_utc(parsed)


@bookings_bp.route("/")
def calendar():
    """The public booking calendar: pick a date, see courts × time slots."""
    selected = _parse_date(request.args.get("date"))
    today = tzu.to_facility(tzu.utc_now()).date()

    # Don't let the date picker wander outside the bookable window.
    window = services.booking_window_days(current_user)
    if selected < today:
        selected = today
    if (selected - today).days > window:
        selected = today + timedelta(days=window)

    courts = Court.query.filter_by(is_active=True).order_by(Court.name).all()
    grid = [(court, services.slots_for_court_on_date(court, selected)) for court in courts]

    day_options = [today + timedelta(days=i) for i in range(window + 1)]
    return render_template(
        "bookings/calendar.html",
        grid=grid,
        selected=selected,
        today=today,
        day_options=day_options,
        window=window,
    )


@bookings_bp.route("/book/confirm")
@login_required
def confirm():
    """Show price + cancellation policy BEFORE the booking is created."""
    court = db.session.get(Court, request.args.get("court_id", type=int)) or abort(404)
    start_utc = _parse_start(request.args.get("start"))

    try:
        services._validate_slot(current_user, court, start_utc)
    except services.BookingError as err:
        flash(str(err), "warning")
        return redirect(url_for("bookings.calendar"))

    quote = services.quote_booking(current_user, court, start_utc)
    return render_template(
        "bookings/confirm.html",
        court=court,
        start_utc=start_utc,
        end_utc=start_utc + timedelta(minutes=court.slot_minutes),
        quote=quote,
    )


@bookings_bp.route("/book", methods=["POST"])
@login_required
def book():
    """Create the booking; send to Stripe Checkout if payment is needed."""
    court = db.session.get(Court, request.form.get("court_id", type=int)) or abort(404)
    start_utc = _parse_start(request.form.get("start"))

    try:
        booking = services.create_booking(current_user, court, start_utc)
    except services.BookingError as err:
        flash(str(err), "warning")
        return redirect(url_for("bookings.calendar"))

    if booking.status == "confirmed":
        flash("Your court is booked! See you on the court.", "success")
        return redirect(url_for("bookings.my_bookings"))

    # Needs payment: hand off to Stripe Checkout. The webhook (not the
    # redirect back) is what will confirm the booking.
    from app.payments.services import create_booking_checkout_session

    try:
        checkout_url = create_booking_checkout_session(booking)
    except Exception:
        # If Stripe is unreachable, don't strand a pending booking.
        booking.status = "canceled"
        booking.canceled_at = tzu.utc_now().replace(tzinfo=None)
        db.session.commit()
        flash("We couldn't start the payment process. Please try again.", "danger")
        return redirect(url_for("bookings.calendar"))

    return redirect(checkout_url)


@bookings_bp.route("/bookings/<int:booking_id>/success")
@login_required
def success(booking_id):
    """Landing page after Stripe Checkout. The page polls /status below and
    flips to 'confirmed' once the webhook has done its job."""
    booking = db.session.get(Booking, booking_id) or abort(404)
    if booking.user_id != current_user.id:
        abort(403)
    return render_template("bookings/success.html", booking=booking)


@bookings_bp.route("/bookings/<int:booking_id>/status")
@login_required
def status(booking_id):
    """Tiny JSON endpoint the success page polls while waiting for the webhook."""
    booking = db.session.get(Booking, booking_id) or abort(404)
    if booking.user_id != current_user.id:
        abort(403)
    return jsonify({"status": booking.status})


@bookings_bp.route("/my-bookings")
@login_required
def my_bookings():
    now_naive = tzu.utc_now().replace(tzinfo=None)
    upcoming = (
        current_user.bookings.filter(
            Booking.status.in_(["pending_payment", "confirmed"]),
            Booking.start_time >= now_naive,
        )
        .order_by(Booking.start_time)
        .all()
    )
    past = (
        current_user.bookings.filter(
            (Booking.start_time < now_naive) | (Booking.status.in_(["canceled", "completed"]))
        )
        .order_by(Booking.start_time.desc())
        .limit(50)
        .all()
    )
    # Pre-compute which bookings still qualify for a free cancel, so the
    # template can show the right button/warning.
    free_cancel_ids = {b.id for b in upcoming if services.can_cancel_free(b)}
    return render_template(
        "bookings/my_bookings.html",
        upcoming=upcoming,
        past=past,
        free_cancel_ids=free_cancel_ids,
    )


@bookings_bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@login_required
def cancel(booking_id):
    booking = db.session.get(Booking, booking_id) or abort(404)
    if booking.user_id != current_user.id and not current_user.is_admin:
        abort(403)

    try:
        result = services.cancel_booking(booking, by_admin=current_user.is_admin)
    except services.BookingError as err:
        flash(str(err), "warning")
        return redirect(url_for("bookings.my_bookings"))

    if result["refunded"]:
        flash("Booking canceled — your refund is on its way (3–5 business days).", "success")
    elif result["hours_returned"]:
        flash("Booking canceled — your included hours have been returned.", "success")
    else:
        flash("Booking canceled. (No refund — within 24 hours of start time.)", "info")
    return redirect(url_for("bookings.my_bookings"))
