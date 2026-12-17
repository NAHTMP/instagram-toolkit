"""Exercise seven source CLIs on disposable synthetic data."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
A, B, C, D, E, F = ("release_fake_" + c for c in "abcdef")


def invoke(module: str, *args: object) -> str:
    return subprocess.run(
        [sys.executable, "-m", "instagram_toolkit." + module, *map(str, args)],
        cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8",
        timeout=60,
    ).stdout.strip()


def rows(*names: str) -> list[dict]:
    return [{"string_list_data": [{"value": name, "timestamp": 123}]}
            for name in names]


def check(root: Path) -> None:
    account = ("--account", "synthetic", "--snapshot-dir", root / "snapshots")
    earlier = root / "followers.json"
    earlier.write_text(json.dumps(rows(A, B, C)), encoding="utf-8")
    later = root / "export.zip"
    with ZipFile(later, "w") as archive:
        archive.writestr("data/followers_1.json", json.dumps(rows(B, C)))
        archive.writestr("data/followers_2.json", json.dumps(rows(D, E, B.upper())))
        archive.writestr("data/following.json", json.dumps({
            "relationships_following": rows(C.upper(), E, F)
        }))
    old = invoke("core.capture", *account, "--export", earlier)
    new = invoke("core.capture", *account, "--export", later)
    history = (*account, "--previous-snapshot-id", old, "--current-snapshot-id", new)
    current = (*account, "--snapshot-id", new)

    def report(agent: str, *args: object) -> dict:
        path = root / (agent + ".json")
        stdout = invoke("agents." + agent, *args, "--format", "json", "--output", path)
        assert not stdout, agent
        data = json.loads(path.read_bytes())
        assert data["agent"] == agent.upper() and data["provisional"] is True, agent
        return data

    lost = report("a01", *history)
    added = report("a03", *history)
    diff = report("a02", "--export", later)
    mutual = report("a04", *current)
    audit = report("a06", *history)
    graph = report("e03", *current)
    partition = report("e04", "--graph", root / "e03.json")

    for change in (lost, added):
        assert change["previous_snapshot_id"] == old and change["current_snapshot_id"] == new
        assert change["previous_follower_count"] == 3 and change["current_follower_count"] == 4
    assert [r["account"]["username"] for r in lost["observed_unfollowers"]] == [A]
    assert [r["account"]["username"] for r in added["observed_new_followers"]] == [D, E]
    growth = added["observed_new_follower_count"] - lost["observed_unfollower_count"]
    assert audit["follower_growth"] == growth == 1
    assert audit["previous_follower_count"] + growth == audit["follower_count"] == 4
    assert [r["account"]["username"] for r in diff["non_mutual"]] == [F]
    assert [r["follower"]["account"]["username"] for r in mutual["mutual"]] == [C, E]
    assert audit["mutual_count"] == diff["mutual_count"] == mutual["mutual_count"] == 2
    assert diff["non_mutual_count"] == audit["non_mutual_following_count"] == 1
    assert mutual["mutual_count"] + diff["non_mutual_count"] == audit["following_count"] == 3
    assert audit["non_mutual_follower_count"] == 2
    assert audit["follower_to_following_ratio"] == 4 / 3
    assert audit["following_reciprocity_rate"] == 2 / 3

    ego = "@ego"
    vertices = sorted([ego, B, C, D, E, F])
    assert [v["id"] for v in graph["vertices"]] == vertices
    assert graph["vertex_count"] == partition["vertex_count"] == 6
    edges = [(x, ego) for x in (B, C, D, E)] + [(ego, x) for x in (C, E, F)]
    assert sorted(map(tuple, graph["edges"])) == sorted(edges)
    assert graph["edge_count"] == 7 and graph["reciprocity_rate"] == 4 / 7
    assert graph["weak_components"] == [vertices]
    assert partition["undirected_edge_count"] == 5 and partition["converged"]
    assert partition["community_count"] == len(partition["communities"]) == 1
    group, = partition["communities"]
    assert group["members"] == vertices and group["size"] == 6
    assert group["internal_edge_count"] == 5 and partition["modularity"] == 0
    assert "insufficient" in " ".join(partition["warnings"])
    print("PASS: 7 agents, 3 + 2 - 1 = 4 followers, 2 + 1 = 3 following, "
          "6 vertices, 7 directed edges, 5 projected links, 1 ego group.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without optimization to enable checks.")
    with TemporaryDirectory() as folder:
        check(Path(folder))
