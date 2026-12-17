"""Pure parsing of recognized export members."""

import re

from .exceptions import UnsupportedFormat, ValidationError
from .models import Dataset, Export, Issue, Kind, Relationship, State
from .normalization import normalize_username, timestamp
from .validation import classify, document, part_number, source_kind


def recognized(name: str) -> bool:
    match = source_kind(name)
    if not match and re.fullmatch(
            r"(followers|following)(?:_\d+)?\.json", name, re.I):
        raise UnsupportedFormat("unsupported relationship filename")
    return bool(match)


def _rows(raw: bytes, kind: Kind) -> list:
    data = document(raw)
    key = "relationships_" + kind
    if isinstance(data, dict):
        if "relationships_" + Kind.FOLLOWERS in data and (
                "relationships_" + Kind.FOLLOWING in data):
            raise ValidationError("ambiguous_schema")
        data = data.get(key)
    elif kind == Kind.FOLLOWING:
        raise ValidationError("unsupported_schema")
    if not isinstance(data, list):
        raise ValidationError("unsupported_schema")
    return data


def _record(row: object, kind: Kind, name: str, index: int) -> Relationship:
    if not isinstance(row, dict):
        raise ValidationError("invalid_row")
    fields = row.get("string_list_data")
    if not isinstance(fields, list) or len(fields) != 1 or not isinstance(
            fields[0], dict):
        raise ValidationError("invalid_string_list_data")
    item = fields[0]
    value = item.get("value")
    if kind == Kind.FOLLOWING and "value" not in item:
        value = row.get("title")
    if value is None:
        raise ValidationError("missing_username")
    account = normalize_username(value)
    if kind == Kind.FOLLOWING and row.get("title"):
        if normalize_username(row["title"]).username != account.username:
            raise ValidationError("conflicting_username")
    when = timestamp(item["timestamp"]) if "timestamp" in item else None
    return Relationship(account, when, name, index)


def _dataset(files: dict[str, bytes], kind: Kind) -> Dataset:
    members = (n for n in files if n.startswith(kind))
    names = tuple(sorted(members, key=part_number))
    if not names:
        return Dataset(kind, State.MISSING, (), (), (Issue("missing", kind),))
    if len(names) > 1 and "followers.json" in names:
        raise UnsupportedFormat("mixed follower naming")
    issues = []
    records = {}
    counts = []
    if part_number(names[-1]) > len(names):
        issues.append(Issue("missing_part", kind))
    for name in names:
        try:
            rows = _rows(files[name], kind)
        except ValidationError as error:
            issues.append(Issue(str(error), name))
            counts.append(None)
            continue
        counts.append(len(rows))
        for index, row in enumerate(rows):
            try:
                record = _record(row, kind, name, index)
            except ValidationError as error:
                issues.append(Issue(str(error), name, index))
                continue
            key = record.account.username
            if key in records:
                issues.append(Issue("duplicate", name, index))
                if records[key].occurred_at != record.occurred_at:
                    issues.append(Issue("conflicting_timestamp", name, index))
            else:
                records[key] = record
    ordered = tuple(records[key] for key in sorted(records))
    state = classify(tuple(counts), ordered, tuple(issues))
    return Dataset(kind, state, names, ordered, tuple(issues), tuple(counts))


def parse(files: dict[str, bytes], source_type: str = "memory") -> Export:
    if any(not recognized(name) for name in files):
        raise UnsupportedFormat("unsupported member")
    return Export(source_type, *(_dataset(files, kind) for kind in Kind))
