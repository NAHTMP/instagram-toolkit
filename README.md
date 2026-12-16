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
