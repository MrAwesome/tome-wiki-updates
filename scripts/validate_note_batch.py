#!/usr/bin/env python3
"""Mechanically validate one extracted talent-notes batch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_SCRATCH = Path("/tmp/opencode/talent-notes-extraction")


class BatchValidationError(ValueError):
    def __init__(self, batch: str, errors: list[str]):
        self.batch = batch
        self.errors = errors
        super().__init__(f"FAIL batch {batch}\n" + "\n".join(f"- {e}" for e in errors))


def validate_batch(
    batch: str,
    scratch: Path = DEFAULT_SCRATCH,
    talents_dir: Path = Path("talents"),
) -> tuple[int, int]:
    """Validate batch files/audit/sidecars. Return (notes_count, none_count)."""
    nn = batch.zfill(2)
    batch_path = scratch / f"batch-{nn}.txt"
    audit_path = scratch / f"audit-batch-{nn}.json"
    errors: list[str] = []

    if not batch_path.is_file():
        raise BatchValidationError(nn, [f"batch file missing: {batch_path}"])
    if not audit_path.is_file():
        raise BatchValidationError(nn, [f"audit file missing: {audit_path}"])

    slugs = [
        line.strip()
        for line in batch_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(slugs) != len(set(slugs)):
        errors.append("duplicate slug in batch file")

    try:
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise BatchValidationError(nn, [f"audit read/parse failed: {exc}"]) from exc

    if not isinstance(audit, dict):
        raise BatchValidationError(nn, ["audit root is not an object"])
    if audit.get("batch") != nn:
        errors.append(f"audit batch mismatch: {audit.get('batch')!r} != {nn!r}")
    pages = audit.get("pages")
    if not isinstance(pages, dict):
        raise BatchValidationError(nn, errors + ["audit pages is not an object"])
    if set(pages) != set(slugs):
        missing = sorted(set(slugs) - set(pages))
        extra = sorted(set(pages) - set(slugs))
        errors.append(f"audit page set mismatch: missing={missing} extra={extra}")

    notes_count = none_count = 0
    for slug in slugs:
        rec = pages.get(slug)
        if not isinstance(rec, dict):
            errors.append(f"{slug}: audit record is not an object")
            continue
        status = rec.get("status")
        blocks = rec.get("blocks")
        reason = rec.get("reason")
        if status not in ("notes", "none"):
            errors.append(f"{slug}: invalid status {status!r}")
            continue
        if not isinstance(blocks, list) or not all(isinstance(b, str) for b in blocks):
            errors.append(f"{slug}: blocks must be a list of strings")
            continue
        if not isinstance(reason, str) or not reason.strip():
            errors.append(f"{slug}: missing/empty reason")
        notes_path = talents_dir / slug / "notes"
        page_path = talents_dir / slug / "page"
        if not page_path.is_file():
            errors.append(f"{slug}: page missing")
            continue
        page_text = page_path.read_text(encoding="utf-8")
        if status == "none":
            none_count += 1
            if blocks:
                errors.append(f"{slug}: status none but blocks non-empty")
            if notes_path.exists():
                errors.append(f"{slug}: status none but notes exists")
            continue
        notes_count += 1
        if not blocks:
            errors.append(f"{slug}: status notes but blocks empty")
            continue
        if not notes_path.is_file():
            errors.append(f"{slug}: notes file missing")
            continue
        for i, block in enumerate(blocks):
            if not block or block != block.strip():
                errors.append(f"{slug}: block {i} is empty or not outer-trimmed")
            if block not in page_text:
                errors.append(f"{slug}: block {i} is not an exact page substring")
        expected = "\n\n".join(blocks) + "\n"
        actual = notes_path.read_text(encoding="utf-8")
        if actual != expected:
            errors.append(f"{slug}: notes file does not equal joined blocks + newline")

    if errors:
        raise BatchValidationError(nn, errors)
    return notes_count, none_count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", help="batch number, e.g. 01")
    parser.add_argument("--scratch", type=Path, default=DEFAULT_SCRATCH)
    parser.add_argument("--talents-dir", type=Path, default=Path("talents"))
    args = parser.parse_args(argv)
    try:
        notes, none = validate_batch(args.batch, args.scratch, args.talents_dir)
    except BatchValidationError as exc:
        print(exc)
        return 1
    print(f"OK batch {args.batch.zfill(2)}: notes={notes} none={none}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
