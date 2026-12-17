import datetime

SEVERITY_LEVELS = ['critical', 'high', 'medium', 'low', 'info']


class SlaDayMode:
    BUSINESS_DAYS = 'business_days'
    CALENDAR_DAYS = 'calendar_days'


def normalize_severity(level) -> str | None:
    """Normalize a SysReptor risk level ("critical", "High", "informational", ...) to one of SEVERITY_LEVELS."""
    if not level:
        return None
    level = str(level).strip().lower()
    if level in ['informational', 'none']:
        level = 'info'
    return level if level in SEVERITY_LEVELS else None


def add_sla_days(start: datetime.date, days: int, mode: str = SlaDayMode.BUSINESS_DAYS) -> datetime.date:
    """
    Calculate the due date for an SLA of `days` days starting at `start`.

    In business-day mode Saturdays and Sundays are not counted:
    the due date is the `days`-th working day after `start` and never falls on a weekend.
    """
    days = max(int(days), 0)
    if mode != SlaDayMode.BUSINESS_DAYS:
        return start + datetime.timedelta(days=days)

    current = start
    remaining = days
    while remaining > 0:
        current += datetime.timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    # SLA of 0 days started on a weekend: due on the next working day
    while current.weekday() >= 5:
        current += datetime.timedelta(days=1)
    return current


def get_sla_days(sla_config: dict | None, severity: str | None) -> int | None:
    if not sla_config or not severity:
        return None
    value = sla_config.get(severity)
    if value is None or value == '':
        return None
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None
