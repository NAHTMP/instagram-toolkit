# Instagram Toolkit v1.0.0

A modular Python toolkit for Instagram analytics and automation. A01, A02, A03,
A04, A06, E03 and E04 analyze local relationship records.
No account access or online collection runs.

## Installation

Use Python 3.14 or newer. Download the wheel from the private GitHub
release into a local directory. From that directory in PowerShell, create
a fresh environment and install the local file without contacting an index.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\instagram_toolkit-1.0.0-py3-none-any.whl
.\.venv\Scripts\python.exe -m instagram_toolkit.agents.a06 --help
```

For source usage, start in the repository root. No build is required.
Examples below use the environment's Python. Substitute
`.\.venv\Scripts\python.exe` for `python` if the environment is inactive.
Paths are relative to your current directory. Keep data and reports private.

```powershell
python -m instagram_toolkit.agents.a01 --help
python -m instagram_toolkit.agents.a01 --log-level INFO
python -m unittest discover -s tests -v
```

Replace the final module component with any ID below.

| Module | Agent | Input |
| --- | --- | --- |
| a01 | Unfollower Tracker | Two follower snapshots |
| a02 | Non-Mutual Tracker | Local export or snapshot |
| a03 | New Follower Tracker | Two follower snapshots |
| a04 | Mutual Tracker | Local export or snapshot |
| a06 | Account Auditor | Local export or snapshot, optional earlier snapshot |
| e03 | Social Graph Analyzer | Local export or snapshot with both lists |
| e04 | Community Detector | Observed graph JSON, local export or snapshot |

API access cannot be assumed to provide complete follower or following lists.

Each agent owns its entry point and may use shared code in
`instagram_toolkit.core`. Agents must remain independent. See
[architecture and conventions](docs/architecture.md).

Keep personal inputs under `data/`, secrets under `secrets/`, and
generated files under `snapshots/` or `reports/`. These paths are ignored.
Review staged files for sensitive content before committing.

## Local relationship imports

Request a JSON export for one account through Instagram's own export tools.
Include followers and following, choose the full date range, and keep the
original filenames. Put the ZIP, extracted directory or single JSON file
under ignored `data/`. Run from the repository root. No sign-in, network
access or extraction is performed by the toolkit.

Keep `followers.json` or contiguous numbered parts starting with
`followers_1.json` together with `following.json` in one directory.
For a follower-only snapshot, following data is optional. Use UTF-8 JSON.
Each row needs one object in `string_list_data` with a username in
`value` and optional integer Unix seconds in `timestamp`. Following rows
can supply `title` when `value` is absent.
**Coverage is synthetic only. Real export compatibility is unverified.**

```python
from datetime import UTC, datetime
from pathlib import Path

from instagram_toolkit.core.acquisition import load_export
from instagram_toolkit.core.snapshots import capture, load, save
from instagram_toolkit.core.validation import require_usable

