"""Admin dashboard routes (role = admin only)."""
from datetime import datetime, time as dtime, timedelta
from functools import wraps

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from app.admin import admin_bp
from app.admin.forms import CourtForm, FacilityForm, ManualBookingForm, PlanForm
from app.bookings import services as booking_services
from app.extensions import db
from app.models import Booking, Court, Facility, MembershipPlan, Payment, Subscription, User
from app.utils import timezones as tzu


def admin_required(view):
    """Allow only logged-in admins through."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


# --------------------------------------------------------------------------
# Dashboard: today's bookings + this month's revenue
# --------------------------------------------------------------------------

@admin_bp.route("/")
@admin_required
def dashboard():
    # "Today" means today at the facility, not UTC.
    local_today = tzu.to_facility(tzu.utc_now()).date()
    day_start = tzu.facility_to_utc(datetime.combine(local_today, dtime.min)).replace(tzinfo=None)
    day_end = day_start + timedelta(days=1)

    todays_bookings = (
        Booking.query.filter(
            Booking.start_time >= day_start,
            Booking.start_time < day_end,
            Booking.status.in_(["pending_payment", "confirmed", "completed"]),
        )
        .order_by(Booking.start_time, Booking.court_id)
        .all()
    )

    # Revenue this calendar month (facility time), straight from the
    # payments table. Refunds are stored as negative amounts, so this sum
    # is net revenue.
    month_start_local = local_today.replace(day=1)
    month_start = tzu.facility_to_utc(datetime.combine(month_start_local, dtime.min)).replace(tzinfo=None)

    def _revenue(payment_type):
        total = (
            db.session.query(func.coalesce(func.sum(Payment.amount_cents), 0))
            .filter(Payment.type == payment_type, Payment.created_at >= month_start)
            .scalar()
        )
        return total or 0

    booking_revenue_cents = _revenue("booking")
    subscription_revenue_cents = _revenue("subscription")

    active_members = Subscription.query.filter_by(status="active").count()

    return render_template(
        "admin/dashboard.html",
        todays_bookings=todays_bookings,
        booking_revenue_cents=booking_revenue_cents,
        subscription_revenue_cents=subscription_revenue_cents,
        active_members=active_members,
        local_today=local_today,
    )


# --------------------------------------------------------------------------
# Facility settings
# --------------------------------------------------------------------------

@admin_bp.route("/facility", methods=["GET", "POST"])
@admin_required
def facility_settings():
    facility = Facility.get()
    form = FacilityForm(obj=facility)
    if form.validate_on_submit():
        form.populate_obj(facility)
        db.session.commit()
        flash("Facility settings saved.", "success")
        return redirect(url_for("admin.facility_settings"))
    return render_template("admin/facility.html", form=form)


# --------------------------------------------------------------------------
# Courts
# --------------------------------------------------------------------------

@admin_bp.route("/courts")
@admin_required
def courts():
    all_courts = Court.query.order_by(Court.name).all()
    return render_template("admin/courts.html", courts=all_courts)


@admin_bp.route("/courts/new", methods=["GET", "POST"])
@admin_bp.route("/courts/<int:court_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_court(court_id=None):
    court = db.session.get(Court, court_id) if court_id else None
    if court_id and court is None:
        abort(404)

    form = CourtForm(obj=court)
    if request.method == "GET" and court:
        form.price_dollars.data = court.price_cents_per_slot / 100
    if request.method == "GET" and court is None:
        form.is_active.data = True

    if form.validate_on_submit():
        if court is None:
            court = Court()
            db.session.add(court)
        court.name = form.name.data
        court.open_time = form.open_time.data
        court.close_time = form.close_time.data
        court.slot_minutes = form.slot_minutes.data
        court.price_cents_per_slot = int(form.price_dollars.data * 100)
        court.is_active = form.is_active.data
        db.session.commit()
        flash(f"Court '{court.name}' saved.", "success")
        return redirect(url_for("admin.courts"))
    return render_template("admin/court_form.html", form=form, court=court)


# --------------------------------------------------------------------------
# Membership plans
# --------------------------------------------------------------------------

@admin_bp.route("/plans")
@admin_required
def plans():
    all_plans = MembershipPlan.query.order_by(MembershipPlan.price_cents).all()
    return render_template("admin/plans.html", plans=all_plans)


@admin_bp.route("/plans/new", methods=["GET", "POST"])
@admin_bp.route("/plans/<int:plan_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_plan(plan_id=None):
    plan = db.session.get(MembershipPlan, plan_id) if plan_id else None
    if plan_id and plan is None:
        abort(404)

    form = PlanForm(obj=plan)
    if request.method == "GET" and plan:
        form.price_dollars.data = plan.price_cents / 100
    if request.method == "GET" and plan is None:
        form.is_active.data = True

    if form.validate_on_submit():
        if plan is None:
            plan = MembershipPlan()
            db.session.add(plan)
        plan.name = form.name.data
        plan.description = form.description.data or ""
        plan.price_cents = int(form.price_dollars.data * 100)
        plan.included_hours_per_month = form.included_hours_per_month.data or 0
        plan.booking_discount_percent = form.booking_discount_percent.data or 0
        plan.advance_booking_days = form.advance_booking_days.data
        plan.stripe_price_id = (form.stripe_price_id.data or "").strip() or None
        plan.is_active = form.is_active.data
        db.session.commit()
        flash(f"Plan '{plan.name}' saved.", "success")
        return redirect(url_for("admin.plans"))
    return render_template("admin/plan_form.html", form=form, plan=plan)


# --------------------------------------------------------------------------
# Members
# --------------------------------------------------------------------------

@admin_bp.route("/members")
@admin_required
def members():
    query = User.query.order_by(User.created_at.desc())
    search = request.args.get("q", "").strip()
    if search:
        like = f"%{search.lower()}%"
        query = query.filter(
            or_(
                func.lower(User.email).like(like),
                func.lower(User.first_name).like(like),
                func.lower(User.last_name).like(like),
            )
        )
    users = query.limit(200).all()
    return render_template("admin/members.html", users=users, search=search)


@admin_bp.route("/members/<int:user_id>")
@admin_required
def member_detail(user_id):
    user = db.session.get(User, user_id) or abort(404)
    bookings = user.bookings.order_by(Booking.start_time.desc()).limit(50).all()
    return render_template("admin/member_detail.html", user=user, bookings=bookings)


# --------------------------------------------------------------------------
# Manual bookings (walk-ins / phone)
# --------------------------------------------------------------------------

@admin_bp.route("/bookings/new", methods=["GET", "POST"])
@admin_required
def manual_booking():
    form = ManualBookingForm()
    active_courts = Court.query.filter_by(is_active=True).order_by(Court.name).all()
    form.court_id.choices = [(c.id, c.name) for c in active_courts]

    # Time-slot choices depend on the chosen court/date; for simplicity we
    # offer every half-hour-style start the selected court supports today
    # and validate properly in the service.
    selected_court = (
        db.session.get(Court, form.court_id.data) if form.court_id.data else
        (active_courts[0] if active_courts else None)
    )
    selected_date = form.date.data or tzu.to_facility(tzu.utc_now()).date()
    if selected_court:
        slots = booking_services.slots_for_court_on_date(selected_court, selected_date)
        form.time_slot.choices = [
            (s["start_utc"].isoformat(), s["label"]) for s in slots if s["status"] == "available"
        ]
    else:
        form.time_slot.choices = []

    # The template's court/date pickers re-submit the form with
    # action=refresh just to reload the slot list — don't create anything.
    if request.method == "POST" and request.form.get("action") == "refresh":
        return render_template("admin/manual_booking.html", form=form)

    if form.validate_on_submit():
        user = User.query.filter_by(email=form.user_email.data.strip().lower()).first()
        if user is None:
            flash("No account with that email. Ask them to register first.", "warning")
            return render_template("admin/manual_booking.html", form=form)

        court = db.session.get(Court, form.court_id.data)
        start_utc = datetime.fromisoformat(form.time_slot.data)
        try:
            booking_services.create_booking(
                user, court, start_utc, paid_in_person=form.paid_in_person.data
            )
        except booking_services.BookingError as err:
            flash(str(err), "warning")
            return render_template("admin/manual_booking.html", form=form)

        flash(f"Booking created for {user.email}.", "success")
        return redirect(url_for("admin.dashboard"))

    return render_template("admin/manual_booking.html", form=form)


@admin_bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@admin_required
def cancel_booking(booking_id):
    booking = db.session.get(Booking, booking_id) or abort(404)
    try:
        booking_services.cancel_booking(booking, by_admin=True)
    except booking_services.BookingError as err:
        flash(str(err), "warning")
        return redirect(url_for("admin.dashboard"))
    flash("Booking canceled.", "success")
    return redirect(request.referrer or url_for("admin.dashboard"))
