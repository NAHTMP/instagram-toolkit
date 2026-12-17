"""Shared JSON and dataset safeguards."""

import json
import re

from .exceptions import IncompleteDataset, ValidationError
from .models import Completeness, Dataset, Issue, Kind, Relationship, State


def _unique(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _reject(token: str) -> None:
    raise ValueError


def document(raw: bytes) -> object:
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique,
                          parse_constant=_reject)
    except (ValueError, RecursionError):
        raise ValidationError("malformed_json") from None


def part_number(name: str) -> int:
    return int(name.split("_")[1].split(".")[0]) if "_" in name else 0


FILE_ERRORS = {"malformed_json", "unsupported_schema", "ambiguous_schema"}
ROW_ERRORS = {
    "invalid_row", "invalid_string_list_data", "missing_username",
    "invalid_username", "conflicting_username", "invalid_timestamp",
}


def classify(counts: tuple[int | None, ...], records: tuple[Relationship, ...],
             issues: tuple[Issue, ...]) -> State:
    if not counts:
        return State.MISSING
    if all(n is None for n in counts) or (not records and any(counts)):
        return State.MALFORMED
    if any(issue.code != "duplicate" for issue in issues):
        return State.PARTIAL
    return State.VALID if records else State.EMPTY


def source_kind(name: str) -> Kind | None:
    if re.fullmatch(r"followers(?:_[1-9][0-9]{0,8})?\.json", name):
        return Kind.FOLLOWERS
    if name == "following.json":
        return Kind.FOLLOWING
    return None


def _sources(data: Dataset) -> dict[str, int | None]:
    names = data.files
    if (len(names) != len(data.row_counts)
            or any(type(n) is not str or source_kind(n) is not data.kind
                   for n in names)
            or len(set(names)) != len(names)
            or (len(names) > 1 and "followers.json" in names)
            or tuple(sorted(names, key=part_number)) != names
            or any(n is not None and (type(n) is not int or n < 0)
                   for n in data.row_counts)):
        raise ValidationError("invalid source evidence")
    return dict(zip(names, data.row_counts))


def _check_rows(data: Dataset, counts: dict[str, int | None]) -> None:
    # Unique in-range positions plus cardinality prove coverage without
    # allocating memory proportional to an untrusted declared count.
    positions = set()
    order = {name: i for i, name in enumerate(counts)}
    previous = ""
    first = (len(order), 0)
    for record in data.records:
        if type(record) is not Relationship:
            raise ValidationError("invalid record")
        record.validate()
        record.account.validate()
        key = record.account.username
        if key <= previous or record.source not in counts:
            raise ValidationError("invalid record order or source")
        previous = key
        first = min(first, (order[record.source], record.index))
        positions.add((record.source, record.index))
    if len(positions) != len(data.records):
        raise ValidationError("reused source position")

    failed = set()
    duplicates = set()
    conflicts = set()
    gap = False
    for issue in data.warnings:
        if type(issue) is not Issue:
            raise ValidationError("invalid issue")
        issue.validate()
        code, name, index = issue.code, issue.source, issue.index
        if code == "missing_part" and name == data.kind and index is None:
            if gap:
                raise ValidationError("duplicate gap")
            gap = True
        elif code in FILE_ERRORS and index is None and name not in failed:
            failed.add(name)
        elif index is not None and name in order:
            pos = (name, index)
            if code == "conflicting_timestamp" and pos not in conflicts:
                conflicts.add(pos)
                continue
            if pos in positions:
                raise ValidationError("overlapping row outcomes")
            if code == "duplicate" and (order[name], index) > first:
                duplicates.add(pos)
            elif code not in ROW_ERRORS:
                raise ValidationError("invalid row issue")
            positions.add(pos)
        else:
            raise ValidationError("invalid diagnostic")
    if (gap != (part_number(data.files[-1]) > len(counts))
            or failed != {name for name, n in counts.items() if n is None}
            or not conflicts <= duplicates
            or len(positions) != sum(n or 0 for n in counts.values())
            or any(i >= (counts[name] or 0) for name, i in positions)):
        raise ValidationError("inconsistent source outcomes")


def validate_dataset(data: Dataset) -> None:
    if (type(data) is not Dataset or type(data.kind) is not Kind
            or type(data.state) is not State
            or any(type(v) is not tuple for v in (
                data.files, data.records, data.warnings, data.row_counts))):
        raise ValidationError("invalid dataset fields")
    counts = _sources(data)
    if not counts:
        if data.records or data.warnings != (Issue("missing", data.kind),):
            raise ValidationError("invalid missing dataset")
    else:
        _check_rows(data, counts)
    state = classify(data.row_counts, data.records, data.warnings)
    expected = (Completeness.UNKNOWN if state in (State.VALID, State.EMPTY)
                else Completeness.INCOMPLETE)
    if data.state is not state or data.completeness is not expected:
        raise ValidationError("state contradicts source evidence")


def require_usable(dataset: Dataset) -> tuple[Relationship, ...]:
    validate_dataset(dataset)
    if dataset.state not in (State.EMPTY, State.VALID):
        raise IncompleteDataset(dataset.state.value)
    return dataset.records
