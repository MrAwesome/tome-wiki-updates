#!/usr/bin/env python3
"""Build disjoint remaining-page batches for a new note-extraction pass."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load_excluded_slugs(paths: list[Path]) -> set[str]:
    excluded: set[str] = set()
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            excluded.update(str(k) for k in data)
        elif isinstance(data, list):
            excluded.update(str(k) for k in data)
        else:
            raise ValueError(f"unsupported manifest shape: {path}")
    return excluded


def build_batches(slugs: list[str], batch_size: int) -> list[list[str]]:
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    return [slugs[i : i + batch_size] for i in range(0, len(slugs), batch_size)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--talents-dir", type=Path, default=Path("talents"))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--exclude-manifest", type=Path, action="append", default=[])
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--spec", type=Path)
    args = parser.parse_args(argv)

    if args.output_dir.exists() and any(args.output_dir.iterdir()):
        print(f"refusing to overwrite non-empty output directory: {args.output_dir}", file=sys.stderr)
        return 1

    excluded = load_excluded_slugs(args.exclude_manifest)
    page_dirs = {
        p.name: p
        for p in args.talents_dir.iterdir()
        if p.is_dir() and (p / "page").is_file()
    }
    existing_notes = {slug for slug, d in page_dirs.items() if (d / "notes").exists()}
    excluded_from_scope = excluded | existing_notes
    remaining = sorted(slug for slug in page_dirs if slug not in excluded_from_scope)
    batches = build_batches(remaining, args.batch_size)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        slug: {"reasons": ["remaining-after-processed-scope"]}
        for slug in remaining
    }
    (args.output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    width = max(2, len(str(len(batches))))
    for index, chunk in enumerate(batches, 1):
        (args.output_dir / f"batch-{index:0{width}d}.txt").write_text(
            "\n".join(chunk) + "\n",
            encoding="utf-8",
        )
    if args.spec and args.spec.is_file():
        (args.output_dir / "SPEC.md").write_bytes(args.spec.read_bytes())

    print(
        f"pages in repo: {len(page_dirs)}; excluded: {len(excluded_from_scope)}; "
        f"remaining: {len(remaining)}; batches: {len(batches)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
