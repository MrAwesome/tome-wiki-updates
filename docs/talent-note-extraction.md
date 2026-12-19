# One-time extraction of wiki-only talent notes

This is a one-time migration of human-added wiki notes from cached talent
`page` files into companion `notes` files next to each page:

```text
talents/<slug>/page      existing wiki page (never edit)
talents/<slug>/notes     new companion file containing extracted notes verbatim
```

The notes are kept verbatim; later normalization is a separate step. Inline
notes are being removed from future wiki iterations, so this extraction is
manual/reviewed rather than a reusable regex extractor. Baseline `page`,
`metadata.json`, and `tometips-*` files must remain byte-identical. Candidate
sidecars are review-only and uncommitted until a human explicitly commits them.

The repo rule in `AGENTS.md` is to preserve wiki-only notes in `notes`, not
`metadata.json`.

## Roles

- **Orchestrator (primary session):** owns batches, dispatches subagents, runs
  mechanical validation, tracks audit results, and reports final counts. It
  does not dump note text into chat.
- **`talent-notes-extractor` subagent:** extracts one assigned batch and writes
  only `talents/<slug>/notes` plus its batch audit JSON under
  `/tmp/opencode/talent-notes-extraction/`.
- **`talent-notes-auditor` subagent:** read-only review of one completed batch.
  It checks coverage, verbatim preservation, false positives, and audit
  consistency. It never edits files.

Agent definitions live in:

- `.opencode/agents/talent-notes-extractor.md`
- `.opencode/agents/talent-notes-auditor.md`

## Scratch inputs

The one-time candidate scan has been seeded under
`/tmp/opencode/talent-notes-extraction/`:

```text
manifest.json          candidate pages and scan reasons (225 pages)
batch-01.txt … batch-12.txt   assigned slugs, one per line
SPEC.md                extraction rules (reference copy)
audit-batch-NN.json    written by extractor, one per batch
```

Do not rebuild the candidate list from the live network. If the seeded batch
files are missing, stop and report the missing input rather than inventing a
list. Batches are disjoint; each batch has 20 pages except the final batch.
Orchestrator may process batches sequentially or keep a few (for example 3–4)
extractor children in flight at once; their write sets do not overlap.

The initial 225-page pass is complete. For the remaining talent pages, generate
a fresh scratch directory rather than overwriting old audit files:

```bash
python3 scripts/build_remaining_note_batches.py \
  --exclude-manifest /tmp/opencode/talent-notes-extraction/manifest.json \
  --spec /tmp/opencode/talent-notes-extraction/SPEC.md \
  --output-dir /tmp/opencode/talent-notes-extraction-remaining
```

The builder excludes every slug in the processed manifest and any page that
already has a `notes` sidecar, writes `manifest.json` with reasons, and creates
disjoint `batch-NN.txt` files. For the current repository that is 1377 pages in
69 batches (68×20 + 17). Keep the old and new scratch directories separate;
the subagent permissions allow writes under both.

## Extraction rules

The extractor agent contains the full rules. Orchestrator should enforce these
points when reviewing prompts/results:

- Extract all human-added note content verbatim in every presentation form:
  heading sections (`== Notes ==` / `=== Notes ===`), bold/italic/plain/odd
  labels (`Note:`, `Notes:`, `NOTE:`, `Note 1:`, `Warning:`, `Editors note:`,
  `''Note: ...''`, `'''Note''':`, `'''Notes:'''`, `'''Warning''':`,
  `'''''Warning''':`, inline labels after engine sentences), parenthetical
  notes, label-less standalone italic annotations, lifecycle/history notices
  outside the box, outside footnotes/tables/images/appendix bullets, field
  notes such as `|avail=Note that ...`, HTML comments/`{{verify}}` tags, and
  clearly wiki-only inside-`desc` appendices (`Living_mucus`, `Trap_mastery`,
  `Drain`).
