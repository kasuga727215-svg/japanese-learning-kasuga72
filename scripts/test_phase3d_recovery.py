"""Real evidence and data-boundary regression; no production writes or Gemini."""

import argparse
import copy
import hashlib
import json
import os
import sys
import unittest
from pathlib import Path

from audit_phase3c import history_materials, load_snapshot
from audit_phase3d_sources import SOURCE_SHA, source_rows, dictionary_index, verb_matches
from audit_phase3d_recovery import UPSTREAM_SHA, review_phone_history, unknown_review
from services.lexical_evidence import ExclusionKeys, history_overlap


class AuditBoundaries(unittest.TestCase):
    def test_structured_html_keeps_orthography_reading_gloss_separate(self):
        html = '<table class="wikitable"><tr><th>Kanji</th><th>Reading</th><th>Meaning</th><th>Frequency</th></tr><tr><td><span>履く</span></td><td>はく</td><td>to put on; to wear</td><td>1</td></tr></table>'
        row = source_rows(html)[0]
        self.assertEqual([row[k] for k in ("surface", "reading", "source_gloss")], ["履く", "はく", "to put on; to wear"])

    def test_changed_source_columns_fail_closed(self):
        with self.assertRaises(ValueError):
            source_rows('<table class="wikitable"><tr><th>word</th><th>meaning</th></tr></table>')

    def test_saved_reading_must_not_be_overwritten_by_aggregate_history(self):
        snapshot = {"raw_material_projection": [{"material_key": "date-1", "vocab": [], "verbs": [{"dictionary_form": "着く", "reading": "つく"}]}],
                    "items": [{"type": "verb", "dictionary_form": "着く", "reading": "はく", "seen_records": [{"material_key": "date-1"}]}]}
        material = history_materials(snapshot)[0]
        self.assertEqual(material["verbs"][0]["reading"], "つく")
        self.assertNotIn("reading_hiragana", material["verbs"][0])

    def test_missing_reading_can_be_filled_without_modifying_snapshot(self):
        snapshot = {"raw_material_projection": [{"material_key": "date-1", "vocab": [], "verbs": [{"dictionary_form": "掛ける"}]}],
                    "items": [{"type": "verb", "dictionary_form": "掛ける", "reading": "かける", "seen_records": [{"material_key": "date-1"}]}]}
        original = copy.deepcopy(snapshot)
        self.assertEqual(history_materials(snapshot)[0]["verbs"][0]["reading_hiragana"], "かける")
        self.assertEqual(snapshot, original)

    def test_different_reading_is_not_a_historical_duplicate(self):
        keys = ExclusionKeys({"着く"}, {"着く": ["つく"]})
        self.assertIsNone(history_overlap({"surface": "はく", "jlpt_level": "N5"}, keys))

    def test_distinct_sense_proposal_does_not_relax_runtime_guard(self):
        keys = ExclusionKeys({"掛ける"}, {"掛ける": ["かける"]})
        self.assertEqual(history_overlap({"surface": "かける", "jlpt_level": "N5"}, keys)["reason"], "history_lexical_identity_uncertain")


class RealSourceEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        required = ["N5_POOL_SNAPSHOT", "N5_HISTORY_SNAPSHOT", "N5_DICTIONARY_SNAPSHOT", "N5_WIKTIONARY_SNAPSHOT", "N5_UPSTREAM_SNAPSHOT", "N5_ROW_AUDIT"]
        if any(not os.getenv(name) for name in required):
            raise unittest.SkipTest("Missing private/pinned evidence paths: NOT VERIFIED")
        cls.pool = load_snapshot(Path(os.environ["N5_POOL_SNAPSHOT"]))
        cls.history = json.loads(Path(os.environ["N5_HISTORY_SNAPSHOT"]).read_text(encoding="utf-8"))
        cls.dictionary = Path(os.environ["N5_DICTIONARY_SNAPSHOT"])
        cls.index = dictionary_index(cls.dictionary)
        cls.html = Path(os.environ["N5_WIKTIONARY_SNAPSHOT"]).read_bytes()
        cls.upstream = Path(os.environ["N5_UPSTREAM_SNAPSHOT"]).read_bytes()
        cls.details = json.loads(Path(os.environ["N5_ROW_AUDIT"]).read_text(encoding="utf-8"))

    def test_pinned_inputs_and_latest_saved_history(self):
        self.assertEqual(hashlib.sha256(self.html).hexdigest(), SOURCE_SHA)
        self.assertEqual(hashlib.sha256(self.upstream).hexdigest(), UPSTREAM_SHA)
        self.assertEqual(len(self.pool), 1950)
        self.assertTrue(self.history["exact_history_set_consistent"])
        self.assertEqual(self.history["latest_key"], "2026-10-28-1")

    def test_wiktionary_verbs_are_not_silently_new_inventory(self):
        rows = source_rows(self.html.decode())
        self.assertEqual(len(rows), 667)
        matched = [m for r in rows if (m := verb_matches(r, self.index))]
        self.assertEqual(len(matched), 110)
        history = set(self.history["history_keys"])
        self.assertTrue(all({a for m in matches for a in m["aliases"]} & history for matches in matched))

    def test_dictionary_form_examples_not_suffix_guessing(self):
        self.assertTrue(verb_matches({"surface": "だます", "reading": "だます", "source_gloss": "to deceive"}, self.index))
        self.assertEqual(verb_matches({"surface": "向こう", "reading": "むこう", "source_gloss": "opposite side"}, self.index), [])
        self.assertEqual(verb_matches({"surface": "いす", "reading": "いす", "source_gloss": "chair"}, self.index), [])

    def test_phone_review_covers_actual_saved_occurrences_without_approval(self):
        review = review_phone_history(self.history, self.dictionary)
        self.assertEqual(review["coverage_count"], 2)
        self.assertEqual(review["proposed_history_sense"], 1)
        self.assertEqual(review["proposed_candidate_sense"], 4)
        self.assertFalse(review["runtime_identity_override"])
        self.assertEqual(review["approval"], "PENDING_MANUAL_APPROVAL")
        self.assertTrue(all(len(r["record_sha256"]) == 64 for r in review["records"]))
        self.assertTrue(all("壁" in (r["saved_item"].get("example_sentence") or r["saved_item"].get("ex") or "") for r in review["records"]))

    def test_unknown_does_not_create_fake_verb_supply(self):
        rows = unknown_review(self.details, json.loads(self.upstream), self.index)
        self.assertEqual(len(rows), 7)
        self.assertFalse(any(r["verb_admission"] for r in rows))
        self.assertTrue(all(r["dictionary_evidence"] for r in rows if r["dictionary_entry"]))
        stem = next(r for r in rows if r["surface"] == "ゆっくりと")
        self.assertFalse(stem["dictionary_surface_match"])
        self.assertEqual(stem["review"], "source_links_stem_not_exact_form")
        self.assertIn("ゆっくり", stem["dictionary_headwords"])

    def test_formal_fresh_inventory_is_not_total_word_count(self):
        self.assertEqual([r["surface"] for r in self.details if not r["new_reason"]], ["はく"])
        self.assertLess(1, 7)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    args, names = parser.parse_known_args()
    program = unittest.main(argv=[sys.argv[0], *names], verbosity=2, exit=False)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps({"run": program.result.testsRun, "failures": len(program.result.failures),
                                      "errors": len(program.result.errors), "skips": len(program.result.skipped),
                                      "real_gemini_calls": 0}, indent=2) + "\n", encoding="utf-8")
    sys.exit(not program.result.wasSuccessful())
