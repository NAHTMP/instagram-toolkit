"""Build only the relationships observed around one account."""

from dataclasses import dataclass
from itertools import chain

from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.graph import DirectedGraph
from instagram_toolkit.core.models import Export, Snapshot
from instagram_toolkit.core.normalization import username_key
from instagram_toolkit.core.validation import require_usable

EGO = "@ego"  # Cannot collide with a normalized Instagram username.
COVERAGE = (
    "Coverage is unknown. Metrics describe observed edges only. "
    "Missing edges, including all third-party connections, are unknown."
)


@dataclass(frozen=True)
class Result:
    graph: DirectedGraph
    source_type: str
    duplicate_count: int
    provisional: bool = True

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if (type(self.graph) is not DirectedGraph or EGO not in self.graph.outgoing
                or self.source_type not in ("snapshot", "memory", "directory", "zip")
                or type(self.duplicate_count) is not int or self.duplicate_count < 0
                or self.provisional is not True):
            raise ValidationError("invalid observed graph")
        for v, targets in self.graph.outgoing.items():
            if v == EGO:
                continue
            sources = self.graph.incoming[v]
            if (username_key(v) != v or not (targets or sources)
                    or not targets <= {EGO} or not sources <= {EGO}):
                raise ValidationError("unsupported third-party evidence")

    @property
    def warnings(self) -> tuple[str, ...]:
        if self.duplicate_count:
            return COVERAGE, f"Duplicate rows excluded: {self.duplicate_count}"
        return (COVERAGE,)


def analyze(data: Export | Snapshot) -> Result:
    if type(data) is Snapshot:
        data.validate()
        export = data.export
        source = "snapshot"
    elif type(data) is Export:
        data.validate()
        export = data
        source = data.source_type
    else:
        raise ValidationError("expected export or snapshot")
    followers = require_usable(export.followers)
    following = require_usable(export.following)
    edges = chain(((row.account.username, EGO) for row in followers),
                  ((EGO, row.account.username) for row in following))
    duplicates = len(export.followers.warnings) + len(export.following.warnings)
    return Result(DirectedGraph(edges, vertices=(EGO,)), source, duplicates)
