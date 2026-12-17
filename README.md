# Instagram Toolkit

Analyze Instagram follower relationships on your own machine using Python 3.14+
and the standard library. Seven independent command-line tools compare exports,
track changes between snapshots, summarize reciprocity and explore the structure
of observed social graphs.

**No login, credentials or live requests are required.** The toolkit processes
files you supply. It never follows, unfollows or modifies an account.

[Download v1.0.0](https://github.com/NAHTMP/instagram-toolkit/releases/tag/v1.0.0)
· [Architecture](docs/architecture.md) · [Changelog](CHANGELOG.md)

## What can you learn?

| Agent | Question | Calculation |
| --- | --- | --- |
| A01 · Unfollower Tracker | Which usernames disappeared? | Previous followers minus current followers |
| A02 · Non-Mutual Tracker | Which accounts do I follow that are missing from my followers? | Following minus followers |
| A03 · New Follower Tracker | Which usernames appeared? | Current followers minus previous followers |
| A04 · Mutual Tracker | Which usernames appear in both lists? | Intersection of followers and following |
| A06 · Account Auditor | How do the counts, ratios and trends fit together? | Unique counts, one-sided counts, reciprocity, follower-to-following ratio and optional net growth |
| E03 · Social Graph Analyzer | What does the observed network look like? | Directed edges, degrees, centrality, reciprocal pairs, density and weak components |
| E04 · Community Detector | Which vertices group together in a supplied graph? | Deterministic label propagation, community sizes, internal density, isolates and modularity |

All results are **provisional**. A username missing from an export is evidence
of a difference in the supplied records. It cannot establish that someone
unfollowed you. Real-world Instagram export compatibility remains unverified.

## Installation

Use Python 3.14 or newer. The examples use Windows PowerShell and a virtual
environment. Choose one installation method.

### Install the release wheel

Download `instagram_toolkit-1.0.0-py3-none-any.whl` from the
[GitHub release](https://github.com/NAHTMP/instagram-toolkit/releases/tag/v1.0.0).
Run these commands from the directory containing the wheel.

```powershell
py -3.14 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --no-index --no-deps .\instagram_toolkit-1.0.0-py3-none-any.whl
& $py -m instagram_toolkit.agents.a06 --help
```

### Run from source

```powershell
git clone https://github.com/NAHTMP/instagram-toolkit.git
Set-Location instagram-toolkit
py -3.14 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m instagram_toolkit.agents.a06 --help
```

No build step is required from the repository root. Keep the same PowerShell
session for the examples below, or set `$py` again in your working directory.

## Try all seven agents with fictional data

This example creates a fresh temporary directory and two small
synthetic exports. It works with either installation method.

```powershell
$demo = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
$before = New-Item -ItemType Directory -Path (Join-Path $demo.FullName "before")
$after = New-Item -ItemType Directory -Path (Join-Path $demo.FullName "after")
$store = Join-Path $demo.FullName "snapshots"
$graph = Join-Path $demo.FullName "graph.json"

function ConvertTo-DemoRows([string[]]$Names) {
    foreach ($name in $Names) {
        @{ string_list_data = @(@{ value = $name }) }
    }
}

$previous = @(ConvertTo-DemoRows -Names "demo_a","demo_b","demo_c")
$current = @(ConvertTo-DemoRows -Names "demo_b","demo_c","demo_d","demo_e")
$outgoing = @{ relationships_following = @(ConvertTo-DemoRows -Names "demo_c","demo_e","demo_f") }
ConvertTo-Json -InputObject $previous -Depth 6 | Set-Content (Join-Path $before.FullName "followers.json") -Encoding UTF8
ConvertTo-Json -InputObject $current -Depth 6 | Set-Content (Join-Path $after.FullName "followers.json") -Encoding UTF8
ConvertTo-Json -InputObject $outgoing -Depth 6 | Set-Content (Join-Path $after.FullName "following.json") -Encoding UTF8
```

### Compare two snapshots

Capture the older export first. Each capture prints a unique snapshot ID.
Use the same account label and snapshot directory throughout.

```powershell
$account = @("--account", "demo", "--snapshot-dir", $store)
$old = & $py -m instagram_toolkit.core.capture @account --export $before.FullName
$new = & $py -m instagram_toolkit.core.capture @account --export $after.FullName
$history = @("--previous-snapshot-id", $old, "--current-snapshot-id", $new)

& $py -m instagram_toolkit.agents.a01 @account @history
& $py -m instagram_toolkit.agents.a03 @account @history
& $py -m instagram_toolkit.agents.a06 @account @history --format json
```

A01 reports `demo_a` as missing. A03 reports `demo_d` and `demo_e` as
new appearances. A06 reports net growth of one follower. The counts reconcile
as **3 previous + 2 appearances − 1 disappearance = 4 current**.

### Compare both directions and inspect the graph

```powershell
& $py -m instagram_toolkit.agents.a02 --export $after.FullName
& $py -m instagram_toolkit.agents.a04 @account --snapshot-id $new
& $py -m instagram_toolkit.agents.e03 @account --snapshot-id $new --format json --output $graph
& $py -m instagram_toolkit.agents.e04 --graph $graph --max-iterations 100
```

| Observation | Expected result |
| --- | --- |
| Mutual usernames | `demo_c`, `demo_e` |
| Following only | `demo_f` |
| Followers only | `demo_b`, `demo_d` |
| Following reciprocity | 2 of 3, or 66.67% |
| Directed graph | 6 vertices including `@ego`, 7 edges |
| Undirected projection | 5 links, 1 group |

The single group reflects the star shape of the observed graph. **An ego
export cannot reveal relationships among other accounts.** For a meaningful
community analysis, supply authorized observations across multiple accounts.

## Input and output conventions

### Relationship exports

Request a JSON export for one account, including followers and following
over the full date range. Keep the original filenames together in one
directory. Point `--export` at the directory or a supported ZIP archive.
Nested directories are supported. ZIP members are read without extraction.

| File | Accepted JSON |
| --- | --- |
| `followers.json` or `followers_1.json`, `followers_2.json`, … | Array or object containing a `relationships_followers` array |
| `following.json` | Object containing a `relationships_following` array |

Each row requires one object in `string_list_data`. Its `value` holds the
username. Following rows can use `title` when `value` is absent. Optional
timestamps represent Unix seconds. Numbered parts start at one and must
be contiguous. HTML exports are unsupported.

A01 and A03 require only followers, so capture also accepts a single
supported follower file. A02, A04, A06 and E03 need both directions for
the current analysis. E04 accepts the same inputs or a graph file.
See the [data contract](docs/architecture.md#local-relationship-data)
for validation rules, archive limits and snapshot storage.

### Graph JSON

Use unique, printable, case-sensitive string IDs without outer whitespace.
Declare every endpoint, including isolated vertices. Self-loops are rejected.
E04 accepts local JSON up to 32 MiB, including E03 reports with vertex objects.

```json
{
  "vertices": ["a", "b", "c", "d"],
  "edges": [["a", "b"], ["b", "c"], ["c", "a"]]
}
```

Here `d` is isolated. Save the example as `data/observed.json` and run
`& $py -m instagram_toolkit.agents.e04 --graph data/observed.json --format json`.

E03 represents the account as `@ego`. Followers point toward it and following
edges point away. E04 collapses repeated and reciprocal links into a single
undirected edge, then updates labels in degree and ID order. It reports
whether labels stabilized within the iteration limit (default 100).
Community IDs are local to a partition.

### Reports and privacy

- Text is the default. Use `--format json` for structured output and
  `--output PATH` for a new UTF-8 file. Diagnostics go to stderr.
  Use `--help` for each agent's options and `--log-level INFO` for diagnostics.
- Exit codes are `0` for success, `2` for invalid arguments, `3` for rejected
  inputs and `4` for storage or publication errors.
- **Exports, snapshots and reports contain private plaintext.** Use only
  authorized records. Keep them under ignored `data/`, `snapshots/` and
  `reports/` directories or outside the checkout. Git exclusions do not
  encrypt files or protect arbitrary output paths. Never attach personal
  data to issues, screenshots or example reports.
- Snapshot and report publication require hard-link support. Existing files
  are protected against accidental overwrites. Snapshot checksums detect
  corruption but cannot authenticate the source.

## Architecture and engineering choices

The repository contains one Python package with seven independent module
entry points. Agents depend on shared core modules and never import one
another. The core has no agent dependencies.

| Layer | Responsibility |
| --- | --- |
| `instagram_toolkit/core/` | Bounded file reads, JSON parsing, normalization, validation, snapshots, graph structures and CLI utilities |
| `instagram_toolkit/agents/` | Agent-specific calculations, result validation and presentation |
| `tests/` | Standard-library `unittest` coverage with synthetic inputs |
| `tools/` | Cross-agent integration and isolated wheel verification |

Typed dataclasses retain relationship metadata. Set operations compare
normalized usernames. Adjacency maps support directed graph metrics and
iterative traversal. Stable ordering makes results reproducible for the same
records, apart from generated IDs and timestamps. Python's standard library
provides all runtime functionality. The wheel build uses setuptools.

## Validation

**117 tests passed in 18.381 seconds** during v1.0.0 validation. The synthetic
integration workflow checked all seven CLIs against known relationships,
including historical counts and graph membership. All seven installed
entry points also passed smoke checks in a clean environment.

You can reproduce the checks from a source checkout.

```powershell
& $py -m unittest discover -s tests -v
& $py tools\integration.py
& $py tools\verify_wheel.py
```

The wheel check requires Git and access to the build backend. It inspects the
package, installs it offline in a temporary environment and checks the
installed CLIs. The verified wheel is saved under `dist/`.

## Limitations and future work

- **Acquisition depends on supplied exports.** No live API or browser
  collection runs. Real Instagram export variants have not been verified.
  A useful next step is local compatibility testing against authorized
  exports, followed by synthetic fixtures for any newly observed schemas.
- **Coverage is unknown.** Valid empty collections are supported. Missing,
  malformed or partially parsed required lists stop analysis. Even valid
  lists may omit relationships. Renames and username reuse affect comparisons.
  Acquisition time records the import, so verify the original export order.
- **Metrics describe observations.** Undefined ratios appear as unavailable
  or JSON `null`. Missing edges remain unknown. Community assignments depend
  on the observed links and deterministic tie-breaking.
- **Large reports are held in memory.** Future work could evaluate streaming
  output and clearer evidence of export chronology. See the
  [technical debt backlog](docs/technical_debt.md) for trade-offs.
