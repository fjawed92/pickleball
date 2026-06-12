"""Membership plans (what we sell) and subscriptions (who bought what)."""
from app.extensions import db


class MembershipPlan(db.Model):
    __tablename__ = "membership_plans"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.Text, default="")

    price_cents = db.Column(db.Integer, nullable=False)
    billing_interval = db.Column(db.String(20), nullable=False, default="month")

    # Created in the Stripe dashboard, then pasted into the admin panel.
    # Subscriptions can't be sold until this is filled in.
    stripe_price_id = db.Column(db.String(255), nullable=True)

    # Plan perks, stored as plain columns so the admin can edit them:
    included_hours_per_month = db.Column(db.Integer, nullable=False, default=0)
    booking_discount_percent = db.Column(db.Integer, nullable=False, default=0)
    advance_booking_days = db.Column(db.Integer, nullable=False, default=7)

    is_active = db.Column(db.Boolean, default=True, nullable=False)

    subscriptions = db.relationship("Subscription", back_populates="plan", lazy="dynamic")

    @property
    def price_display(self) -> str:
        return f"${self.price_cents / 100:.0f}/{self.billing_interval}"

    def __repr__(self):
        return f"<MembershipPlan {self.name}>"


class Subscription(db.Model):
    __tablename__ = "subscriptions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    plan_id = db.Column(db.Integer, db.ForeignKey("membership_plans.id"), nullable=False)

    stripe_subscription_id = db.Column(db.String(255), unique=True, nullable=True)

    # active | past_due | canceled | incomplete
    # ("incomplete" = checkout started but first payment not confirmed yet)
    status = db.Column(db.String(20), nullable=False, default="incomplete")

    current_period_start = db.Column(db.DateTime, nullable=True)  # UTC
    current_period_end = db.Column(db.DateTime, nullable=True)  # UTC

    # How many of the plan's included hours the member has burned this
    # billing period. Reset to 0 when Stripe reports a new period paid.
    hours_used_this_period = db.Column(db.Numeric(6, 2), nullable=False, default=0)

    user = db.relationship("User", back_populates="subscriptions")
    plan = db.relationship("MembershipPlan", back_populates="subscriptions")

    @property
    def hours_remaining(self) -> float:
        """Included hours the member can still use this billing period."""
        if self.status != "active":
            return 0.0
        remaining = self.plan.included_hours_per_month - float(self.hours_used_this_period)
        return max(remaining, 0.0)

    def __repr__(self):
        return f"<Subscription user={self.user_id} plan={self.plan_id} {self.status}>"
