from datetime import datetime, timezone


def utcnow() -> datetime:
    """Naive UTC timestamp. All datetimes are stored as UTC in the database."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt
