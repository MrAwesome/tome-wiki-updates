import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import build_remaining_note_batches  # noqa: E402
import strip_extracted_notes  # noqa: E402
import summarize_note_audits  # noqa: E402
import validate_note_batch  # noqa: E402


class StripNotesTests(unittest.TestCase):
    def test_removes_heading_section_with_seam_blank_cleanup(self):
        page = "Intro\n\n==Notes==\n* human note\n\nOutro\n"
        result, count = strip_extracted_notes.strip_page(page, ["==Notes==\n* human note"])
        self.assertEqual(result, "Intro\n\nOutro\n")
        self.assertEqual(count, 1)

    def test_removes_field_only_line(self):
        page = "|desc=Hello\n|avail=Note that x\n|avail.classes=Mage\n}}\n"
        result, _ = strip_extracted_notes.strip_page(page, ["Note that x"])
        self.assertEqual(result, "|desc=Hello\n|avail.classes=Mage\n}}\n")

    def test_inline_comment_collapses_spaces_and_trailing_space(self):
        page = "foo <!-- note --> bar\nx ''Note.''\nbaz<!-- c -->qux\n"
        result, _ = strip_extracted_notes.strip_page(
            page, ["<!-- note -->", "''Note.''", "<!-- c -->"]
        )
        self.assertEqual(result, "foo bar\nx\nbazqux\n")

    def test_line_start_annotation_drops_following_space(self):
        page = "prev\n''Condition'' All steamtech criticals reduce cooldown.\n"
        result, _ = strip_extracted_notes.strip_page(page, ["''Condition''"])
        self.assertEqual(result, "prev\nAll steamtech criticals reduce cooldown.\n")

    def test_noinclude_note_wrapper_removed(self):
        page = "<noinclude>'''This talent was removed.'''</noinclude>\n\n{{Ability box}}\n"
        result, _ = strip_extracted_notes.strip_page(page, ["'''This talent was removed.'''"])
        self.assertEqual(result, "{{Ability box}}\n")

    def test_duplicate_blocks_remove_all_occurrences(self):
        page = "a<!--x-->b<!--x-->c<!--x-->\n"
        result, count = strip_extracted_notes.strip_page(page, ["<!--x-->"] * 3)
        self.assertEqual(result, "abc\n")
        self.assertEqual(count, 3)

    def test_nested_substring_blocks_map_to_non_overlapping_occurrences(self):
        page = "Gain 5 * {{x}} energy and 0.5 * {{x}} crit.\n"
        result, count = strip_extracted_notes.strip_page(
            page, ["5 * {{x}}", "0.5 * {{x}}"]
        )
        self.assertEqual(result, "Gain energy and crit.\n")
        self.assertEqual(count, 2)

    def test_field_duplicate_preserved_while_desc_occurrences_removed(self):
        page = (
            "|range=2 + level (maximum 8)\n"
            "|desc=radius (2 + level) squares (maximum 8) for 3 turns (maximum 8).\n"
        )
        result, count = strip_extracted_notes.strip_page(
            page,
            ["(2 + level)", "(maximum 8)", "(maximum 8)"],
        )
        self.assertEqual(
            result,
            "|range=2 + level (maximum 8)\n"
            "|desc=radius squares for 3 turns.\n",
        )
        self.assertEqual(count, 3)

    def test_single_block_prefers_non_field_occurrence(self):
        page = "|range=floor({{x}})\n|desc=radius floor({{x}}) must pass.\n"
        result, count = strip_extracted_notes.strip_page(page, ["floor({{x}})"])
        self.assertEqual(
            result,
            "|range=floor({{x}})\n|desc=radius must pass.\n",
        )
        self.assertEqual(count, 1)

    def test_missing_or_ambiguous_block_fails_closed(self):
        with self.assertRaises(strip_extracted_notes.NoteStripError):
            strip_extracted_notes.strip_page("abc\n", ["missing"])
        with self.assertRaises(strip_extracted_notes.NoteStripError):
            strip_extracted_notes.strip_page("x x\n", ["x"])

    def test_batch_strip_dry_run_then_write_and_verify_only_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            talents = root / "talents"
            scratch = root / "scratch"
            slug = "Demo_(talent)"
            (talents / slug).mkdir(parents=True)
            (scratch).mkdir()
            page = "Head\n\n''Note: human.''\n\nTail\n"
            (talents / slug / "page").write_bytes(page.encode("utf-8"))
            (talents / slug / "notes").write_text("''Note: human.''\n", encoding="utf-8")
            audit = {
                "batch": "01",
                "pages": {
                    slug: {
                        "status": "notes",
                        "blocks": ["''Note: human.''"],
                        "reason": "human note",
                    }
                },
            }
            (scratch / "audit-batch-01.json").write_text(json.dumps(audit), encoding="utf-8")
            changed, blocks = strip_extracted_notes.strip_batch_notes(
                scratch, talents, write=False
            )
            self.assertEqual((changed, blocks), (1, 1))
            self.assertEqual((talents / slug / "page").read_text(encoding="utf-8"), page)
            changed, blocks = strip_extracted_notes.strip_batch_notes(
                scratch, talents, write=True
            )
            self.assertEqual((changed, blocks), (1, 1))
            self.assertEqual(
                (talents / slug / "page").read_text(encoding="utf-8"),
                "Head\n\nTail\n",
            )

            slug2 = "Verify_(talent)"
            (talents / slug2).mkdir()
            (talents / slug2 / "page").write_text("{{verify}}\n", encoding="utf-8")
            (talents / slug2 / "notes").write_text("{{verify}}\n", encoding="utf-8")
            audit["pages"][slug2] = {
                "status": "notes",
                "blocks": ["{{verify}}"],
                "reason": "verify only",
            }
            (scratch / "audit-batch-01.json").write_text(json.dumps(audit), encoding="utf-8")
            with self.assertRaises(strip_extracted_notes.NoteStripError):
                strip_extracted_notes.strip_batch_notes(scratch, talents, write=True)


class ValidateBatchTests(unittest.TestCase):
    def test_validates_batch_and_detects_sidecar_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            talents = root / "talents"
            scratch = root / "scratch"
            scratch.mkdir()
            slug = "Demo_(talent)"
            (talents / slug).mkdir(parents=True)
            page = "Intro\n\n''Note: human.''\n\nOutro\n"
            (talents / slug / "page").write_bytes(page.encode("utf-8"))
            (talents / slug / "notes").write_text("''Note: human.''\n", encoding="utf-8")
            (scratch / "batch-01.txt").write_text(slug + "\n", encoding="utf-8")
            audit = {
                "batch": "01",
                "pages": {
                    slug: {
                        "status": "notes",
                        "blocks": ["''Note: human.''"],
                        "reason": "human note",
                    }
                },
            }
            (scratch / "audit-batch-01.json").write_text(json.dumps(audit), encoding="utf-8")
            self.assertEqual(
                validate_note_batch.validate_batch("01", scratch, talents), (1, 0)
            )
            (talents / slug / "notes").write_text("wrong\n", encoding="utf-8")
            with self.assertRaises(validate_note_batch.BatchValidationError):
                validate_note_batch.validate_batch("01", scratch, talents)


class BuildAndSummarizeTests(unittest.TestCase):
    def test_builder_excludes_manifest_and_existing_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            talents = root / "talents"
            talents.mkdir()
            for name in ["A", "B", "C", "D", "E"]:
                (talents / f"{name}_(talent)").mkdir()
                (talents / f"{name}_(talent)" / "page").write_text("page\n", encoding="utf-8")
            (talents / "B_(talent)" / "notes").write_text("note\n", encoding="utf-8")
            exclude = root / "manifest.json"
            exclude.write_text(json.dumps({"A_(talent)": {}}), encoding="utf-8")
            out = root / "out"
            rc = build_remaining_note_batches.main(
                [
                    "--talents-dir",
                    str(talents),
                    "--exclude-manifest",
                    str(exclude),
                    "--output-dir",
                    str(out),
                    "--batch-size",
                    "2",
                ]
            )
            self.assertEqual(rc, 0)
            manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(
                set(manifest),
                {"C_(talent)", "D_(talent)", "E_(talent)"},
            )
            self.assertEqual(
                sorted(p.name for p in out.glob("batch-*.txt")),
                ["batch-01.txt", "batch-02.txt"],
            )
            self.assertEqual(build_remaining_note_batches.main([
                "--talents-dir", str(talents), "--output-dir", str(out)
            ]), 1)

    def test_summarize_reconciles_manifest_batches_audits_and_sidecars(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            talents = root / "talents"
            scratch = root / "scratch"
            scratch.mkdir()
            slugs = ["A_(talent)", "B_(talent)", "C_(talent)"]
            for slug in slugs[:2]:
                (talents / slug).mkdir(parents=True)
                (talents / slug / "page").write_text("x\n", encoding="utf-8")
            (talents / "A_(talent)" / "notes").write_text("x\n", encoding="utf-8")
            (scratch / "manifest.json").write_text(
                json.dumps({s: {} for s in slugs}), encoding="utf-8"
            )
            (scratch / "batch-01.txt").write_text(
                "\n".join(slugs[:2]) + "\n", encoding="utf-8"
            )
            (scratch / "batch-02.txt").write_text(slugs[2] + "\n", encoding="utf-8")
            (scratch / "audit-batch-01.json").write_text(
                json.dumps(
                    {
                        "batch": "01",
                        "pages": {
                            slugs[0]: {"status": "notes", "blocks": ["x"], "reason": "note"},
                            slugs[1]: {"status": "none", "blocks": [], "reason": "no notes"},
                        },
                    }
                ),
                encoding="utf-8",
            )
            (scratch / "audit-batch-02.json").write_text(
                json.dumps(
                    {
                        "batch": "02",
                        "pages": {
                            slugs[2]: {
                                "status": "none",
                                "blocks": [],
                                "reason": "verify-only marker",
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            summary = summarize_note_audits.summarize_audits(scratch, talents)
            self.assertEqual(
                (summary["notes"], summary["none"], summary["verify_only"], summary["total"]),
                (1, 2, 1, 3),
            )


if __name__ == "__main__":
    unittest.main()
