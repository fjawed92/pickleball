"""
Timezone helpers — the single place where UTC <-> facility time happens.

Rules (do not break these):
  * The database stores every timestamp in UTC.
  * The UI displays every timestamp in the FACILITY's timezone (a setting
    on the Facility row, default America/Chicago) with the zone labeled,
    e.g. "6:00 PM CT". Never the viewer's device timezone — the court is
    a physical place.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.models.facility import Facility

# Friendly short labels for common US zones (zoneinfo gives "CDT"/"CST"
# depending on the date; we use a stable label like "CT" so users aren't
# confused when daylight saving flips the abbreviation).
_ZONE_LABELS = {
    "America/Chicago": "CT",
    "America/New_York": "ET",
    "America/Denver": "MT",
    "America/Phoenix": "MST",
    "America/Los_Angeles": "PT",
}


def facility_tz() -> ZoneInfo:
    facility = Facility.get()
    name = facility.timezone if facility else "America/Chicago"
    try:
        return ZoneInfo(name)
    except Exception:
        # A typo in the admin settings shouldn't take the whole site down.
        return ZoneInfo("America/Chicago")


def zone_label() -> str:
    facility = Facility.get()
    name = facility.timezone if facility else "America/Chicago"
    return _ZONE_LABELS.get(name, ZoneInfo(name).tzname(datetime.now()) or name)


def utc_now() -> datetime:
    """Current time as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def as_utc(dt: datetime) -> datetime:
    """Treat a naive datetime (as stored in the DB) as UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_facility(dt: datetime) -> datetime:
    """Convert a stored (UTC) datetime to facility local time."""
    return as_utc(dt).astimezone(facility_tz())


def facility_to_utc(dt: datetime) -> datetime:
    """Interpret a naive datetime as facility local time; return UTC."""
    return dt.replace(tzinfo=facility_tz()).astimezone(timezone.utc)


def fmt_dt(dt: datetime) -> str:
    """Full date+time for confirmations, e.g. 'Sat, Jun 14 · 6:00 PM CT'."""
    local = to_facility(dt)
    return f"{local.strftime('%a, %b %-d')} · {fmt_time_only(dt)}"


def fmt_time_only(dt: datetime) -> str:
    """Just the time with zone label, e.g. '6:00 PM CT'."""
    local = to_facility(dt)
    return f"{local.strftime('%-I:%M %p')} {zone_label()}"


def fmt_date_only(dt: datetime) -> str:
    return to_facility(dt).strftime("%A, %B %-d, %Y")
