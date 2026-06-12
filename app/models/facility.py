"""
Facility settings — there is exactly ONE row in this table.

It holds the business details that show up on confirmations and receipts,
plus the facility timezone. All times in the database are stored in UTC;
this timezone controls how they are DISPLAYED everywhere in the app.
"""
from app.extensions import db


class Facility(db.Model):
    __tablename__ = "facility"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, default="CourtTime")
    address = db.Column(db.String(255), default="")
    city = db.Column(db.String(120), default="")
    state = db.Column(db.String(50), default="")
    zip = db.Column(db.String(20), default="")
    phone = db.Column(db.String(40), default="")
    email = db.Column(db.String(255), default="")

    # IANA timezone name. The court is a physical place, so everyone sees
    # times in THIS zone — never the viewer's device timezone.
    timezone = db.Column(db.String(64), nullable=False, default="America/Chicago")

    @classmethod
    def get(cls) -> "Facility":
        """Return the single facility row (the seed script creates it)."""
        return cls.query.first()

    def __repr__(self):
        return f"<Facility {self.name}>"
