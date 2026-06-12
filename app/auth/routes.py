"""Authentication routes: register, login, logout, password reset."""
from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.auth import auth_bp
from app.auth.forms import LoginForm, RegisterForm, RequestResetForm, ResetPasswordForm
from app.extensions import db, limiter
from app.models import User

RESET_TOKEN_MAX_AGE_SECONDS = 60 * 60  # reset links work for 1 hour


def _after_login_target(user: User) -> str:
    """Admins land on the dashboard; members land on the booking calendar."""
    if user.is_admin:
        return url_for("admin.dashboard")
    return url_for("bookings.calendar")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(_after_login_target(current_user))

    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if User.query.filter_by(email=email).first():
            flash("An account with that email already exists. Try logging in.", "warning")
            return redirect(url_for("auth.login"))

        user = User(
            email=email,
            first_name=form.first_name.data.strip(),
            last_name=form.last_name.data.strip(),
            phone=(form.phone.data or "").strip(),
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()

        login_user(user)
        flash("Welcome! Your account is ready — pick a court below.", "success")
        return redirect(url_for("bookings.calendar"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])  # slow down password guessing
def login():
    if current_user.is_authenticated:
        return redirect(_after_login_target(current_user))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(form.password.data):
            flash("Incorrect email or password.", "danger")
            return render_template("auth/login.html", form=form)
        if not user.is_active:
            flash("This account has been deactivated. Please contact the facility.", "danger")
            return render_template("auth/login.html", form=form)

        login_user(user, remember=form.remember_me.data)

        # Send them back where they were headed, if it's a safe local URL.
        next_page = request.args.get("next")
        if next_page and next_page.startswith("/"):
            return redirect(next_page)
        return redirect(_after_login_target(user))

    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You've been logged out.", "info")
    return redirect(url_for("bookings.calendar"))


# --- password reset ---------------------------------------------------------

def _reset_serializer() -> URLSafeTimedSerializer:
    # Tokens are signed with the app secret key, so they can't be forged.
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="password-reset")


@auth_bp.route("/reset", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def reset_request():
    form = RequestResetForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user:
            token = _reset_serializer().dumps(user.email)
            reset_url = url_for("auth.reset_password", token=token, _external=True)
            # TODO(Phase 2): send this link via a real email provider
            # (e.g. Postmark, SendGrid, or Amazon SES). For now we log it so
            # the owner can copy it from the server logs during testing.
            current_app.logger.info("Password reset link for %s: %s", user.email, reset_url)
        # Always show the same message whether or not the email exists, so
        # the form can't be used to discover which emails have accounts.
        flash("If that email has an account, a reset link has been sent. Check your email.", "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_request.html", form=form)


@auth_bp.route("/reset/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        email = _reset_serializer().loads(token, max_age=RESET_TOKEN_MAX_AGE_SECONDS)
    except SignatureExpired:
        flash("That reset link has expired. Please request a new one.", "warning")
        return redirect(url_for("auth.reset_request"))
    except BadSignature:
        flash("That reset link is invalid.", "danger")
        return redirect(url_for("auth.reset_request"))

    user = User.query.filter_by(email=email).first()
    if user is None:
        flash("That reset link is invalid.", "danger")
        return redirect(url_for("auth.reset_request"))

    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        flash("Your password has been reset — you can log in now.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html", form=form)
