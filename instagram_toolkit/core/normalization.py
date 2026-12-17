"""Pure field conversions."""

import re
from datetime import UTC, datetime, timedelta

from .exceptions import ValidationError
from .models import Account


def username_key(value: object) -> str:
    if not isinstance(value, str):
        raise ValidationError("invalid_username")
    name = value.strip()
    if (not re.fullmatch(r"[a-zA-Z0-9_.]{1,30}", name)
            or name.startswith(".") or name.endswith(".") or ".." in name):
        raise ValidationError("invalid_username")
    return name.lower()


def normalize_username(value: object) -> Account:
    return Account(username_key(value), value)


def timestamp(value: object) -> datetime:
    if isinstance(value, str) and re.fullmatch("[0-9]{1,12}", value):
        value = int(value)
    if type(value) is not int or not 0 <= value <= 253402300799:
        raise ValidationError("invalid_timestamp")
    # Windows fromtimestamp cannot represent the full accepted UTC range.
    return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=value)
