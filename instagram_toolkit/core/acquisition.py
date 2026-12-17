"""Bounded local reads. Never extract archive members."""

import os
import stat
from struct import error as StructError
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePath, PurePosixPath
from typing import BinaryIO

from .exceptions import ExportError, UnsupportedFormat
from .export_parser import parse, recognized
from .models import Export


@dataclass(frozen=True)
class Limits:
    archive: int = 128 << 20
    member: int = 8 << 20
    total: int = 16 << 20
    entries: int = 10000

    def __post_init__(self) -> None:
        if any(type(n) is not int or n <= 0 for n in vars(self).values()):
            raise ValueError("positive integer limits required")


def _read(
    stream: BinaryIO, size: int, remaining: int, limits: Limits
) -> bytes:
    cap = min(remaining, limits.member)
    if size > cap:
        raise ExportError("input exceeds byte limit")
    data = stream.read(size + 1)
    if len(data) != size:
        raise ExportError("size mismatch")
    return data


def _check(path: PurePath, parents: set, files: dict) -> None:
    parents.add(path.parent)
    if len(parents) > 1 or path.name in files:
        raise UnsupportedFormat("ambiguous export members")


def _archive(stream: BinaryIO, limits: Limits) -> dict[str, bytes]:
    # Bound central-directory object allocation before constructing ZipFile.
    count = size = 0
    tail = b""
    while chunk := stream.read(65536):
        size += len(chunk)
        block = tail + chunk
        count += block.count(b"PK\x01\x02")
        tail = block[-3:]
        if size > limits.archive or count > limits.entries:
            raise ExportError("archive limit exceeded")
    stream.seek(0)
    files = {}
    parents = set()
    remaining = limits.total
    with zipfile.ZipFile(stream) as archive:
        for info in archive.infolist():
            raw = info.orig_filename
            if (any(c in raw for c in "\\\x00:")
                    or any(p in ("", ".", "..") or p.endswith((" ", "."))
                           for p in raw.removesuffix("/").split("/"))
                    or stat.S_ISLNK(info.external_attr >> 16)):
                raise ExportError("unsafe archive member")
            path = PurePosixPath(raw)
            if info.is_dir() or not recognized(path.name):
                continue
            _check(path, parents, files)
            if info.flag_bits & 1 or info.compress_type not in (
                    zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise UnsupportedFormat("encrypted or unsupported member")
            with archive.open(info) as member:
                data = _read(member, info.file_size, remaining, limits)
            remaining -= len(data)
            files[path.name] = data
    return files


def _directory(root: Path, limits: Limits) -> dict[str, bytes]:
    files = {}
    parents = set()
    remaining = limits.total
    pending = [root]
    count = 0
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                count += 1
                if count > limits.entries:
                    raise ExportError("directory entry limit exceeded")
                path = Path(entry.path)
                if path.is_symlink() or path.is_junction():
                    raise ExportError("linked input")
                if entry.is_dir():
                    pending.append(path)
                elif recognized(path.name):
                    _check(path, parents, files)
                    if not entry.is_file():
                        raise ExportError("nonregular input")
                    with path.open("rb") as stream:
                        data = _read(stream, entry.stat().st_size,
                                     remaining, limits)
                    remaining -= len(data)
                    files[path.name] = data
    return files


def load_export(path: Path, limits: Limits = Limits()) -> Export:
    try:
        if path.is_symlink() or path.is_junction():
            raise ExportError("linked input")
        if path.is_dir():
            return parse(_directory(path, limits), "directory")
        if not path.is_file():
            raise ExportError("missing or nonregular input")
        with path.open("rb") as stream:
            if path.suffix.lower() == ".zip":
                return parse(_archive(stream, limits), "zip")
            if recognized(path.name):
                data = _read(stream, path.stat().st_size, limits.total, limits)
                return parse({path.name: data}, "file")
        raise UnsupportedFormat("unsupported filename")
    except (OSError, zipfile.BadZipFile, NotImplementedError, EOFError,
            StructError, zlib.error, ValueError, OverflowError):
        raise ExportError("unreadable input or damaged archive") from None
