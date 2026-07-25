# dedupe-scan

A small Python utility for finding duplicate files without deleting anything. It scans a directory, groups files that share both size and SHA-256 content, and prints the bytes that could be reclaimed.

## Why this exists

Download folders and project archives tend to collect the same file under different names. Comparing every pair of files is slow, so this tool checks size first and only hashes files that already match in size.

## Behavior

- Walks the target directory recursively and ignores symlinks.
- Skips files smaller than `--min-bytes`; the default is 1 byte, so empty files are excluded.
- Groups candidates by exact byte size before reading content.
- Streams SHA-256 hashes in 1 MiB chunks, so large files are not loaded into memory.
- Reports every path in a duplicate group and the total reclaimable bytes.
- Uses an optional SQLite cache keyed by path, size, and modification time.
- Is read-only: it never deletes, moves, or rewrites scanned files.
- Returns exit code 2 for a missing directory or negative `--min-bytes`.

## Usage

```sh
python dedupe.py ~/Downloads --min-bytes 4096
```

Text output looks like this:

```text
4194304 bytes each, 2 copies, 4.0 MiB reclaimable
  /home/user/Downloads/report.pdf
  /home/user/Downloads/archive/report.pdf

Total reclaimable: 4.0 MiB
```

Add `--json` for a machine-readable report or `--cache hashes.db` to reuse hashes across runs.

## Edge cases and limits

- Hard links are treated as separate paths, so they can appear in a group.
- Permission errors are printed to stderr and the scan continues.
- Identical content is matched by SHA-256, not by filename or timestamp.
- The cache is an optimization only; deleting it is safe.
- There is no fuzzy matching and no automatic cleanup command.

## Tests

```sh
python -m unittest discover -s tests
```
