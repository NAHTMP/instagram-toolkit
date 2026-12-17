"""Shared evidence and validation for ordered follower comparisons."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from .exceptions import ValidationError
from .models import Completeness, Kind, Relationship, Snapshot
from .validation import require_usable, source_kind


def ordered_followers(
    previous: Snapshot, current: Snapshot,
) -> tuple[tuple[Relationship, ...], tuple[Relationship, ...]]:
    """Check account scope and acquisition order before using either list."""
    previous.validate()
    current.validate()
    before = previous.acquired_at.astimezone(UTC)
    after = current.acquired_at.astimezone(UTC)
    if (previous.account_label != current.account_label
            or previous.snapshot_id == current.snapshot_id or before >= after):
        raise ValidationError("expected distinct ordered snapshots for one account")

    return (require_usable(previous.export.followers),
            require_usable(current.export.followers))


@dataclass(frozen=True)
class FollowerComparison:
    """Fields shared by the two directions of a follower comparison."""

    account_label: str
    previous_snapshot_id: str
    current_snapshot_id: str
    previous_acquired_at: datetime
    current_acquired_at: datetime
    analyzed_at: datetime
    previous_follower_count: int
    current_follower_count: int
    previous_completeness: Completeness
    current_completeness: Completeness

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if (self.previous_completeness is not Completeness.UNKNOWN
                or self.current_completeness is not Completeness.UNKNOWN):
            raise ValidationError("inconsistent coverage")
        if (type(self.account_label) is not str or not self.account_label.strip()
                or len(self.account_label) > 256):
            raise ValidationError("invalid account label")
        try:
            self.account_label.encode()
            for value in (self.previous_snapshot_id, self.current_snapshot_id):
                uid = UUID(value)
                if uid.version != 4 or uid.hex != value:
                    raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise ValidationError("invalid snapshot identity") from None
        times = (self.previous_acquired_at, self.current_acquired_at,
                 self.analyzed_at)
        if (any(type(t) is not datetime or t.tzinfo is not UTC for t in times)
                or self.previous_snapshot_id == self.current_snapshot_id
                or self.previous_acquired_at >= self.current_acquired_at):
            raise ValidationError("invalid acquisition order")
        counts = (self.previous_follower_count, self.current_follower_count)
        if any(type(n) is not int or n < 0 for n in counts):
            raise ValidationError("invalid follower counts")


def validate_changes(rows: tuple[Relationship, ...], count: int,
                     source_count: int, other_count: int) -> None:
    """Removing the difference from its source leaves the intersection."""
    if (type(rows) is not tuple or type(count) is not int
            or count != len(rows) or not 0 <= source_count - count <= other_count):
        raise ValidationError("inconsistent follower counts")
    previous = ""
    positions = set()
    for row in rows:
        if type(row) is not Relationship:
            raise ValidationError("invalid relationship")
        row.validate()
        row.account.validate()
        key = row.account.username
        position = (row.source, row.index)
        if (source_kind(row.source) is not Kind.FOLLOWERS
                or key <= previous or position in positions):
            raise ValidationError("invalid follower order or source")
        positions.add(position)
        previous = key
