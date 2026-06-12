"""
Seed the database with starter data. Run ONCE after migrations:

    flask db upgrade
    python seed.py

Creates: the facility settings row, 1 admin user (password printed below),
4 courts, and 2 membership plans. Safe to re-run — it skips anything that
already exists.
"""
import secrets

from app import create_app
from app.extensions import db
from app.models import Court, Facility, MembershipPlan, User


def seed():
    created = []

    # --- facility settings (exactly one row) -------------------------------
    if Facility.query.first() is None:
        db.session.add(
            Facility(
                name="CourtTime Pickleball",
                address="123 Pickleball Lane",
                city="Austin",
                state="TX",
                zip="78701",
                phone="(555) 555-0100",
                email="info@example.com",
                timezone="America/Chicago",
            )
        )
        created.append("facility settings")

    # --- admin user ---------------------------------------------------------
    admin_password = None
    if User.query.filter_by(email="admin@example.com").first() is None:
        admin_password = secrets.token_urlsafe(12)
        admin = User(
            email="admin@example.com",
            first_name="Facility",
            last_name="Owner",
            role="admin",
            email_verified=True,
        )
        admin.set_password(admin_password)
        db.session.add(admin)
        created.append("admin user")

    # --- courts -------------------------------------------------------------
    if Court.query.count() == 0:
        for i in range(1, 5):
            db.session.add(Court(name=f"Court {i}", price_cents_per_slot=2000))
        created.append("4 courts ($20/hour, 7 AM – 10 PM)")

    # --- membership plans -----------------------------------------------------
    if MembershipPlan.query.count() == 0:
        db.session.add(
            MembershipPlan(
                name="Basic",
                description="Great for casual players.",
                price_cents=4900,
                included_hours_per_month=4,
                booking_discount_percent=10,
                advance_booking_days=14,
            )
        )
        db.session.add(
            MembershipPlan(
                name="Premium",
                description="For players who live on the court.",
                price_cents=9900,
                included_hours_per_month=10,
                booking_discount_percent=20,
                advance_booking_days=21,
            )
        )
        created.append("2 membership plans (Basic $49, Premium $99)")

    db.session.commit()

    if created:
        print("Seeded:", ", ".join(created))
    else:
        print("Nothing to do — database already seeded.")
    if admin_password:
        print()
        print("=" * 60)
        print("  ADMIN LOGIN — write this down, it is only shown once:")
        print("  email:    admin@example.com")
        print(f"  password: {admin_password}")
        print("=" * 60)
        print()
        print("Reminder: paste your Stripe price IDs into Admin → Plans")
        print("before selling memberships (see STRIPE_SETUP.md).")


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        seed()
