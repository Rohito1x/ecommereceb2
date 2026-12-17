from datetime import UTC, datetime


def utcnow() -> datetime:
    """All timestamps are stored UTC (timestamptz). Never use local time."""
    return datetime.now(UTC)
