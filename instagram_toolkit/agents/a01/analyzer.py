"""Unfollower Tracker for ordered snapshots."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.models import Relationship, Snapshot
from instagram_toolkit.core.temporal import (
    FollowerComparison, ordered_followers, validate_changes,
)

UNCERTAINTY = (
    "Coverage is unknown. A missing username may reflect an incomplete "
    "export or a username change. It does not confirm an unfollow. "
    "Acquisition times are independent of export generation times."
)


@dataclass(frozen=True)
class Result(FollowerComparison):
    observed_unfollowers: tuple[Relationship, ...]
    observed_unfollower_count: int = field(init=False)
    agent: str = field(default="A01", init=False)
    schema_version: int = field(default=1, init=False)
    provisional: bool = field(default=True, init=False)
    uncertainty: str = field(default=UNCERTAINTY, init=False)

    def __post_init__(self) -> None:
        if type(self.observed_unfollowers) is not tuple:
            raise ValidationError("expected immutable relationships")
        object.__setattr__(self, "observed_unfollower_count",
                           len(self.observed_unfollowers))
        self.validate()

    def validate(self) -> None:
        super().validate()
        if (self.agent != "A01" or type(self.schema_version) is not int
                or self.schema_version != 1 or self.provisional is not True
                or self.uncertainty != UNCERTAINTY):
            raise ValidationError("inconsistent A01 metadata")
        validate_changes(
            self.observed_unfollowers, self.observed_unfollower_count,
            self.previous_follower_count, self.current_follower_count,
        )


def analyze(previous: Snapshot, current: Snapshot) -> Result:
    """Return earlier follower rows absent from the current snapshot."""
    earlier, later = ordered_followers(previous, current)
    names = {row.account.username for row in later}
    changes = tuple(row for row in earlier if row.account.username not in names)
    return Result(
        account_label=previous.account_label,
        previous_snapshot_id=previous.snapshot_id,
        current_snapshot_id=current.snapshot_id,
        previous_acquired_at=previous.acquired_at.astimezone(UTC),
        current_acquired_at=current.acquired_at.astimezone(UTC),
        analyzed_at=datetime.now(UTC),
        previous_follower_count=len(earlier), current_follower_count=len(later),
        previous_completeness=previous.export.followers.completeness,
        current_completeness=current.export.followers.completeness,
        observed_unfollowers=changes,
    )
