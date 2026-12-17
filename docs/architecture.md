# Architecture and conventions

The flat package layout supports running modules directly from the checkout.
Project metadata targets the verified Python 3.14 series and newer.
Distribution packaging is deferred.

- Keep package initializers free of registration and execution side effects.
- Each agents/<id>/__main__.py owns its parser and per-run configuration.
  Add agent-specific arguments there. Share common options in core/cli.py.
- Use only the standard library, core and the agent's own modules.
  Core and package initializers outside individual agents must stay
  independent of agents. Use static imports so tests can check boundaries.
- Configure logging only during CLI execution. Each invocation defaults
  to WARNING and accepts --log-level. Use logging.getLogger(__name__)
  in library modules. Keep diagnostics on stderr and results on stdout.
  Never log secrets, account identifiers or raw datasets.
- Add synthetic unittest cases under tests/ for new behavior. Extend the
  expected agent list when adding a package. Never use real exports in tests.

## Local relationship data

### Acquisition and schema scope

Only synthetic cases in tests/test_export_parser.py and tests/test_snapshots.py
have been exercised. The fixtures are inline so malformed documents, archives
and temporary folder layouts can be generated without retaining real data.
No locally available real export was identified. These are the accepted input
shapes, with no guarantee of matching a specific Instagram release.

Use a single authorized, locally obtained JSON export per call. Keep it in
ignored data/ or exports/. Point acquisition.load_export(Path(...)) at one
recognized file, a directory tree or a ZIP. Keep recognized files together in
one parent at any depth. The reader ignores unrelated members. A missing
input path raises ExportError. An existing container without recognized files
returns two missing datasets. HTML and renamed individual files are unsupported.

| Filename | UTF-8 JSON root |
| --- | --- |
| followers.json or followers_N.json | Array or object with a relationships_followers array |
| following.json | Object with a relationships_following array |

N is a positive decimal part number with at most nine digits and no leading
zeros. Use lowercase names. Parts start at one. A gap indicates incomplete
input. Mixed numbered and plain follower sets, duplicate paths, multiple
candidate parents and unsupported numeric filename variants are rejected.
Extra unrelated JSON properties are ignored. Conflicting relationship roots,
duplicate object keys, invalid JSON constants and malformed UTF-8 are errors.

Each row requires exactly one object in string_list_data. Its value supplies
the username. Following rows may instead provide title when value is absent.
A nonempty following title must agree with value after normalization. URLs
are never used to infer identity. Optional timestamp is Unix seconds as an
integer or 1-12 ASCII decimal digits within 0..253402300799. Numeric strings
are a parser convenience. Missing time remains unknown. Nulls, booleans,
fractions, negative times and out-of-range times are invalid. No automatic
millisecond conversion is attempted.

### Normalization and validation

export_parser.parse accepts a mapping of recognized basenames to bytes
without touching the filesystem. Account preserves the original accepted
username. The comparison key strips surrounding whitespace and lowercases
1-30 ASCII letters, digits, periods or underscores. Leading, trailing and
consecutive periods are rejected. These are local validation rules. Usernames
may change or be reused. They provide no durable account identity.

The Dataset kind distinguishes followers from following. Within each kind,
visit parts numerically and rows in source order. Keep the first normalized
key and record later duplicates as warnings. Conflicting times also make
the result partial. Return records sorted by normalized key. Each record
retains the source basename, zero-based row index and optional UTC relationship
time. Issues carry a code and file or dataset kind, plus row index if known.
Retain the original private export to investigate rejected and duplicate rows.

| State | Interpretation |
| --- | --- |
| missing | No matching member was supplied |
| malformed | No readable shape or all supplied rows rejected |
| partial | Some usable structure plus a gap, bad part, bad row or conflict |
| empty | Recognized empty array with no detected damage |
| valid | Accepted records without detected damage |

Missing, malformed and partial have incomplete coverage. Empty and valid
have unknown coverage. No supported input proves completeness. In particular,
an omitted final part or date filter can go undetected.

Future agents should inspect each required Dataset separately. Use
validation.require_usable before accessing results. It raises IncompleteDataset
for missing, malformed and partial data even when records are present.
Never interpret these states as zero relationships. Check account scope,
coverage and acquisition times independently before comparing datasets.

Field and JSON ValidationError failures become structured issues during
parsing. Acquisition raises ExportError for I/O, archive damage and limits,
including UnsupportedFormat for ambiguous sets or unsupported compression.
Report only issue codes, positions and safe error messages. Avoid logging
model representations, account labels, local paths or raw input.

