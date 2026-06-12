"""Membership routes: compare plans, subscribe, manage billing."""
from flask import abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.memberships import memberships_bp
from app.models import MembershipPlan


@memberships_bp.route("/")
def plans():
    """Public plan comparison page."""
    active_plans = (
        MembershipPlan.query.filter_by(is_active=True)
        .order_by(MembershipPlan.price_cents)
        .all()
    )
    current_sub = current_user.active_subscription if current_user.is_authenticated else None
    return render_template("memberships/plans.html", plans=active_plans, current_sub=current_sub)


@memberships_bp.route("/subscribe/<int:plan_id>", methods=["POST"])
@login_required
def subscribe(plan_id):
    plan = db.session.get(MembershipPlan, plan_id)
    if plan is None or not plan.is_active:
        abort(404)

    # One membership at a time — plan changes go through the billing portal.
    if current_user.active_subscription:
        flash("You already have a membership. Use 'Manage billing' to change plans.", "warning")
        return redirect(url_for("memberships.manage"))

    if not plan.stripe_price_id:
        flash("This plan isn't available for online signup yet. Please contact us.", "warning")
        return redirect(url_for("memberships.plans"))

    from app.payments.services import create_subscription_checkout_session

    try:
        checkout_url = create_subscription_checkout_session(current_user, plan)
    except Exception:
        flash("We couldn't start the checkout process. Please try again.", "danger")
        return redirect(url_for("memberships.plans"))
    return redirect(checkout_url)


@memberships_bp.route("/manage")
@login_required
def manage():
    """Current plan, hours used/remaining, renewal date, billing portal link."""
    sub = current_user.active_subscription
    return render_template("memberships/manage.html", sub=sub)


@memberships_bp.route("/billing-portal", methods=["POST"])
@login_required
def billing_portal():
    """Send the member to Stripe's hosted portal for card updates and
    cancellation — Stripe handles all of that for us."""
    from app.payments.services import create_billing_portal_session

    try:
        portal_url = create_billing_portal_session(current_user)
    except Exception:
        flash("We couldn't open the billing portal. Please try again.", "danger")
        return redirect(url_for("memberships.manage"))
    return redirect(portal_url)
