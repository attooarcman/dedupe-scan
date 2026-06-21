'''Core scanning helpers for duplicate file detection.'''

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Optional

CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class FileRecord:
    path: Path
    size: int
    mtime_ns: int


def iter_files(
    root: Path,
    min_bytes: int = 0,
    on_error: Optional[Callable[[Path, OSError], None]] = None,
) -> Iterator[FileRecord]:
    '''Yield regular files under root, skipping symlinks and small files.'''
    for path in sorted(root.rglob('*')):
        try:
            if path.is_symlink() or not path.is_file():
                continue
            stat = path.stat()
        except OSError as exc:
            if on_error is not None:
                on_error(path, exc)
            continue
        if stat.st_size < min_bytes:
            continue
        yield FileRecord(path=path, size=stat.st_size, mtime_ns=stat.st_mtime_ns)


def file_digest(path: Path, chunk_size: int = CHUNK_SIZE) -> str:
    '''Return the hex SHA-256 digest of a file, reading it in chunks.'''
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()
