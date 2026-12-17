"""New Follower Tracker for ordered snapshots."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.models import Relationship, Snapshot
from instagram_toolkit.core.temporal import (
    FollowerComparison, ordered_followers, validate_changes,
)

UNCERTAINTY = (
    "Coverage is unknown. A new appearance may reflect a username change "
    "or incomplete exports. It does not confirm a new follow action. "
    "Acquisition times are independent of export generation times."
)


@dataclass(frozen=True)
class Result(FollowerComparison):
    observed_new_followers: tuple[Relationship, ...]
    observed_new_follower_count: int = field(init=False)
    agent: str = field(default="A03", init=False)
    schema_version: int = field(default=1, init=False)
    provisional: bool = field(default=True, init=False)
    uncertainty: str = field(default=UNCERTAINTY, init=False)

    def __post_init__(self) -> None:
        if type(self.observed_new_followers) is not tuple:
            raise ValidationError("expected immutable relationships")
        object.__setattr__(self, "observed_new_follower_count",
                           len(self.observed_new_followers))
        self.validate()

    def validate(self) -> None:
        super().validate()
        if (self.agent != "A03" or type(self.schema_version) is not int
                or self.schema_version != 1 or self.provisional is not True
                or self.uncertainty != UNCERTAINTY):
            raise ValidationError("inconsistent A03 metadata")
        validate_changes(
            self.observed_new_followers, self.observed_new_follower_count,
            self.current_follower_count, self.previous_follower_count,
        )


def analyze(previous: Snapshot, current: Snapshot) -> Result:
    """Return current follower rows absent from the earlier snapshot."""
    earlier, later = ordered_followers(previous, current)
    names = {row.account.username for row in earlier}
    changes = tuple(row for row in later if row.account.username not in names)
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
        observed_new_followers=changes,
    )
