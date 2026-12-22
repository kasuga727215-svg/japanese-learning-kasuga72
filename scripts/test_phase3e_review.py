"""Source -> real selector -> mocked enrich -> finalize -> save/reload, both DBs."""

import argparse
import contextlib
import copy
import datetime as dt
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from test_daily_fresh_generation import Harness, LEVELS, app
from test_selector_scan_regression import PostgreSQLRegression
from audit_phase3c import install, load_snapshot
from services.n5_verb_review import senses, identify, select_review, blocked_identities
from services.generation_guard import exclusive_generation, GenerationBusy

CAPACITY = []
EVIDENCE = {}


class ReviewPolicy(unittest.TestCase):
    backend = "SQLite"

    def setUp(self):
        self.output = io.StringIO()
        redirect = contextlib.redirect_stdout(self.output)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        self.h = Harness(review_policy=True)
        self.addCleanup(self.h.close)
        self.request_context()

    def request_context(self):
        self.h.stack.enter_context(patch.object(app, "N5_WORD_REVIEW_POLICY_ENABLED", False))
        app.ensure_gemini_generation_jobs_store()
        context = app.app.test_request_context("/api/generate/gemini-step")
        context.push()
        self.addCleanup(context.pop)

    def tearDown(self):
        EVIDENCE[f"{self.backend}.{self._testMethodName}"] = [line for line in self.output.getvalue().splitlines()
                 if line.startswith(("[n5-review]", "[gemini-finalize] learning_counts=", "[generation-guard]"))][-20:]

    def saved_history(self, count=18):
        materials = []
        for index, sense in enumerate(senses()[:count]):
            d = sense["source_surface"]
            forms = app.conjugate_material_verb(d, sense["verb_group"])
            item = {"dictionary_form": d, "surface": d, "reading": sense["reading"], "meaning_zh": sense["meaning_zh"],
                    "jlpt_level": "N5", "part_of_speech": "動詞", "forms": forms, "verb_group": sense["verb_group"]}
            day = (dt.date(2026, 8, 1) + dt.timedelta(days=index)).isoformat()
            materials.append({"date": day, "material_key": day + "-1", "version_no": 1, "vocab": [], "verbs": [item],
                              "grammar_points": [], "metadata": {}})
        self.store_history(materials)
        return materials

    def store_history(self, materials):
        if not app.DATABASE_URL:
            self.h.saved = materials
        else:
            self.h.sql("DELETE FROM materials")
            for m in materials:
                self.h.sql("INSERT INTO materials(date,material_date,material_key,version_no,material_json) VALUES(?,?,?,?,?)",
                           (m["date"], m["date"], m["material_key"], m["version_no"], json.dumps(m, ensure_ascii=False)))

    def exhaust_n5_verbs(self):
        ids = [r["id"] for r in self.h.sql("SELECT * FROM vocabulary_pool WHERE jlpt_level='N5'")
               if app.audit_verb_candidate(r, row=r)["accepted"]]
        if ids:
            self.h.sql(f"DELETE FROM vocabulary_pool WHERE id IN ({','.join('?' for _ in ids)})", ids)

    def run_day(self, day="2026-11-02"):
        job, steps = self.h.job(LEVELS, day)
        result = self.h.complete(job, steps)
        return result, job, steps

    def assert_saved(self, result, review):
        self.assertTrue(result["ok"], result)
        loaded = app.material_by_key(result["material_key"])
        self.assertEqual([len(loaded[k]) for k in ("vocabulary", "verbs", "grammar_points")], [8, 5, 5])
        counts = loaded["metadata"]["learning_counts"]
        self.assertEqual((counts["word_fresh"], counts["verb_fresh"], counts["verb_review"], counts["grammar_total"]), (8, 5-review, review, 5))
        self.assertEqual(counts["cross_level_fallback"], 0)
        self.assertEqual(loaded["metadata"]["fallback_count"], {"word": 0, "verb": 0, "grammar": 0})
        self.assertEqual(sorted(v["jlpt_level"] for v in loaded["verbs"]), sorted(LEVELS))
        self.assertTrue(all(v["jlpt_level"] == "N5" for v in loaded["verbs"] if v.get("learning_mode") == "review"))
        return loaded

    def test_01_fresh_primary_precedes_review(self):
        self.saved_history()
        result, _, _ = self.run_day()
        self.assert_saved(result, 0)

    def test_02_complete_scan_uses_real_saved_review(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        result, job, _ = self.run_day()
        loaded = self.assert_saved(result, 1)
        review = next(v for v in loaded["verbs"] if v["learning_mode"] == "review")
        self.assertTrue(review["source_material_id"])
        self.assertTrue(review["source_sense"]["entry_id"])
        self.assertEqual(app.gemini_daily_batch_summary(job["job_id"])["verb"].get("N5", 0), 0)

    def test_03_rejected_fresh_replacements_remain_same_level(self):
        self.saved_history()
        self.h.reject_once.add(("verb", "N5"))
        result, _, _ = self.run_day()
        self.assert_saved(result, 0)

    def test_04_other_levels_cannot_review(self):
        self.saved_history()
        plan = {"preparation_complete": True, "items": [], "missing": [{"level": "N4"}]}
        self.assertEqual(app.n5_review_fill_plan(copy.deepcopy(plan), {"N4": 1}, "2026-11-02"), plan)

    def test_05_word_history_stays_strict(self):
        self.saved_history()
        rows = app.fetch_daily_fresh_candidate_rows("word", "N5", 2, {"いす"}, source_state={})
        self.assertNotIn("いす", [r.get("surface") for r in rows])

    def test_06_bank_and_failed_jobs_are_not_learned(self):
        self.assertEqual(select_review(app.n5_review_saved_materials(), "2026-11-02", 1)["eligible_count"], 0)
        job, _ = self.h.job(LEVELS, "2026-11-02")
        app.update_gemini_generation_job(job["job_id"], status="failed")
        self.assertEqual(select_review(app.n5_review_saved_materials(), "2026-11-02", 1)["eligible_count"], 0)

    def test_07_unknown_saved_verb_is_not_admitted(self):
        history = self.saved_history(1)
        history[0]["verbs"][0].update(dictionary_form="unattested_る", surface="unattested_る", reading="る", meaning_zh="未確認")
        self.store_history(history)
        self.assertEqual(select_review(app.n5_review_saved_materials(), "2026-11-02", 1)["eligible_count"], 0)

    def test_08_bathing_alias_is_one_sense_not_fresh(self):
        a = identify({"dictionary_form": "あびる", "reading": "あびる", "meaning_zh": "淋浴"})
        b = identify({"dictionary_form": "浴びる", "reading": "あびる", "meaning_zh": "洗澡"})
        self.assertEqual(a["lexical_identity"], b["lexical_identity"])

    def test_09_hanging_phone_not_guessed_or_merged(self):
        for meaning in ("掛、懸掛", "打電話"):
            self.assertIsNone(identify({"dictionary_form": "掛ける", "reading": "かける", "meaning_zh": meaning}))
        self.assertIsNotNone(app.classify_daily_fresh_pool_row({"surface": "かける", "jlpt_level": "N5", "source": "openjlpt"})["source_sense_evidence"])

    def test_10_same_day_and_current_batch_identity_excluded(self):
        materials = self.saved_history(1)
        candidate = select_review(materials, "2026-11-02", 1)["items"][0]
        self.assertEqual(select_review(materials, "2026-11-02", 1, [candidate["lexical_identity"]])["items"], [])
        materials[0]["date"] = "2026-11-02"
        self.assertEqual(select_review(materials, "2026-11-02", 1)["items"], [])

    def test_11_rotation_state_persists(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        identities = []
        for index in range(3):
            result, _, _ = self.run_day((dt.date(2026, 11, 2)+dt.timedelta(days=index)).isoformat())
            loaded = self.assert_saved(result, 1)
            identities.extend(v["lexical_identity"] for v in loaded["verbs"] if v["learning_mode"] == "review")
        self.assertEqual(len(set(identities)), 3)

    def test_12_review_rejection_uses_bounded_same_level_reserve(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        self.h.reject_once.add(("verb", "N5"))
        result, _, _ = self.run_day()
        self.assert_saved(result, 1)
        self.assertEqual(sum(t == "verb" for t, _ in self.h.calls), 6)

    def test_13_history_not_overwritten(self):
        before = self.saved_history()
        self.exhaust_n5_verbs()
        result, _, _ = self.run_day()
        self.assert_saved(result, 1)
        after = {m["material_key"]: m for m in app.n5_review_saved_materials()}
        for m in before:
            self.assertEqual(after[m["material_key"]], m)

    def test_14_job_retry_saves_once(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        result, job, steps = self.run_day()
        before, calls = len(self.h.saved), len(self.h.calls)
        self.assertTrue(self.h.complete(job, steps)["already_done"])
        self.assertEqual((len(self.h.saved), len(self.h.calls)), (before, calls))
        self.assert_saved(result, 1)

    def test_15_microstep_cache_keeps_mode_and_identity(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        job, _ = self.h.job(LEVELS, "2026-11-02")
        while not app.gemini_daily_fresh_all_candidates_ready(app.load_gemini_generation_job(job["job_id"])):
            result, _ = app.run_gemini_daily_fresh_pack(job["job_id"], "word_basic")
            self.assertTrue(result["ok"], result)
        cached = app.load_gemini_generation_job(job["job_id"])
        state = app.gemini_job_json(cached["verbs_json"], {})["daily_fresh"]["verb"]
        restored = app.cached_daily_fresh_candidate_plan(json.loads(json.dumps(state)))
        self.assertEqual(restored["items"], state["candidate_plan"]["items"])
        self.assertEqual(self.h.calls, [])

    def test_16_material_api_and_legacy_shapes(self):
        history = self.saved_history(1)
        legacy = app.material_by_key(history[0]["material_key"])
        self.assertIn("verbs", legacy)
        self.assertNotIn("learning_mode", legacy["verbs"][0])
        self.exhaust_n5_verbs()
        result, _, _ = self.run_day()
        with app.app.test_client() as client:
            payload = client.get("/api/materials", query_string={"material_key": result["material_key"]}).get_json()
        self.assertEqual(payload["metadata"]["learning_counts"]["verb_review"], 1)

    def test_17_display_hooks_and_history_badges(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        result, _, _ = self.run_day()
        self.assert_saved(result, 1)
        history = app.build_history_items_payload(item_type_filter="verb", limit=500)
        self.assertTrue(any(i.get("review_seen_count") for i in history["items"]))
        html = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-learning-mode=', html)
        self.assertIn("複習動詞", html)

    def test_18_statistics_and_telegram_identify_review(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        result, _, _ = self.run_day()
        loaded = self.assert_saved(result, 1)
        self.assertIn("複習 1", app.build_telegram_notification(loaded, "2026-11-02", "http://localhost"))

    def test_19_errors_never_authorize_review(self):
        self.saved_history()
        base = {"preparation_complete": True, "source_state_by_level": {"N5": {"source_exhausted": True}},
                "selector_meta_by_level": {"N5": {"source_scan_complete": True}}, "items": [], "primary_items": []}
        for error in ("selector_timeout", "selector_scan_incomplete", "postgres_unavailable"):
            plan = {**copy.deepcopy(base), "selector_error": error}
            app.n5_review_fill_plan(plan, {"N5": 1}, "2026-11-02")
            self.assertNotIn("n5_review_selection", plan)
        plan = {**copy.deepcopy(base), "selector_scan_incomplete": True}
        app.n5_review_fill_plan(plan, {"N5": 1}, "2026-11-02")
        self.assertNotIn("n5_review_selection", plan)

    def test_20_no_review_pool_stops_phase_a_without_api(self):
        self.exhaust_n5_verbs()
        result, _, _ = self.run_day()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "n5_review_pool_insufficient")
        self.assertEqual(self.h.calls, [])
        self.assertEqual(self.h.saved, [])

    def test_21_same_job_creation_is_resumed_and_other_date_blocked(self):
        job, _ = self.h.job(LEVELS, "2026-11-02")
        resumed, _ = self.h.job(LEVELS, "2026-11-02")
        self.assertEqual(job["job_id"], resumed["job_id"])
        with self.assertRaises(GenerationBusy):
            self.h.job(LEVELS, "2026-11-03")

    def test_22_nonblocking_cross_worker_guard(self):
        with exclusive_generation(app):
            with self.assertRaises(GenerationBusy):
                self.h.job(LEVELS, "2026-11-02")
        self.assertEqual(self.h.calls, [])

    def test_23_interval_conflict_is_explicit_not_infinite(self):
        materials = self.saved_history(1)
        c = select_review(materials, "2026-11-01", 1)["items"][0]
        review = copy.deepcopy(materials[0])
        review.update(date="2026-11-01", material_key="2026-11-01-1")
        review["verbs"][0].update(learning_mode="review", source_material_id=c["source_material_id"])
        pool = select_review([*materials, review], "2026-11-02", 1)
        self.assertEqual(pool["interval_relaxed_count"], 1)
        self.assertEqual(pool["items"][0]["review_count"], 1)

    def sole_fresh_with_history(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        self.h.sql("""INSERT INTO vocabulary_pool(surface,base_form,normalized_key,jlpt_level,category,source,status,is_active)
                      VALUES('はく','はく','はく','N5','general','openjlpt','active',TRUE)""")

    def test_24_sole_verified_fresh_rejected_then_completed_scan_review(self):
        self.sole_fresh_with_history()
        self.h.reject_once.add(("verb", "N5"))
        result, _, _ = self.run_day()
        self.assert_saved(result, 1)
        self.assertIn("[n5-review] replacement", self.output.getvalue())

    def test_25_fresh_json_failure_never_switches_to_review(self):
        self.sole_fresh_with_history()
        self.h.truncate_once.add(("verb", "N5"))
        before = len(self.h.saved)
        result, job, _ = self.run_day()
        self.assertFalse(result["ok"])
        stage = app.gemini_job_json(app.load_gemini_generation_job(job["job_id"])["verbs_json"], {})
        self.assertFalse(stage["daily_fresh"]["verb"]["candidate_plan"].get("n5_review_results"))
        self.assertEqual(len(self.h.saved), before)

    def test_26_all_review_rejected_is_bounded_and_not_saved(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        original = self.h.gemini
        def reject_all(prompt, **config):
            self.h.reject_once.add(("verb", "N5"))
            return original(prompt, **config)
        before = len(self.h.saved)
        with patch.object(app, "call_gemini", reject_all):
            result, _, _ = self.run_day()
        self.assertFalse(result["ok"])
        self.assertEqual(len(self.h.saved), before)
        n5_calls = [items for kind, items in self.h.calls if kind == "verb" and items[0]["level"] == "N5"]
        self.assertLessEqual(len(n5_calls), 3)

    def test_27_wrong_review_forms_are_rejected(self):
        self.saved_history()
        candidate = select_review(app.n5_review_saved_materials(), "2026-11-02", 1)["items"][0]
        evidence = candidate["review_evidence"]
        forms = app.conjugate_material_verb(candidate["d"], candidate["verb_group"])
        payload = {"dictionary_form": candidate["d"], "reading": candidate["reading_hiragana"],
                   "meaning_zh": evidence["meaning_zh"], "f_masu": forms["masu_stem"]+"ます",
                   "f_te": forms["te_form"], "f_nai": forms["nai_form"], "f_ta": forms["ta_form"]}
        self.assertTrue(app.n5_review_output_valid(payload, candidate))
        payload["f_te"] = "近いて"
        self.assertFalse(app.n5_review_output_valid(payload, candidate))

    def test_28_empty_fresh_response_is_not_proof_of_supply_exhaustion(self):
        self.sole_fresh_with_history()
        original = self.h.gemini
        def empty_n5(prompt, **config):
            text = original(prompt, **config)
            if self.h.calls[-1][0] == "verb" and self.h.calls[-1][1][0]["level"] == "N5":
                return '{"items": []}'
            return text
        with patch.object(app, "call_gemini", empty_n5):
            result, job, _ = self.run_day()
        self.assertFalse(result["ok"])
        stage = app.gemini_job_json(app.load_gemini_generation_job(job["job_id"])["verbs_json"], {})
        self.assertFalse(stage["daily_fresh"]["verb"]["candidate_plan"].get("n5_review_results"))

    def test_29_recent_fresh_exposure_obeys_review_interval(self):
        materials = self.saved_history(1)
        materials[0].update(date="2026-11-01", material_key="2026-11-01-1")
        pool = select_review(materials, "2026-11-02", 1)
        self.assertEqual(pool["interval_relaxed_count"], 1)
        self.assertEqual(pool["items"][0]["last_seen_at"], "2026-11-01")
        self.assertEqual(pool["items"][0]["review_count"], 0)

    def test_30_saved_job_recovers_after_final_status_write_failure(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        result, job, _ = self.run_day()
        before, calls = len(self.h.saved), len(self.h.calls)
        app.update_gemini_generation_job(job["job_id"], status="running", current_stage="finalize")
        recovered, status = app.finalize_gemini_generation_job(job["job_id"])
        self.assertEqual(status, 200)
        self.assertTrue(recovered["already_done"])
        self.assertEqual(recovered["material_key"], result["material_key"])
        self.assertEqual((len(self.h.saved), len(self.h.calls)), (before, calls))

    def test_31_same_day_other_material_blocks_cached_review(self):
        self.saved_history()
        self.exhaust_n5_verbs()
        job, steps = self.h.job(LEVELS, "2026-11-02")
        original = app.finalize_gemini_generation_job
        with patch.object(app, "finalize_gemini_generation_job", return_value=({"ok": True}, 200)):
            self.h.complete(job, steps)
        pending = app.load_gemini_generation_job(job["job_id"])
        stage = app.gemini_job_json(pending["verbs_json"], {})
        plan = stage["daily_fresh"]["verb"]["candidate_plan"]
        row = next(iter(plan["n5_review_results"].values()))
        payload = json.loads(row["payload_json"])
        conflict = {"date": "2026-11-02", "material_key": "2026-11-02-99", "version_no": 99,
                    "verbs": [payload], "vocab": [], "grammar_points": [], "metadata": {}}
        self.store_history([*self.h.saved, conflict])
        before = len(self.h.saved)
        result, _ = original(job["job_id"])
        self.assertFalse(result["ok"])
        self.assertEqual(len(self.h.saved), before)
        self.assertIn("n5_review_duplicate_on_material_date", self.output.getvalue())


class PostgreSQLReviewPolicy(ReviewPolicy):
    backend = "PostgreSQL17-isolated"

    def setUp(self):
        fixture = PostgreSQLRegression("test_real_prepare_enrich_finalize_save_reload")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.h, self.output = fixture.h, fixture.output
        self.h.stack.enter_context(patch.object(app, "N5_REVIEW_POLICY_ENABLED", True))
        self.request_context()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    args, names = parser.parse_known_args()
    names = names or ["ReviewPolicy", "PostgreSQLReviewPolicy"]
    program = unittest.main(argv=[sys.argv[0], *names], verbosity=2, exit=False)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps({"tests_run": program.result.testsRun, "failures": len(program.result.failures),
                                      "errors": len(program.result.errors), "skips": len(program.result.skipped),
                                      "evidence": EVIDENCE, "real_gemini_calls": 0}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.exit(not program.result.wasSuccessful())
