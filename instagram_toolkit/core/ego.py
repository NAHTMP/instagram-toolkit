"""Shared construction of observed ego networks."""

from itertools import chain

from .exceptions import ValidationError
from .graph import DirectedGraph
from .models import Export, Snapshot
from .validation import require_usable

EGO = "@ego"


def build_ego(data: Export | Snapshot) -> tuple[DirectedGraph, str, int]:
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
    return DirectedGraph(edges, vertices=(EGO,)), source, duplicates
