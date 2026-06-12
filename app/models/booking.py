"""
Court bookings.

Double-booking protection happens at TWO levels:
1. A unique partial index on (court_id, start_time) that ignores canceled
   bookings — the database itself refuses a second active booking for the
   same court and time, even if two requests arrive at the same instant.
2. An availability check inside the booking transaction (see
   bookings/services.py) for a friendly error before we ever hit the index.
"""
from datetime import datetime, timezone

from app.extensions import db

# Booking statuses:
#   pending_payment - created, waiting for Stripe Checkout to complete
#   confirmed       - paid (or covered by included hours / paid in person)
#   canceled        - canceled by user/admin, or expired unpaid
#   completed       - the time slot has passed (informational)
BOOKING_ACTIVE_STATUSES = ("pending_payment", "confirmed", "completed")


class Booking(db.Model):
    __tablename__ = "bookings"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    court_id = db.Column(db.Integer, db.ForeignKey("courts.id"), nullable=False, index=True)

    # Always stored in UTC; converted to facility time for display.
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)

    status = db.Column(db.String(20), nullable=False, default="pending_payment")

    price_cents_charged = db.Column(db.Integer, nullable=False, default=0)
    # True when the member's plan hours covered this booking (no charge).
    used_included_hours = db.Column(db.Boolean, default=False, nullable=False)
    # True when the admin recorded an in-person payment (walk-in / phone).
    paid_in_person = db.Column(db.Boolean, default=False, nullable=False)

    stripe_checkout_session_id = db.Column(db.String(255), nullable=True)
    stripe_payment_intent_id = db.Column(db.String(255), nullable=True)

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    canceled_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", back_populates="bookings")
    court = db.relationship("Court", back_populates="bookings")

    __table_args__ = (
        # The database-level guarantee against double booking: only one
        # non-canceled booking may exist per court per start time.
        db.Index(
            "uq_booking_court_start_active",
            "court_id",
            "start_time",
            unique=True,
            postgresql_where=db.text("status != 'canceled'"),
            sqlite_where=db.text("status != 'canceled'"),
        ),
    )

    @property
    def duration_hours(self) -> float:
        return (self.end_time - self.start_time).total_seconds() / 3600

    @property
    def is_upcoming(self) -> bool:
        return self.start_time.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc)

    def __repr__(self):
        return f"<Booking court={self.court_id} {self.start_time} {self.status}>"
