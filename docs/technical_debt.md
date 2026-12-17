# Technical debt

## IT-04

- A02 and A04 share CLI arguments and report publication. Each still handles
  its own input dispatch and output formatting. Revisit the remaining
  duplication in IT-05.1 if another agent needs the same workflow.
- Before release, verify the two-direction import with an authorized local
  Instagram export. Current coverage uses synthetic fixtures. Never commit
  real exports or reports.
- JSON reports are built in memory. Assess streaming only if real workloads
  show memory pressure. Hard-link support is required for file publication.

## IT-05

- Capture timestamps reflect local ingestion. For historical comparisons,
  users must verify source ordering. At IT-05.1 review whether export date
  evidence is available separately and how to flag repeat imports of the
  same export without rejecting legitimate unchanged follower lists.
- A01 matches usernames. Renames, account removal and export omissions
  cannot be distinguished from unfollows. Real export verification is pending.
