"""Safe diagnostics for acquisition and persistence boundaries."""


class ExportError(Exception):
    """Input could not be acquired safely."""


class UnsupportedFormat(ExportError):
    """Unrecognized or ambiguous input."""


class ValidationError(ValueError):
    """Invalid field or document."""


class IncompleteDataset(ValidationError):
    """No usable full set of supplied records."""


class SnapshotError(Exception):
    """Snapshot access or integrity failure."""


class CompatibilityError(SnapshotError):
    """Unsupported snapshot schema."""