export = load_export(Path("data/example.zip"))
snapshot = capture("local-example", export, datetime.now(UTC))
save(snapshot)
stored = load(snapshot.account_label, snapshot.snapshot_id)
followers = require_usable(stored.export.followers)
```

Here the acquisition time is local ingestion time. Supply a known acquisition
time instead when available. Always inspect warnings and completeness before
using records. A successful import alone cannot establish full coverage.

Supported inputs include follower arrays or `relationships_followers`
wrappers and `relationships_following` objects. Usernames are trimmed,
lowercased and deduplicated. Missing, malformed and partial results fail
the usability check. Snapshot v1 is local UTF-8 JSON under `snapshots/`.
See [the core contract](docs/architecture.md#local-relationship-data)
for field requirements, limits, errors, storage and agent integration.

## A02 - Non-Mutual Tracker

A02 computes **Following minus Followers** by normalized username. It lists
accounts found only in the supplied following records. Results are always
provisional. Missing records can reflect incomplete coverage, username
changes or reuse. Zero differences cannot prove every relationship is mutual.

From the checkout root, select one local source. For an extracted export or
ZIP, include both JSON datasets from the same authorized account. A single
one-direction file is insufficient. An account label is optional in this mode.

```powershell
python -m instagram_toolkit.agents.a02 --help
python -m instagram_toolkit.agents.a02 --export data/example
python -m instagram_toolkit.agents.a02 --export data/example.zip --format json --account synthetic --output reports/a02.json
```

For a saved snapshot, use its exact account label and ID. Replace the
fictional ID below. The optional root defaults to `snapshots/` and contains
the account directories.

```powershell
python -m instagram_toolkit.agents.a02 --snapshot-id 11111111111141118111111111111111 --account synthetic --snapshot-dir snapshots --format json --log-level INFO
```

Default text shows counts, normalized names and uncertainty. JSON v1 adds
original references, timestamps, provenance and validation warnings.
Results go to stdout or a new UTF-8 file. Diagnostics go to stderr.
Exit codes are 0 for success, 2 for arguments, 3 for rejected input and 4
for output failure. A logging-only invocation remains a successful no-op.

**Reports contain private plaintext.** Use the ignored `reports/` directory
or private storage outside the repository. Choose a fresh filename each time.
File publication needs hard links. No accounts are modified. Real Instagram
export compatibility remains unverified. See the [A02 contract](docs/architecture.md#a02-analysis).

## A04 - Mutual Tracker

A04 lists normalized usernames observed in both the follower and following
datasets. Results are provisional, even with zero matches. Coverage is
unknown and usernames can change or be reused. Verification is synthetic
only. Real Instagram export compatibility remains unverified.

```powershell
python -m instagram_toolkit.agents.a04 --export data/example
python -m instagram_toolkit.agents.a04 --export data/example.zip --format json --output reports/a04.json
python -m instagram_toolkit.agents.a04 --snapshot-id 11111111111141118111111111111111 --account synthetic --snapshot-dir snapshots
```

Use the A02 options, exit codes and private file precautions above. Replace
the sample ID and label with your own. Both lists must pass core validation.
JSON v1 includes counts, source metadata, UTC analysis time, completeness
and warnings. Each entry in `mutual` pairs the original `follower` and
`following` records, including their separate optional event timestamps.

## A01 - Unfollower Tracker

Compare **previous followers minus current followers** by normalized username.
Capture two authorized exports for the same account, older first. The shared
capture command accepts a directory, ZIP or supported follower JSON. It needs
usable followers and preserves any following dataset for other agents.
It prints the new snapshot ID to stdout. Check that each capture succeeds.

```powershell
$old = python -m instagram_toolkit.core.capture --account demo --export data/older.zip
$new = python -m instagram_toolkit.core.capture --account demo --export data/newer.zip
python -m instagram_toolkit.agents.a01 --account demo --previous-snapshot-id $old --current-snapshot-id $new
```

Both commands default to the ignored `snapshots/` root. Pass the same
`--snapshot-dir PATH` to all three invocations for a different private root.
Use the same exact account label and distinct IDs with strictly increasing
UTC acquisition times. These times record local import. Verify the actual
export dates yourself, especially when importing historical archives.

A01 defaults to text. Add `--format json --output reports/a01.json` for a
new private UTF-8 report. JSON v1 includes both IDs, acquisition times,
unique follower counts, analysis time, coverage, observed_unfollower_count
and observed_unfollowers with original earlier relationship metadata.
Following data is unnecessary. Equal lists and valid empty lists are allowed.
Coverage is unknown. Missing usernames may reflect renames or incomplete
exports, so even a zero result is provisional. No unfollow action is confirmed.

Use --help for options and --log-level INFO for diagnostics. Bare A01 and
logging-only invocations retain the existing no-op behavior. Exit codes are
0 for success, 2 for argument errors, 3 for rejected input and 4 for storage
or report failures. Keep plaintext snapshots and reports out of Git.

## A03 - New Follower Tracker

Using the two snapshot IDs captured above, compute **current followers
minus previous followers** by normalized username. Use the same account
label and an earlier acquisition for the previous snapshot.

```powershell
python -m instagram_toolkit.agents.a03 --account demo --previous-snapshot-id $old --current-snapshot-id $new
```

A03 accepts the same options and exit codes as A01. Add
`--format json --output reports/a03.json` to save a new private report.
JSON v1 includes both IDs, UTC acquisition times, analysis time, unique
follower counts, coverage, `observed_new_follower_count` and
`observed_new_followers`. Each appearance retains the current source row,
original username and optional relationship timestamp. This count may
exceed net growth if other usernames disappeared.

Results are provisional, including zero appearances. Renames and incomplete
exports can change which usernames appear. Neither a new appearance nor
a relationship timestamp confirms a new follow action during the interval.

## A06 - Account Auditor

```powershell
python -m instagram_toolkit.agents.a06 --export data/demo
python -m instagram_toolkit.agents.a06 --account demo --snapshot-id $new --format json
python -m instagram_toolkit.agents.a06 --account demo --current-snapshot-id $new --previous-snapshot-id $old --format json --output reports/audit.json
```

Supply both lists in a directory, ZIP or current snapshot. The audit counts
unique normalized usernames, their intersection and each one-sided difference.
Both followers and mutuals are divided by following to give the ratio and
reciprocity respectively. JSON v1 uses a fraction for reciprocity and text
uses a percentage. Zero following makes both metrics unavailable (JSON null).

An optional earlier snapshot needs usable followers from the same account.
Growth is current minus previous follower count, or null without history.
Snapshots are ordered by acquisition time. Coverage is unknown, so all
results are provisional. Duplicate warnings are summarized by list.
Reports contain private aggregates. Shared output protection and exit
codes apply. No account access or engagement estimates are involved.

## E03 - Social Graph Analyzer

```powershell
python -m instagram_toolkit.agents.e03 --export data/demo
python -m instagram_toolkit.agents.e03 --account demo --snapshot-id $new --format json --output reports/graph.json
```

Supply both lists in a directory, ZIP or snapshot. Followers point to
`@ego`, and `@ego` points to followed usernames. This reserved ID keeps
the central account separate from normalized usernames. Missing edges
are unknown. No connections between third parties are inferred.

JSON v1 lists sorted vertices with degrees, directed edges as
`[source, target]`, reciprocal pairs once each, and weak components
computed ignoring direction. Reports contain private usernames and
relationships. Use ignored storage. Existing files are protected.

All metrics are provisional. With n vertices and m directed edges,
observed density is m / (n × (n − 1)). Reciprocity is the fraction of
edges whose reverse is observed. Degree centrality is (in + out) /
(2 × (n − 1)), normalized to [0, 1]. Two empty lists leave only the
central vertex. Undefined metrics are unavailable in text and null in
JSON. These measures describe the supplied graph, not network-wide coverage.

## E04 - Community Detector

```powershell
python -m instagram_toolkit.agents.e04 --graph data/observed.json --max-iterations 100
python -m instagram_toolkit.agents.e04 --graph data/observed.json --format json --output reports/groups.json
python -m instagram_toolkit.agents.e04 --export data/demo
python -m instagram_toolkit.agents.e04 --account demo --snapshot-id $new
```

Use authorized local JSON up to 32 MiB. Supply unique, case-sensitive,
printable string IDs without outer whitespace, or E03 vertex objects with
an id field. Declare both endpoints of every directed edge. No self-loops.
Only vertices and edges are read. Example input follows.

```json
{"vertices":["a","b","c","d"],"edges":[["a","b"],["b","c"],["c","a"]]}
```

Repeated and reciprocal edges collapse into one undirected link. Each
vertex starts with its own label. A pass updates labels immediately in
ascending degree then ID order. A tied incumbent stays, otherwise the
smallest most frequent neighbor label wins. Convergence requires a pass
without changes or no links. The default limit is 100 passes.

Communities C1, C2 and so on are ordered by smallest member ID. Isolates
remain singletons. Density divides internal links by possible unordered
pairs. Modularity sums internal links divided by total links minus the
squared share of total degree for each group. Undefined values appear as
unavailable or JSON null. Membership is private and provisional. Missing
edges are unknown. Ego exports, snapshots and E03 reports cannot support
meaningful third-party community inference. Use ignored storage.

## Private release verification

Run each step from the repository root with the development environment.
The integration script captures synthetic data in temporary storage. It
checks exact sets, arithmetic, graph coverage and the E03 to E04 handoff.
The wheel script uses pip build isolation with setuptools, checks the
archive against tracked package sources, installs offline in a temporary
environment and checks all seven installed CLIs outside the checkout.
Only the verified wheel is retained under ignored `dist/`. No upload occurs.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tools\integration.py
.\.venv\Scripts\python.exe tools\verify_wheel.py
```
