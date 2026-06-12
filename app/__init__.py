"""
Application factory.

create_app() wires everything together: config, database, login system,
CSRF protection, the blueprints (auth, bookings, memberships, payments,
admin, api), template helpers, and the background job that expires unpaid
bookings.
"""
import os

from flask import Flask, redirect, url_for

from config import Config
from app.extensions import csrf, db, limiter, login_manager, migrate


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    # --- extensions -------------------------------------------------------
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to book a court."
    login_manager.login_message_category = "warning"

    from app.models import User

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # --- blueprints ---------------------------------------------------------
    from app.auth import auth_bp
    from app.bookings import bookings_bp
    from app.memberships import memberships_bp
    from app.payments import payments_bp
    from app.admin import admin_bp
    from app.api import api_bp

    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(bookings_bp)  # owns "/" (the booking calendar)
    app.register_blueprint(memberships_bp, url_prefix="/memberships")
    app.register_blueprint(payments_bp, url_prefix="/payments")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(api_bp, url_prefix="/api/v1")

    # Stripe calls our webhook from outside the browser, so it can't carry
    # a CSRF token — it's authenticated by Stripe's signature instead.
    from app.payments.routes import webhook

    csrf.exempt(webhook)

    # --- template helpers ---------------------------------------------------
    # Make facility info and time-formatting functions available in every
    # template, so times are always shown in facility time with the zone label.
    from app.models import Facility
    from app.utils import timezones as tzu

    @app.context_processor
    def inject_globals():
        return {
            "facility": Facility.get(),
            "fmt_dt": tzu.fmt_dt,
            "fmt_time_only": tzu.fmt_time_only,
            "fmt_date_only": tzu.fmt_date_only,
            "zone_label": tzu.zone_label,
        }

    # --- background job: expire unpaid bookings ------------------------------
    # Runs every 5 minutes and cancels pending_payment bookings older than 30
    # minutes so abandoned checkouts don't hold slots hostage.
    # (Skipped during tests and during `flask db ...` commands.)
    if not app.config.get("TESTING") and os.environ.get("RUN_SCHEDULER", "1") == "1":
        _start_scheduler(app)

    return app


def _start_scheduler(app: Flask) -> None:
    from apscheduler.schedulers.background import BackgroundScheduler

    from app.bookings.services import expire_stale_pending_bookings

    scheduler = BackgroundScheduler(daemon=True)

    def job():
        with app.app_context():
            expire_stale_pending_bookings()

    scheduler.add_job(job, "interval", minutes=5, id="expire_pending_bookings")
    scheduler.start()