- Do not extract engine description text already present in `tometips-*`, even
  when it contains `Note`/`Warning`. Known engine-origin examples: `Cauterize`,
  `Dream_prison`, `Jumpgate`, `Lightning_speed`, `Lucid_dreamer`,
  `Spell_feedback`, `Step_up`, `Telekinetic_grasp`, `Unarmed_mastery`.
- Do not extract lore-note references, category links, category-only
  `<noinclude>` wrappers, field syntax, lone `:`, or pointer-only sentences
  such as `Reabsorb`'s `(See notes below...)`.
- For notes inside `<noinclude>...</noinclude>`, extract only the inner note
  text, not the wrapper/categories. For whole custom descriptions, extract only
  actual warning/note blocks.
- Compare standalone italic fragments in `desc` against `tometips-*`. Extract
  human condition annotations absent from the engine baseline, including short
  italic clauses placed before an engine sentence on the same line.
- Do not create a `notes` sidecar whose only content is `{{verify}}`. Record the
  page as `none` with a verify-only reason and leave the marker in `page`;
  generic cleanup of `{{verify}}` instances is tracked in `TODO.md`.
- Sidecar format: plain UTF-8, blocks in original page order, each block an
  exact substring of `page` after trimming only outer whitespace, multiple
  blocks joined by `\n\n`, one final `\n`. No `notes` file for pages with no
  human notes.

## Dispatch extractor batches

Use one `subagent` call per batch. The extractor runs with fresh context in the
background and returns a session ID; do not wait by polling. Wait for the idle
notification, then read its short summary/audit path. Keep note text out of the
primary session context. In the prompts below, replace `<SCRATCH>` with the
active scratch directory (`/tmp/opencode/talent-notes-extraction-remaining` for
the remaining pass).

Prompt template for batch `NN`:

```text
Use the talent-notes-extractor subagent for batch NN.

Read `<SCRATCH>/batch-NN.txt` and process exactly
the listed slugs under `/home/glenn/code/tome-wiki-updates/talents/`.
Follow `docs/talent-note-extraction.md` and the extractor instructions.

For each slug, read `page` (and `metadata.json` only if needed, plus
`tometips-*` when present as the engine baseline), extract human-added wiki
notes verbatim into `talents/<slug>/notes` only when present, and write
`<SCRATCH>/audit-batch-NN.json` with an entry for every assigned slug
(status `notes` or `none`, exact blocks, short reason). Verify-only
`{{verify}}` pages must be `none` with no sidecar.

Never edit `page`, `metadata.json`, or `tometips-*`; do not commit. Reply only
with batch id, notes/none counts, conflicts, and audit path. Do not echo note
text.
```

For follow-up corrections, continue the same child session with its returned
session ID when available; otherwise launch the extractor for that batch again
with the audit issues included.

## Mechanical validation

After each extractor batch goes idle, run the reusable validator from the
repository root before dispatching the auditor. Replace `NN` with the batch
number and pass the active scratch directory:

```bash
python3 scripts/validate_note_batch.py NN --scratch /tmp/opencode/talent-notes-extraction-remaining
```

The script enforces the checks below. The original inline validator, kept for
reference, performs the same checks; replace `NN` with the batch number:

```bash
python3 - "NN" <<'PY'
from pathlib import Path
import json
import sys

nn = sys.argv[1]
scratch = Path("/tmp/opencode/talent-notes-extraction")
root = Path("talents")
batch_path = scratch / f"batch-{nn}.txt"
audit_path = scratch / f"audit-batch-{nn}.json"
errors = []

slugs = [line.strip() for line in batch_path.read_text(encoding="utf-8").splitlines() if line.strip()]
if len(slugs) != len(set(slugs)):
    errors.append("duplicate slug in batch file")

try:
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
except Exception as exc:
    raise SystemExit(f"audit read/parse failed: {exc}")

if audit.get("batch") != nn:
    errors.append(f"audit batch mismatch: {audit.get('batch')!r} != {nn!r}")
pages = audit.get("pages")
if not isinstance(pages, dict):
    raise SystemExit("audit pages is not an object")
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
    notes_path = root / slug / "notes"
    page_path = root / slug / "page"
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
    print(f"FAIL batch {nn}")
    for err in errors:
        print(f"- {err}")
    raise SystemExit(1)
print(f"OK batch {nn}: notes={notes_count} none={none_count}")
PY
```

