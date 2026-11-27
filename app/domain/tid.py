"""Tidsstempler i det format, IN-BASE gemmer (ISO 8601, sekunder)."""
from datetime import datetime


def nu() -> str:
    return datetime.now().isoformat(timespec="seconds")
