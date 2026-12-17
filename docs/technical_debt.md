# Technical debt for v1.0.0

## Release review

- A02 and A04 now normalize offset-aware acquisition times at the analysis
  boundary. Capture diagnostics cover both temporal agents.
- The release workflow checks a private wheel in an isolated environment.
  Build isolation needs access to a trusted setuptools distribution.
- No local authorized export was available during IT-10. Compatibility with
  real export variants remains unverified. Check authorized records locally
  before relying on results. Never attach them to issues or releases.

## Addressed

- Snapshot and export reads now request the source size plus one byte
  after checking the configured limit. This avoids reserving the entire
  limit for small files. Snapshot reads reject size changes and still
  verify the checksum, account identity and dataset invariants.
- Unix seconds within the documented UTC range now use epoch arithmetic.
  Windows rejected the previous conversion at the upper bound.
- Capture warns on stderr when a saved snapshot contains malformed or
  partial following data. Usable followers remain available to A01.
- A01 warns when both parsed follower datasets are identical. It still
  permits legitimate unchanged lists and reports zero disappearances.

## Deferred

- **History and identity.** Import order cannot prove export chronology.
  The identical-data warning compares parsed followers including source
  positions and metadata. It cannot identify every repeat import or prove
  two exports are identical. Verify original dates manually. Renames,
  removals and incomplete coverage keep all results provisional.
- **CLI duplication.** Agents share argument handling and publication.
  Keep dispatch local until a concrete inconsistency justifies extraction.
- **JSON memory.** Rendering materializes the report. At 10,000 accounts
  per direction the largest measured report was about 1.9 MB. Defer
  streaming until realistic reports warrant the added complexity.
- **Hard links.** Retain exclusive publication to prevent overwrites.
  On unsupported volumes use a private local directory with hard links.
  Consider alternatives only if deployment needs require them.

## IT-06

- A03 shares A01's identity and chronology limits. A username absent from
  the earlier export may have been renamed, omitted or seen before that
  snapshot. Two snapshots cannot establish the first-ever follow date.
  Real-export compatibility remains unverified.

## IT-07

- Official API integration is deferred. A06 uses local relationship data only.
  Unknown coverage and export timing can distort net follower changes.

## IT-08

- Ego-only exports produce one weak component even with no observed edges.
  Third-party connectivity and wider network density remain unknown.
- Graph JSON includes usernames and materializes all edges in memory.
  Consider streaming only if report sizes become a practical constraint.

## IT-09

- Label propagation can merge distinct groups and depends on vertex IDs
  for tie-breaking. Community IDs are local to each partition.
- Ego-only data lacks observations between neighbors. Use authorized
  multi-account graph data for exploratory grouping. JSON input is capped
  at 32 MiB because parsing and projection hold the graph in memory.