### Resource limits

Override acquisition.Limits on load_export only for trusted local inputs.
Defaults cap archive bytes at 128 MiB, each relevant uncompressed file at
8 MiB, aggregate relevant bytes at 16 MiB and traversal at 10,000 entries.
These bounds limit ZIP metadata, decompression and in-memory JSON expansion.
They are input limits, not a process memory ceiling. Scanning signatures
before opening ZIP metadata can conservatively reject payloads containing
many identical signature bytes. Only stored and deflated unencrypted
relationship members are read. No files are extracted. Unused media contents
are not integrity-tested. Absolute, drive, backslash, traversal, empty
component and symlink archive paths are rejected. Use an extracted relationship
folder for large media-heavy archives. Direct in-memory parse callers are
responsible for bounding their own inputs.

### Snapshot version 1

Capture takes a stable user-selected label, an Export and a timezone-aware
acquisition time. Choose a distinct, consistent label per account. The
toolkit cannot verify ownership. Snapshot fields are schema_version,
snapshot_id (UUID4 hex), account_label, acquired_at (UTC ISO 8601),
export and sha256. Export stores source_type (file, directory, zip or
memory), followers and following. Each dataset stores kind, state,
completeness, files, records and warnings. Each record stores account
(username and original), occurred_at, source and index. Provenance omits
private absolute paths. Snapshot acquisition time is independent of the
relationship event time and of the original export generation time.

serialize uses compact, sorted-key UTF-8 JSON. The checksum covers canonical
fields excluding sha256 and detects accidental changes. It provides no
authentication or encryption. The same snapshot produces identical bytes.
New captures receive fresh IDs. deserialize validates version, structure,
normalized records and checksum. The snapshot size limit is 128 MiB to
allow expanded metadata while bounding reads.

From the checkout root, save writes under ignored
snapshots/<SHA-256 of exact UTF-8 label>/<id>.json. It flushes and syncs
a same-directory temporary file, creates the destination via an atomic
hard link and removes the temporary name. Existing targets are never
replaced. Use a local filesystem with hard links such as NTFS. Unsupported
filesystems fail closed. A crash may leave a temporary file. load checks
both the stored label and ID. SnapshotError reports storage, identity and
corruption errors. CompatibilityError identifies unsupported schema versions.
Protect local files with OS access controls. Label hashing isolates namespaces
but the JSON contents remain private plaintext.

### Dataset invariants and snapshot evidence

Each dataset carries immutable row_counts aligned with its ordered files.
A null entry requires a file-level parse failure. Zero records a successfully
parsed empty array. Positive counts include rejected rows and duplicates.
Each parsed row has one outcome at a unique, in-range file and row position.
A conflicting timestamp additionally flags a duplicate. A duplicate alone
is the only non-blocking warning. Unknown issue codes fail validation.
The parser records the evidence and the model checks it on construction,
including dataclass replacement. require_usable repeats the checks.

| State | Required evidence | Completeness | Analysis |
| --- | --- | --- | --- |
| valid | Accepted records, all rows accounted for, no blocking issue | unknown | Allowed with caveat |
| empty | One or more sources, all counts zero, no gaps or issues | unknown | Allowed with caveat |
| missing | No files, counts or records, one missing issue | incomplete | Reject |
| malformed | Every source failed or every supplied row rejected | incomplete | Reject |
| partial | Some parsed structure and blocking damage, excluding malformed cases | incomplete | Reject |

Structural validity does not establish dataset completeness. Future analytical
agents must communicate uncertainty when coverage is unknown. Username changes
and reuse may affect historical comparisons. Acquisition time describes local
capture and cannot establish when the original export represented the account.

The unreleased v1 snapshot format now requires row_counts. Earlier development
payloads lacking evidence are rejected. Re-import from the original private
source when available. Correctly classified incomplete datasets can be saved
and loaded for diagnostics. Snapshot construction, serialization and reading
enforce the same evidence rules as live parsing. A recomputed SHA-256 checksum
cannot override contradictory evidence. Neither consistency checks nor a
checksum prove authenticity if all evidence is fabricated coherently.

Storage contains private plaintext. Atomic snapshot publication requires
filesystem hard-link support. Concurrent attempts at the same destination
allow one successful publication. Unsupported links raise SnapshotError.
Real Instagram export compatibility remains unverified.
