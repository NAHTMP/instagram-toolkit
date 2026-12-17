"""Run E03 on authorized local records."""

import json
import logging
import sys
from pathlib import Path

from instagram_toolkit.core.acquisition import load_export
from instagram_toolkit.core.cli import (
    configure_logging, relationship_arguments, write_report,
)
from instagram_toolkit.core.exceptions import (
    ExportError, SnapshotError, ValidationError,
)
from instagram_toolkit.core.snapshots import load

from .analyzer import EGO, Result, analyze


def _metric(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:.6g}"


def _render(result: Result, fmt: str | None) -> str:
    result.validate()
    graph = result.graph
    if fmt == "json":
        report = dict(graph.as_dict(), agent="E03", schema_version=1,
                      ego=EGO, source_type=result.source_type,
                      provisional=result.provisional, completeness="unknown",
                      warnings=result.warnings)
        return json.dumps(report, sort_keys=True, allow_nan=False) + "\n"
    lines = [
        "E03 - Social Graph Analyzer (provisional)",
        f"Source: {result.source_type}",
        f"Vertices: {graph.vertex_count} including {EGO}",
        f"Observed directed edges: {graph.edge_count}",
        f"Reciprocal pairs: {len(graph.reciprocal_pairs)}",
        f"Reciprocity rate: {_metric(graph.reciprocity_rate)}",
        f"Observed density: {_metric(graph.density)}",
        f"Weak components: {len(graph.weak_components())}",
        *result.warnings,
        "Vertex  In-degree  Out-degree  Normalized degree centrality",
    ]
    for v in graph.vertices:
        lines.append(f"{v}  {graph.in_degree(v)}  {graph.out_degree(v)}  "
                     f"{_metric(graph.degree_centrality(v))}")
    return "\n".join(lines) + "\n"


def main() -> int:
    args = relationship_arguments("E03 - Social Graph Analyzer")
    configure_logging(args.log_level)
    if args.export is None and args.snapshot_id is None:
        logging.getLogger(__package__).info("No input selected.")
        return 0
    try:
        if args.export is not None:
            data = load_export(args.export)
        else:
            data = load(args.account, args.snapshot_id,
                        root=args.snapshot_dir or Path("snapshots"))
        content = _render(analyze(data), args.format)
    except (ExportError, SnapshotError, ValidationError, OSError):
        print("E03: check both lists and snapshot identity.", file=sys.stderr)
        return 3
    try:
        if args.output is None:
            sys.stdout.buffer.write(content.encode("utf-8"))
            sys.stdout.buffer.flush()
        else:
            write_report(args.output, content)
    except (OSError, NotImplementedError, UnicodeError):
        print("E03: cannot publish report. Check destination and hard-link "
              "support.", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
