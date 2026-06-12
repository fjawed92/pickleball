"""
Payment records — one row per processed Stripe webhook event.

The unique stripe_event_id column is our idempotency guard: Stripe can
deliver the same webhook twice, and this table lets us notice and skip
the duplicate instead of (for example) refunding someone twice.
"""
from datetime import datetime, timezone

from app.extensions import db


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=True)
    subscription_id = db.Column(db.Integer, db.ForeignKey("subscriptions.id"), nullable=True)

    amount_cents = db.Column(db.Integer, nullable=False, default=0)
    currency = db.Column(db.String(10), nullable=False, default="usd")
    type = db.Column(db.String(20), nullable=False)  # booking | subscription

    # Unique: processing the same Stripe event twice raises an integrity
    # error, which the webhook handler treats as "already done, skip".
    stripe_event_id = db.Column(db.String(255), unique=True, nullable=False)

    status = db.Column(db.String(30), nullable=False, default="succeeded")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f"<Payment {self.type} {self.amount_cents}c {self.status}>"
