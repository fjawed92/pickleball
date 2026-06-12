"""Admin forms: facility settings, courts, plans, manual bookings."""
from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    DecimalField,
    IntegerField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
    TimeField,
)
from wtforms.validators import DataRequired, Email, Length, NumberRange, Optional

# Common US timezones for the facility settings dropdown.
TIMEZONE_CHOICES = [
    ("America/Chicago", "Central (America/Chicago)"),
    ("America/New_York", "Eastern (America/New_York)"),
    ("America/Denver", "Mountain (America/Denver)"),
    ("America/Phoenix", "Arizona (America/Phoenix)"),
    ("America/Los_Angeles", "Pacific (America/Los_Angeles)"),
]


class FacilityForm(FlaskForm):
    name = StringField("Facility name", validators=[DataRequired(), Length(max=120)])
    address = StringField("Street address", validators=[Length(max=255)])
    city = StringField("City", validators=[Length(max=120)])
    state = StringField("State", validators=[Length(max=50)])
    zip = StringField("ZIP", validators=[Length(max=20)])
    phone = StringField("Phone", validators=[Length(max=40)])
    email = StringField("Email", validators=[Optional(), Email()])
    timezone = SelectField("Timezone", choices=TIMEZONE_CHOICES)
    submit = SubmitField("Save settings")


class CourtForm(FlaskForm):
    name = StringField("Court name", validators=[DataRequired(), Length(max=80)])
    open_time = TimeField("Opens at", validators=[DataRequired()])
    close_time = TimeField("Closes at", validators=[DataRequired()])
    slot_minutes = IntegerField(
        "Slot length (minutes)", validators=[DataRequired(), NumberRange(min=15, max=240)]
    )
    price_dollars = DecimalField(
        "Price per slot ($)", places=2, validators=[DataRequired(), NumberRange(min=0)]
    )
    is_active = BooleanField("Active (bookable)")
    submit = SubmitField("Save court")


class PlanForm(FlaskForm):
    name = StringField("Plan name", validators=[DataRequired(), Length(max=80)])
    description = TextAreaField("Description")
    price_dollars = DecimalField(
        "Monthly price ($)", places=2, validators=[DataRequired(), NumberRange(min=0)]
    )
    included_hours_per_month = IntegerField(
        "Included hours / month", validators=[NumberRange(min=0)], default=0
    )
    booking_discount_percent = IntegerField(
        "Booking discount %", validators=[NumberRange(min=0, max=100)], default=0
    )
    advance_booking_days = IntegerField(
        "Advance booking days", validators=[DataRequired(), NumberRange(min=1, max=365)]
    )
    stripe_price_id = StringField("Stripe price ID (price_...)", validators=[Length(max=255)])
    is_active = BooleanField("Active (shown on plans page)")
    submit = SubmitField("Save plan")


class ManualBookingForm(FlaskForm):
    """For walk-ins and phone bookings taken by the owner."""
    user_email = StringField("Member email", validators=[DataRequired(), Email()])
    court_id = SelectField("Court", coerce=int)
    date = DateField("Date", validators=[DataRequired()])
    time_slot = SelectField("Time slot")  # choices filled in by the route
    paid_in_person = BooleanField("Paid in person", default=True)
    submit = SubmitField("Create booking")
