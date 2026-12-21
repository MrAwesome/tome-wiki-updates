#!/usr/bin/env python3
"""Deterministically remove extracted note blocks from talent page files."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

DEFAULT_SCRATCH = Path("/tmp/opencode/talent-notes-extraction-remaining")
DEFAULT_TALENTS_DIR = Path("talents")
FIELD_PREFIX_RE = re.compile(r"^\|[^=]+=\s*$")


class NoteStripError(ValueError):
    pass


def _remove_interval(text: str, start: int, end: int) -> str:
    # Remove an enclosing <noinclude> wrapper when it contains only this block.
    before = text[:start]
    after = text[end:]
    wrapper_before = re.search(r"<noinclude>\s*$", before)
    wrapper_after = re.match(r"\s*</noinclude>", after)
    if wrapper_before and wrapper_after:
        start = wrapper_before.start()
        end += wrapper_after.end()

    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end < 0:
        line_end = len(text)

    # Whole-line block: remove its line(s), trimming one seam blank line.
    if start == line_start and end == line_end:
        prefix = text[:line_start]
        remove_end = line_end + 1 if line_end < len(text) else line_end
        suffix = text[remove_end:]
        if prefix == "" and suffix.startswith("\n"):
            suffix = suffix[1:]
        elif prefix.endswith("\n\n") and suffix.startswith("\n"):
            suffix = suffix[1:]
        elif suffix == "" and prefix.endswith("\n\n"):
            prefix = prefix[:-1]
        return prefix + suffix

    line = text[line_start:line_end]
    start_rel = start - line_start
    end_rel = end - line_start
    # Field-only line such as |avail=NOTE: remove the empty field parameter.
    if line[end_rel:].strip() == "" and FIELD_PREFIX_RE.match(line[:start_rel]):
        prefix = text[:line_start]
        remove_end = line_end + 1 if line_end < len(text) else line_end
        suffix = text[remove_end:]
        if prefix.endswith("\n\n") and suffix.startswith("\n"):
            suffix = suffix[1:]
        elif suffix == "" and prefix.endswith("\n\n"):
            prefix = prefix[:-1]
        return prefix + suffix

    # Inline or partial-line block: remove only local leftover whitespace.
    before = text[:start]
    after = text[end:]
    if before and before[-1] in " \t":
        if after and after[0] in " \t":
            before = before[:-1]
        elif after == "" or after[0] == "\n" or after[0] in ".,;:!?)]}":
            before = before.rstrip(" \t")
    elif (before == "" or before.endswith("\n")) and after and after[0] in " \t":
        after = after.lstrip(" \t")
    return before + after


def _occurrence_weight(page_text: str, start: int) -> int:
    """Prefer occurrences in description/non-field text when duplicates exist."""
    line_start = page_text.rfind("\n", 0, start) + 1
    prefix = page_text[line_start:start].lstrip(" \t")
    if prefix.startswith("|") and "=" in prefix:
        field_name = prefix[1:].split("=", 1)[0].strip().lower()
        if field_name != "desc":
            return 0
    return 1


def find_note_intervals(page_text: str, blocks: list[str]) -> list[tuple[int, int]]:
    if not blocks:
        raise NoteStripError("blocks must be non-empty")
    all_candidates: list[list[tuple[int, int, int]]] = []
    for block in blocks:
        if not block or block != block.strip():
            raise NoteStripError("block is empty or not outer-trimmed")
        candidates: list[tuple[int, int, int]] = []
        cursor = 0
        while True:
            index = page_text.find(block, cursor)
            if index < 0:
                break
            candidates.append(
                (index, index + len(block), _occurrence_weight(page_text, index))
            )
            cursor = index + 1
        if not candidates:
            raise NoteStripError("extracted block is not a page substring")
        all_candidates.append(candidates)

    # DP over ordered, non-overlapping occurrence assignments. Prefer non-field
    # occurrences; reject tied best assignments rather than guessing.
    dp: list[list[tuple[int, int, int | None]]] = []
    for i, candidates in enumerate(all_candidates):
        row: list[tuple[int, int, int | None]] = []
        for j, (start, end, weight) in enumerate(candidates):
            if i == 0:
                row.append((weight, 1, None))
                continue
            best_score: int | None = None
            ways = 0
            best_prev: int | None = None
            for k, prev_start, prev_end, prev_weight in [
                (k, c[0], c[1], dp[i - 1][k][0]) for k, c in enumerate(all_candidates[i - 1])
                if dp[i - 1][k][1] > 0
            ]:
                if prev_end > start:
                    continue
                score = prev_weight + weight
                prev_ways = dp[i - 1][k][1]
                if best_score is None or score > best_score:
                    best_score = score
                    ways = prev_ways
                    best_prev = k
                elif score == best_score:
                    ways = min(2, ways + prev_ways)
            if best_score is None:
                row.append((0, 0, None))
            else:
                row.append((best_score, ways, best_prev))
        dp.append(row)

    last_row = dp[-1]
    best_score = max((score for score, ways, _ in last_row if ways > 0), default=None)
    if best_score is None:
        raise NoteStripError("no ordered non-overlapping occurrence mapping for blocks")
    winners = [j for j, (score, ways, _) in enumerate(last_row) if ways > 0 and score == best_score]
    total_ways = sum(dp[-1][j][1] for j in winners)
    if total_ways != 1:
        raise NoteStripError("ambiguous note block mapping (multiple valid occurrence assignments)")

    intervals: list[tuple[int, int]] = []
    j = winners[0]
    for i in range(len(blocks) - 1, -1, -1):
        start, end, _ = all_candidates[i][j]
        intervals.append((start, end))
        j = dp[i][j][2]
    intervals.reverse()
    return intervals


def strip_page(page_text: str, blocks: list[str]) -> tuple[str, int]:
    intervals = find_note_intervals(page_text, blocks)
    result = page_text
    for start, end in reversed(intervals):
        result = _remove_interval(result, start, end)
    selected_counts = Counter(page_text[start:end] for start, end in intervals)
    for block, selected in selected_counts.items():
        removed = page_text.count(block) - result.count(block)
        if removed < selected:
            raise NoteStripError("selected extracted block occurrence remains after strip")
    if not result.strip():
        raise NoteStripError("strip would leave an empty page")
    if page_text.endswith("\n") and not result.endswith("\n"):
        raise NoteStripError("strip lost final newline")
    if result.count("\n\n\n") > page_text.count("\n\n\n"):
        raise NoteStripError("strip increased consecutive blank lines")
    return result, len(intervals)


def load_audit_records(scratch: Path, batch: str | None) -> dict[str, dict]:
    if batch:
        paths = [scratch / f"audit-batch-{batch.zfill(2)}.json"]
    else:
        paths = sorted(scratch.glob("audit-batch-*.json"))
    if not paths:
        raise NoteStripError(f"no audit files found under {scratch}")
    records: dict[str, dict] = {}
    for path in paths:
        if not path.is_file():
            raise NoteStripError(f"audit file missing: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        pages = data.get("pages")
        if not isinstance(pages, dict):
            raise NoteStripError(f"{path.name}: pages is not an object")
        for slug, rec in pages.items():
            if slug in records:
                raise NoteStripError(f"{slug}: duplicate page across audit files")
            if not isinstance(rec, dict):
                raise NoteStripError(f"{slug}: audit record is not an object")
            records[slug] = rec
    return records


def strip_batch_notes(
    scratch: Path,
    talents_dir: Path,
    batch: str | None = None,
    write: bool = False,
) -> tuple[int, int]:
    records = load_audit_records(scratch, batch)
    changed_pages = removed_blocks = 0
    for slug, rec in sorted(records.items()):
        status = rec.get("status")
        if status == "none":
            continue
        if status != "notes":
            raise NoteStripError(f"{slug}: invalid audit status {status!r}")
        blocks = rec.get("blocks")
        if not isinstance(blocks, list) or not all(isinstance(b, str) for b in blocks):
            raise NoteStripError(f"{slug}: blocks must be a list of strings")
        notes_path = talents_dir / slug / "notes"
        page_path = talents_dir / slug / "page"
        if not notes_path.is_file():
            raise NoteStripError(f"{slug}: notes file missing")
        if not page_path.is_file():
            raise NoteStripError(f"{slug}: page missing")
        notes_text = notes_path.read_text(encoding="utf-8")
        if notes_text.strip() == "{{verify}}":
            raise NoteStripError(f"{slug}: verify-only sidecar must be reverted, not stripped")
        expected = "\n\n".join(blocks) + "\n"
        if notes_text != expected:
            raise NoteStripError(f"{slug}: notes file does not match audit blocks")
        original = page_path.read_bytes().decode("utf-8")
        for block in blocks:
            if block not in original:
                raise NoteStripError(f"{slug}: extracted block is not a page substring")
        try:
            updated, count = strip_page(original, blocks)
        except NoteStripError as exc:
            raise NoteStripError(f"{slug}: {exc}") from exc
        if updated != original:
            if write:
                page_path.write_bytes(updated.encode("utf-8"))
            changed_pages += 1
            removed_blocks += count
    return changed_pages, removed_blocks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", type=Path, default=DEFAULT_SCRATCH)
    parser.add_argument("--talents-dir", type=Path, default=DEFAULT_TALENTS_DIR)
    parser.add_argument("--batch", help="limit to one batch number")
    parser.add_argument("--write", action="store_true", help="write page changes")
    args = parser.parse_args(argv)
    try:
        pages, blocks = strip_batch_notes(
            args.scratch, args.talents_dir, args.batch, args.write
        )
    except (NoteStripError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    mode = "applied" if args.write else "dry run; pass --write to apply"
    print(f"pages changed: {pages}; blocks removed: {blocks} ({mode})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
