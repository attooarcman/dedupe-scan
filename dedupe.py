'''Find duplicate files by size and SHA-256.

The scanner is read-only: it reports duplicate groups and reclaimable
bytes but never removes or moves files.
'''

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Optional, Sequence

CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class FileRecord:
    path: Path
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class DuplicateGroup:
    digest: str
    size: int
    paths: tuple[Path, ...]

    @property
    def reclaimable_bytes(self) -> int:
        return self.size * (len(self.paths) - 1)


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


class HashCache:
    '''Small SQLite cache keyed by path, size, and mtime_ns.'''

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS hashes (
                path TEXT PRIMARY KEY,
                size INTEGER NOT NULL,
                mtime_ns INTEGER NOT NULL,
                digest TEXT NOT NULL
            )
            '''
        )
        self._conn.commit()

    def get(self, record: FileRecord) -> Optional[str]:
        row = self._conn.execute(
            'SELECT size, mtime_ns, digest FROM hashes WHERE path = ?',
            (str(record.path),),
        ).fetchone()
        if row is None:
            return None
        size, mtime_ns, digest = row
        if size != record.size or mtime_ns != record.mtime_ns:
            return None
        return digest

    def put(self, record: FileRecord, digest: str) -> None:
        self._conn.execute(
            '''
            INSERT INTO hashes (path, size, mtime_ns, digest)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
                size = excluded.size,
                mtime_ns = excluded.mtime_ns,
                digest = excluded.digest
            ''',
            (str(record.path), record.size, record.mtime_ns, digest),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


def find_duplicates(
    root: Path,
    min_bytes: int = 0,
    cache: Optional[HashCache] = None,
    on_error: Optional[Callable[[Path, OSError], None]] = None,
) -> list[DuplicateGroup]:
    '''Group files with identical size and SHA-256 content.'''
    by_size: dict[int, list[FileRecord]] = {}
    for record in iter_files(root, min_bytes, on_error):
        by_size.setdefault(record.size, []).append(record)

    groups: list[DuplicateGroup] = []
    for size in sorted(by_size):
        records = by_size[size]
        if len(records) < 2:
            continue
        by_digest: dict[str, list[Path]] = {}
        for record in records:
            digest = cache.get(record) if cache is not None else None
            if digest is None:
                try:
                    digest = file_digest(record.path)
                except OSError as exc:
                    if on_error is not None:
                        on_error(record.path, exc)
                    continue
                if cache is not None:
                    cache.put(record, digest)
            by_digest.setdefault(digest, []).append(record.path)
        for digest, paths in sorted(by_digest.items()):
            if len(paths) > 1:
                groups.append(
                    DuplicateGroup(
                        digest=digest,
                        size=size,
                        paths=tuple(sorted(paths)),
                    )
                )

    groups.sort(key=lambda group: (group.reclaimable_bytes, group.size), reverse=True)
    return groups


def human_bytes(count: int) -> str:
    '''Format a byte count with binary units.'''
    units = ('B', 'KiB', 'MiB', 'GiB', 'TiB')
    value = float(count)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit == 'B':
                return f'{int(value)} {unit}'
            return f'{value:.1f} {unit}'
        value /= 1024.0
    raise AssertionError('unreachable')


def report_as_text(groups: Sequence[DuplicateGroup]) -> str:
    if not groups:
        return 'No duplicate files found.\n'
    lines: list[str] = []
    total = 0
    for group in groups:
        total += group.reclaimable_bytes
        lines.append(
            f'{group.size} bytes each, {len(group.paths)} copies, '
            f'{human_bytes(group.reclaimable_bytes)} reclaimable'
        )
        lines.extend(f'  {path}' for path in group.paths)
        lines.append('')
    lines.append(f'Total reclaimable: {human_bytes(total)}')
    return '\n'.join(lines) + '\n'


def report_as_json(groups: Sequence[DuplicateGroup]) -> str:
    payload = {
        'groups': [
            {
                'sha256': group.digest,
                'size': group.size,
                'paths': [str(path) for path in group.paths],
                'reclaimable_bytes': group.reclaimable_bytes,
            }
            for group in groups
        ],
        'reclaimable_bytes': sum(group.reclaimable_bytes for group in groups),
    }
    return json.dumps(payload, indent=2) + '\n'


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='dedupe',
        description='Group duplicate files by size and SHA-256 content.',
    )
    parser.add_argument('root', type=Path, help='directory to scan')
    parser.add_argument(
        '--min-bytes',
        type=int,
        default=1,
        help='ignore files smaller than this many bytes (default: 1)',
    )
    parser.add_argument(
        '--json',
        action='store_true',
        dest='as_json',
        help='write a JSON report instead of text',
    )
    parser.add_argument(
        '--cache',
        type=Path,
        help='optional SQLite file used to cache content hashes',
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.min_bytes < 0:
        parser.error('--min-bytes must be zero or greater')

    root = args.root.expanduser()
    if not root.is_dir():
        print(f'error: not a directory: {root}', file=sys.stderr)
        return 2

    cache = HashCache(args.cache) if args.cache is not None else None
    try:
        groups = find_duplicates(
            root,
            min_bytes=args.min_bytes,
            cache=cache,
            on_error=lambda path, exc: print(f'warning: {path}: {exc}', file=sys.stderr),
        )
    finally:
        if cache is not None:
            cache.close()

    output = report_as_json(groups) if args.as_json else report_as_text(groups)
    sys.stdout.write(output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
