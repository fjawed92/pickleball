"""
Application configuration.

Everything sensitive (database URL, secret key, Stripe keys) is read from
environment variables so no secrets ever live in the code. See .env.example
for the full list of variables you need to set.
"""
import os

from dotenv import load_dotenv

# Load a local .env file if one exists (handy for development; Render sets
# real environment variables so this is a no-op in production).
load_dotenv()


def _database_url() -> str:
    """Return the database URL, fixed up for SQLAlchemy if needed.

    Render (and Heroku) hand out URLs starting with "postgres://", but
    SQLAlchemy requires "postgresql://". If no DATABASE_URL is set we fall
    back to a local SQLite file — fine for development only.
    """
    url = os.environ.get("DATABASE_URL", "sqlite:///courttime_dev.db")
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")

    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Stripe keys — test mode keys during development. Never hardcoded.
    STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
    STRIPE_PUBLISHABLE_KEY = os.environ.get("STRIPE_PUBLISHABLE_KEY", "")
    STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")

    # "Remember me" cookies last 30 days.
    REMEMBER_COOKIE_DURATION = 60 * 60 * 24 * 30

    # Non-members may book this many days ahead. Members get their plan's
    # advance_booking_days instead (e.g. 14 or 21).
    NON_MEMBER_ADVANCE_BOOKING_DAYS = 7

    # Bookings that sit unpaid longer than this get auto-canceled so the
    # slot frees up for someone else.
    PENDING_BOOKING_EXPIRY_MINUTES = 30

    # Free cancellation cutoff: this many hours before the booking starts.
    FREE_CANCEL_HOURS = 24


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"  # in-memory database for tests
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
