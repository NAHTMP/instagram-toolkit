# Changelog

## 1.0.0

First private release for Python 3.14 or newer. No third-party runtime
dependencies. All analysis runs locally on authorized records.

- A01 and A03 compare snapshots for observed disappearances and appearances.
- A02 and A04 identify one-sided following and mutual relationships.
- A06 summarizes counts, ratios, reciprocity and optional net follower change.
- E03 builds a directed ego graph. E04 groups observed vertices using
  deterministic label propagation on an undirected projection.
- Read supported JSON files, directories and ZIPs. Capture account-scoped
  snapshots and produce provisional text or JSON reports without overwriting
  existing files.
- A02 and A04 normalize offset-aware snapshot acquisition times to UTC.
  Capture diagnostics explain which analyses can use damaged following data.

### Limitations

Real Instagram export compatibility remains unverified. Missing records and
renamed usernames can affect comparisons. Acquisition order does not prove
export chronology. Ego graphs cannot establish third-party communities.
Reports and snapshots are private plaintext and require hard-link support
for publication. No online acquisition or account actions are included.
