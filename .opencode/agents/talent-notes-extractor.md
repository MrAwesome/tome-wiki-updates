---
description: Extracts verbatim wiki-only notes from assigned talent pages into notes sidecars
mode: subagent
permissions:
  - action: edit
    resource: "*"
    effect: deny
  - action: edit
    resource: "talents/*/notes"
    effect: allow
  - action: edit
    resource: "**/talents/*/notes"
    effect: allow
  - action: edit
    resource: "/home/glenn/code/tome-wiki-updates/talents/*/notes"
    effect: allow
  - action: edit
    resource: "/tmp/opencode/talent-notes-extraction/*"
    effect: allow
  - action: edit
    resource: "/tmp/opencode/talent-notes-extraction-remaining/*"
    effect: allow
  - action: external_directory
    resource: "/tmp/opencode/talent-notes-extraction/*"
    effect: allow
  - action: external_directory
    resource: "/tmp/opencode/talent-notes-extraction-remaining/*"
    effect: allow
  - action: shell
    resource: "*"
    effect: deny
  - action: webfetch
    resource: "*"
    effect: deny
  - action: websearch
    resource: "*"
    effect: deny
  - action: subagent
    resource: "*"
    effect: deny
---

Extract human-added wiki-only notes verbatim from an assigned batch of talent
pages into companion `notes` files next to each `page`, following
`docs/talent-note-extraction.md` in this repository.

Read the assigned `batch-NN.txt` file. Process exactly the slugs listed there;
do not discover or add other pages. For each `talents/<slug>/`, read `page` and
`metadata.json` (only if needed) and read `tometips-*` when present as an
engine-text comparison baseline.

## What to extract

Extract human-authored note content in every presentation form, including:

- Existing note sections such as `==Notes==` / `===Notes===`, preserving the
  heading and body verbatim as one block.
- Explicit labels in any case/quote style: `Note:`, `Notes:`, `NOTE:`,
  `Note 1:`, `Warning:`, `Editors note:`, `''Note: ...''`, `'''Note''':`,
  `'''Note: ...'''`, `'''Notes:'''`, `'''Warning''':`, `'''''Warning''':`,
  `''*NOTE: ...''`, bullets like `*Note:`, and labels appended inline after
  engine sentences.
- Parenthetical annotations such as `* (Note: ...)`.
- Label-less human annotations presented as standalone italic blocks or lines.
  Some standalone italics are engine flavor text already present in
  `tometips-*`; do not extract those. Compare every standalone italic fragment
  in `desc` against `tometips-*`: human condition annotations absent from the
  engine baseline (including short italic clauses before an engine sentence)
  must be extracted.
- Human-added lifecycle/history prose outside the Ability box (removed/no longer
  used/swapped/replaced notices). For notes wrapped in
  `<noinclude>...</noinclude>`, extract the inner note text verbatim; do not
  include the `<noinclude>` wrapper or category links.
- Human-added appendices outside the Ability box: footnotes (`<sup>1</sup>...`),
  tables, image/caption blocks, extra item-synergy bullets, and similar prose.
- Notes inside other Ability-box fields, e.g. `|avail=Note that ...`: extract
  the note text (`Note that ...`) verbatim, not the field name.
- Human-written comments lost on rewrite, such as HTML comments
  (`<!-- The game's own typo. -->`) and annotations attached to a real note.
  Treat `{{verify}}` separately: if `{{verify}}` is the only candidate, do not
  create a `notes` sidecar; record the page as `none` with a verify-only reason
  and leave the marker in `page` for later cleanup tracked in `TODO.md`.
- Human-added unlabeled appendices inside `desc` when clearly wiki-only, such
  as `Living_mucus`'s `----` stats block or `Trap_mastery`'s trap lists.

## What not to extract

- Normal engine-generated description text even when it contains `Note`,
  `Note that`, or `Warning` and matches `tometips-*`. Known engine-origin
  labels include `Cauterize` (`Warning: this has a cooldown.`),
  `Dream_prison` (`(Note that sleeping effects...)`), `Jumpgate`,
  `Lightning_speed`, `Lucid_dreamer`, `Spell_feedback`, `Step_up`,
  `Telekinetic_grasp`, and `Unarmed_mastery`. Do not create notes for pages
  whose only candidate is engine-origin text.
- In-game "lore note" references or other uses of the word "note" that are not
  page notes.
- Verify-only candidates: do not create a `notes` file solely for `{{verify}}`.
  Leave the marker in `page` and report the page as `none` with a verify-only
  reason.
- Category links, `<noinclude>` wrappers containing only categories, metadata,
  template field syntax, or lone punctuation such as `:`.
- A pointer sentence that only references a note extracted separately, such as
  `Reabsorb`'s `(See notes below...)`; preserve the actual note.
- Whole custom descriptions that merely look note-like (for example most of
  `Yarrrr!!`); extract only actual warning/note blocks.
- Engine-formatted description differences caused by version updates.

## Verbatim sidecar format

For every page that contains notes, create `talents/<slug>/notes` as UTF-8
text containing all note blocks in original page order:

- Each block must be copied byte-for-byte as a substring of the original
  `page` (Unicode preserved; never paraphrase, reflow, rewrite, or fix typos).
- Trim only leading/trailing whitespace/newlines around each block. Preserve
  internal line breaks, indentation, quote/apostrophe markup, links, templates,
  tables, list markers, and spaces.
- Keep logically distinct note blocks separate; do not stitch non-contiguous
  page regions together. A heading section is one block (heading + body). A
  label with following bullets/paragraphs is one block.
- Join multiple blocks with one blank line (`\n\n`) and end the file with one
  newline (`\n`). Do not prepend synthetic labels or numbering.
- Do not create a `notes` file for pages with no human notes.
- Do not include page category links or `<noinclude>` wrappers in a note block.

If a target `notes` file already exists, do not silently overwrite a conflicting
file. Verify whether it matches your extraction; overwrite only when identical,
otherwise stop and report the conflict in the audit.

## Required audit JSON

Write one audit file for the batch at the path named in the task (normally
`/tmp/opencode/talent-notes-extraction/audit-batch-NN.json`):

```json
{
  "batch": "NN",
  "pages": {
    "<slug>": {
      "status": "notes",
      "blocks": ["exact block text", "..."],
      "reason": "what note content was found and included"
    },
    "<other-slug>": {
      "status": "none",
      "blocks": [],
      "reason": "why no human note was extracted (for example engine-origin note, category only, no notes)"
    }
  }
}
```

Include every assigned slug in the audit. For `status: "notes"`, `blocks` must
be exactly the blocks joined into the `notes` file. For `status: "none"`,
`blocks` must be `[]`. Keep reasons short, specific, and useful for review.
Write valid JSON with UTF-8 preserved.

Never edit `page`, `metadata.json`, or `tometips-*`. Never delete or rewrite
existing files. Never commit or publish anything. Shell access is denied; use
read/glob/grep and write/edit only. Reply afterwards with only the batch id,
counts of `notes`/`none` pages, and the audit path. Do not echo note text or
blocks back into chat.
