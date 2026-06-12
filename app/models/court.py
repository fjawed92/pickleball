"""Courts — each one has its own daily hours, slot length, and price."""
from datetime import time

from app.extensions import db


class Court(db.Model):
    __tablename__ = "courts"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    # Daily opening hours, in FACILITY local time (e.g. 7 AM – 10 PM Central).
    open_time = db.Column(db.Time, nullable=False, default=time(7, 0))
    close_time = db.Column(db.Time, nullable=False, default=time(22, 0))

    slot_minutes = db.Column(db.Integer, nullable=False, default=60)

    # Non-member price per slot; members may get a discount or use
    # included hours instead.
    price_cents_per_slot = db.Column(db.Integer, nullable=False, default=2000)

    bookings = db.relationship("Booking", back_populates="court", lazy="dynamic")

    @property
    def price_display(self) -> str:
        return f"${self.price_cents_per_slot / 100:.2f}"

    def __repr__(self):
        return f"<Court {self.name}>"
