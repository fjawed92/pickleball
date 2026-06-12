"""User accounts — both regular members and the facility admin."""
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    # Emails are always stored lowercase so "Bob@x.com" and "bob@x.com"
    # can't become two different accounts.
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    first_name = db.Column(db.String(80), nullable=False)
    last_name = db.Column(db.String(80), nullable=False)
    phone = db.Column(db.String(40), default="")

    role = db.Column(db.String(20), nullable=False, default="member")  # member | admin

    # Set the first time this user pays for anything through Stripe.
    stripe_customer_id = db.Column(db.String(255), nullable=True)

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    # Field exists now; the actual verification email flow is Phase 2.
    email_verified = db.Column(db.Boolean, default=False, nullable=False)

    bookings = db.relationship("Booking", back_populates="user", lazy="dynamic")
    subscriptions = db.relationship("Subscription", back_populates="user", lazy="dynamic")

    # --- passwords -------------------------------------------------------
    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    # --- membership helpers ----------------------------------------------
    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def active_subscription(self):
        """The user's current active subscription, or None.

        'past_due' still counts as having a plan (Stripe is retrying their
        card) but we do NOT grant included hours while past due — see
        bookings/services.py.
        """
        from app.models.membership import Subscription

        return (
            self.subscriptions.filter(Subscription.status.in_(["active", "past_due"]))
            .order_by(Subscription.id.desc())
            .first()
        )

    def __repr__(self):
        return f"<User {self.email}>"
