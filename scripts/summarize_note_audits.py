#!/usr/bin/env python3
"""Summarize and reconcile note-extraction audits against batches and sidecars."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_SCRATCH = Path("/tmp/opencode/talent-notes-extraction")


class AuditSummaryError(ValueError):
    pass


def summarize_audits(
    scratch: Path,
    talents_dir: Path = Path("talents"),
) -> dict:
    manifest_path = scratch / "manifest.json"
    manifest_slugs: set[str] | None = None
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise AuditSummaryError("manifest.json is not an object")
        manifest_slugs = set(manifest)

    batch_paths = sorted(scratch.glob("batch-*.txt"))
    audit_paths = sorted(scratch.glob("audit-batch-*.json"))
    if not batch_paths:
        raise AuditSummaryError(f"no batch files found under {scratch}")

    all_batch_slugs: list[str] = []
    rows: list[dict] = []
    total_notes = total_none = total_verify_only = 0
    for batch_path in batch_paths:
        batch = batch_path.stem.removeprefix("batch-")
        slugs = [
            line.strip()
            for line in batch_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if len(slugs) != len(set(slugs)):
            raise AuditSummaryError(f"batch {batch}: duplicate slugs")
        all_batch_slugs.extend(slugs)
        audit_path = scratch / f"audit-batch-{batch}.json"
        if not audit_path.is_file():
            raise AuditSummaryError(f"batch {batch}: missing audit file")
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        if not isinstance(audit, dict) or audit.get("batch") != batch:
            raise AuditSummaryError(f"batch {batch}: audit batch id mismatch")
        pages = audit.get("pages")
        if not isinstance(pages, dict) or set(pages) != set(slugs):
            raise AuditSummaryError(f"batch {batch}: audit page set mismatch")
        notes = none = verify_only = 0
        for slug, rec in pages.items():
            if not isinstance(rec, dict) or rec.get("status") not in ("notes", "none"):
                raise AuditSummaryError(f"batch {batch}: bad record for {slug}")
            if rec["status"] == "notes":
                notes += 1
                if not (talents_dir / slug / "notes").is_file():
                    raise AuditSummaryError(f"batch {batch}: missing notes for {slug}")
            else:
                none += 1
                if (talents_dir / slug / "notes").exists():
                    raise AuditSummaryError(f"batch {batch}: unexpected notes for {slug}")
                if "verify" in str(rec.get("reason", "")).lower():
                    verify_only += 1
        rows.append(
            {
                "batch": batch,
                "notes": notes,
                "none": none,
                "verify_only": verify_only,
                "total": len(slugs),
            }
        )
        total_notes += notes
        total_none += none
        total_verify_only += verify_only

    if len(all_batch_slugs) != len(set(all_batch_slugs)):
        raise AuditSummaryError("duplicate slug across batch files")
    if manifest_slugs is not None and set(all_batch_slugs) != manifest_slugs:
        missing = sorted(manifest_slugs - set(all_batch_slugs))
        extra = sorted(set(all_batch_slugs) - manifest_slugs)
        raise AuditSummaryError(f"batch/manifest mismatch: missing={missing} extra={extra}")
    audit_ids = {p.stem.removeprefix("audit-batch-") for p in audit_paths}
    batch_ids = {str(r["batch"]).zfill(2) for r in rows}
    if audit_ids != batch_ids:
        raise AuditSummaryError(
            f"audit/batch file mismatch: missing_audits={sorted(batch_ids - audit_ids)} "
            f"extra_audits={sorted(audit_ids - batch_ids)}"
        )

    return {
        "batches": rows,
        "notes": total_notes,
        "none": total_none,
        "verify_only": total_verify_only,
        "total": total_notes + total_none,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", type=Path, default=DEFAULT_SCRATCH)
    parser.add_argument("--talents-dir", type=Path, default=Path("talents"))
    args = parser.parse_args(argv)
    try:
        summary = summarize_audits(args.scratch, args.talents_dir)
    except (AuditSummaryError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for row in summary["batches"]:
        print(
            f"batch {row['batch']}: notes={row['notes']} none={row['none']} "
            f"verify_only={row['verify_only']} total={row['total']}"
        )
    print(
        f"TOTAL: notes={summary['notes']} none={summary['none']} "
        f"verify_only={summary['verify_only']} total={summary['total']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
