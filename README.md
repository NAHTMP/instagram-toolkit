# Instagram Toolkit

A modular Python toolkit for Instagram analytics and automation. IT-01
provides independent command-line shells only. No account access,
data collection or analysis runs.

Run from the repository root with Python 3.14 and the existing virtual
environment active. No installation or build is required.

```powershell
python -m instagram_toolkit.agents.a01 --help
python -m instagram_toolkit.agents.a01 --log-level INFO
python -m unittest discover -s tests -v
```

Replace the final module component with any ID below.

| Module | Agent | Planned input |
| --- | --- | --- |
| a01 | Unfollower Tracker | Instagram exports |
| a02 | Non-Mutual Tracker | Instagram exports |
| a03 | New Follower Tracker | Instagram exports |
| a04 | Mutual Tracker | Instagram exports |
| a06 | Account Auditor | Authorized API operations and local data |
| e03 | Social Graph Analyzer | Authorized relationship datasets |
| e04 | Community Detector | Authorized relationship datasets |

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

IT-02 provides a Python library. The seven CLI entry points remain shells.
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