Do not proceed past a mechanical failure. Send the exact validation errors back to
the extractor child and revalidate.

## Audit subagent

After mechanical validation passes, dispatch one read-only auditor for the
batch:

```text
Use the talent-notes-auditor subagent for batch NN.

Read `<SCRATCH>/batch-NN.txt`, its audit at
`<SCRATCH>/audit-batch-NN.json`, and the assigned
`talents/<slug>/page`, `metadata.json` if needed, `tometips-*` when present,
and `talents/<slug>/notes` when present.

Follow `docs/talent-note-extraction.md`. Verify every assigned page is covered,
notes are verbatim and complete, all presentation forms are considered, engine
originals and non-note references were not extracted, verify-only `{{verify}}`
pages are `none` with no sidecar, sidecar/audit contents match, and no existing
page/metadata files were changed. Return only the JSON report required by your
instructions; do not edit anything.
```

Read only the auditor's compact JSON report. If `status` is `needs_changes`,
send its issues to the extractor session, rerun mechanical validation, and
re-audit that batch. If the auditor returns a false positive or ambiguous case,
record the judgment in the orchestrator's summary and flag it for human review
rather than silently dropping it.

## Removing extracted note text from pages

Run this phase only after all extraction batches pass mechanical validation
and audit. Validation and audit require the note blocks to still be present in
`page`. Use a deterministic script rather than ad hoc edits:

```bash
# Preview changes
python3 scripts/strip_extracted_notes.py --scratch /tmp/opencode/talent-notes-extraction-remaining
# Apply after reviewing the summary
python3 scripts/strip_extracted_notes.py --scratch /tmp/opencode/talent-notes-extraction-remaining --write
```

The script reads the scratch audits, verifies each `notes` file matches its
audit blocks and each block is an exact page substring, rejects verify-only
sidecars, removes note blocks with only local whitespace/wrapper/field-line
cleanup, and asserts no extracted block remains. It fails closed if run again
after cleanup or if a block is missing. Never edit `metadata.json` or
`tometips-*`, and do not rewrite sidecar contents. Reconcile audits with:

```bash
python3 scripts/summarize_note_audits.py --scratch /tmp/opencode/talent-notes-extraction-remaining
```

## Final repository check

During extraction (before page cleanup), the expected check is:

```bash
git status --short -- talents
git diff --name-only -- talents
git ls-files --others --exclude-standard -- talents | grep -v '/notes$' || true
find talents -mindepth 2 -maxdepth 2 -name notes | sort | wc -l
```

Expected at that stage:

- `git diff --name-only -- talents` is empty (no existing page/metadata/tometips
  bytes changed yet).
- Every untracked talent file is a `talents/<slug>/notes` sidecar; no other
  unexpected files exist.
- The count of `notes` files reconciles with the extractor/auditor summary and
  no `notes` sidecar exists for a `none` page (including verify-only pages).

After the intentional page-cleanup phase, expected state is:

- Every changed file under `talents/` is a `talents/<slug>/page` that has a
  matching `notes` sidecar; `metadata.json` and `tometips-*` diffs are empty.
- The page diff count matches the notes sidecar count for the cleaned pass, and
  all extracted note blocks are gone from `page`.
- Existing staged work from earlier passes is preserved; never mix scratch
  roots or overlap batches.
- No commit, publish, or wiki edit is performed unless the human explicitly
  asks.

Report to the human: total pages assigned, notes pages vs none pages (separate
verify-only skipped pages if any), audit statuses, any conflicts/ambiguous
flags, and the final `notes` file count. Keep the full note text out of chat;
point to the sidecars and audit files instead. Do not normalize, merge, or
rewrite the extracted notes.
