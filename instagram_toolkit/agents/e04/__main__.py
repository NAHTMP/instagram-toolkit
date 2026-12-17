"""Community reports for local graph JSON, exports and snapshots."""

import json
import logging
import sys
from pathlib import Path

from instagram_toolkit.core.acquisition import load_export
from instagram_toolkit.core.cli import (
    configure_logging, relationship_arguments, write_report,
)
from instagram_toolkit.core.ego import build_ego
from instagram_toolkit.core.exceptions import (
    ExportError, SnapshotError, ValidationError,
)
from instagram_toolkit.core.graph import DirectedGraph
from instagram_toolkit.core.snapshots import load
from instagram_toolkit.core.validation import document

from .analyzer import Result, analyze


def _load_graph(path: Path) -> DirectedGraph:
    limit = 32 * 1024 * 1024
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValidationError("graph exceeds size limit")
    data = document(raw)
    if (not isinstance(data, dict) or not isinstance(data.get("vertices"), list)
            or not isinstance(data.get("edges"), list)):
        raise ValidationError("expected vertex and edge arrays")
    vertices = set()
    for item in data["vertices"]:
        key = item.get("id") if isinstance(item, dict) else item
        if (type(key) is not str or not key or not key.isprintable()
                or key != key.strip() or key in vertices):
            raise ValidationError("invalid or duplicate vertex ID")
        vertices.add(key)
    for pair in data["edges"]:
        if (type(pair) is not list or len(pair) != 2
                or any(type(v) is not str or v not in vertices for v in pair)):
            raise ValidationError("invalid observed edge")
    return DirectedGraph(data["edges"], vertices=vertices)


def _metric(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:.6g}"


def _render(result: Result, fmt: str | None) -> str:
    report = result.as_dict()
    if fmt == "json":
        return json.dumps(report, sort_keys=True, allow_nan=False) + "\n"
    lines = [
        "E04 - Community Detector (provisional)",
        f"Vertices: {report['vertex_count']}",
        f"Observed undirected edges: {report['undirected_edge_count']}",
        f"Communities: {report['community_count']}",
        f"Modularity: {_metric(report['modularity'])}",
        f"Iterations: {result.iterations}/{result.max_iterations}",
        f"Converged: {result.converged}",
        f"Isolates: {json.dumps(report['isolated_vertices'])}",
        *report["warnings"],
    ]
    for group in report["communities"]:
        lines.append(f"{group['id']} size={group['size']} "
                     f"internal_edges={group['internal_edge_count']} "
                     f"density={_metric(group['density'])} "
                     f"members={json.dumps(group['members'])}")
    return "\n".join(lines) + "\n"


def main() -> int:
    args = relationship_arguments("E04 - Community Detector", graph=True)
    configure_logging(args.log_level)
    try:
        if args.graph is not None:
            graph = _load_graph(args.graph)
        elif args.export is not None:
            graph, _, _ = build_ego(load_export(args.export))
        elif args.snapshot_id is not None:
            snapshot = load(args.account, args.snapshot_id,
                            root=args.snapshot_dir or Path("snapshots"))
            graph, _, _ = build_ego(snapshot)
        else:
            logging.getLogger(__package__).info("No input selected.")
            return 0
        content = _render(analyze(graph, args.max_iterations), args.format)
    except (ExportError, SnapshotError, ValidationError, OSError):
        print("E04: check graph structure, relationship lists or snapshot identity.",
              file=sys.stderr)
        return 3
    try:
        if args.output is None:
            sys.stdout.buffer.write(content.encode("utf-8"))
            sys.stdout.buffer.flush()
        else:
            write_report(args.output, content)
    except (OSError, NotImplementedError, UnicodeError):
        print("E04: cannot publish report. Check destination and hard-link support.",
              file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
