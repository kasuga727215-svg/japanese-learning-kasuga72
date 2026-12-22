"""Real selector, job, finalize and saved-material tests; Gemini is mocked."""

import contextlib
import copy
import datetime as dt
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from audit_phase3c import install, load_snapshot
from audit_phase3br_release import canonical
from test_daily_fresh_generation import Harness, LEVELS, app
from test_selector_scan_regression import PostgreSQLRegression
from services import n5_word_review as review
from services.generation_guard import exclusive_generation, GenerationBusy

DAY = "2026-12-22"


def history_fixture(day="2026-12-01"):
    pairs = [
        ("どの", "どの", "哪個", "連體詞", "どの本が好きですか。", "你喜歡哪本書？"),
        ("小さな", "ちいさな", "小的", "連体詞", "小さな庭です。", "是個小庭院。"),
        ("猫", "ねこ", "貓", "名詞", "猫がいます。", "有一隻貓。"),
        ("本", "ほん", "書", "名詞", "本を読みます。", "我讀書。"),
        ("学校", "がっこう", "學校", "名詞", "学校へ行きます。", "我去學校。"),
        ("電車", "でんしゃ", "電車", "名詞", "電車に乗ります。", "我搭電車。"),
        ("雨", "あめ", "雨", "名詞", "雨が降ります。", "下雨。"),
        ("雪", "ゆき", "雪", "名詞", "雪が降ります。", "下雪。"),
        ("鳥", "とり", "鳥", "名詞", "鳥がいます。", "有一隻鳥。"),
        ("雑誌", "ざっし", "雜誌", "名詞", "雑誌を読みます。", "我讀雜誌。"),
    ]
    vocab = [{"word": w, "reading": r, "meaning": m, "part_of_speech": p,
              "example_sentence": ja, "example_translation_zh": zh, "learning_mode": "fresh",
              "jlpt_level": "N5"} for w, r, m, p, ja, zh in pairs]
    return {"material_key": day + "-1", "date": day, "vocab": vocab, "verbs": [], "grammar_points": []}


class WordReview(unittest.TestCase):
    backend = "SQLite"

    def setUp(self):
        self.output = io.StringIO()
        redirect = contextlib.redirect_stdout(self.output)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        self.h = Harness(review_policy=True)
        self.addCleanup(self.h.close)
        self.enable_policy()

    def enable_policy(self):
        self.h.stack.enter_context(patch.object(app, "N5_WORD_REVIEW_POLICY_ENABLED", True))
        context = app.app.test_request_context("/api/generate/gemini-step")
        context.push()
        self.addCleanup(context.pop)

    def store(self, materials):
        if not app.DATABASE_URL:
            self.h.saved = materials
            return
        for m in materials:
            self.h.sql("INSERT INTO materials(date,material_date,material_key,version_no,material_json) VALUES(?,?,?,?,?)",
                       (m["date"], m["date"], m["material_key"], m.get("version_no", 1), json.dumps(m, ensure_ascii=False)))

    def limit_fresh(self, count):
        available = [r for r in self.h.sql("SELECT * FROM vocabulary_pool WHERE jlpt_level='N5' ORDER BY id")
                     if app.is_daily_fresh_word_pool_row(r)]
        remove = [r["id"] for r in available[count:]]
        if remove:
            self.h.sql("DELETE FROM vocabulary_pool WHERE id IN (" + ",".join("?" for _ in remove) + ")", remove)

    def assert_saved(self, result, expected_review, calls):
        self.assertTrue(result["ok"] and result.get("material_key"), result)
        key = result["material_key"]
        loaded = app.material_by_key(key)
        self.assertEqual(loaded, app.material_by_key(key))
        self.assertEqual([len(loaded[k]) for k in ("vocabulary", "verbs", "grammar_points")], [8, 5, 5])
        counts = loaded["metadata"]["learning_counts"]
        self.assertEqual((counts["word_fresh"], counts["word_review"]), (8 - expected_review, expected_review))
        self.assertEqual(counts["verb_fresh"] + counts["verb_review"], 5)
        self.assertEqual(loaded["metadata"]["fallback_count"], {"word": 0, "verb": 0, "grammar": 0})
        words = loaded["vocabulary"]
        self.assertEqual(len({r["word"] for r in words}), 8)
        for item in [w for w in words if w["learning_mode"] == "review"]:
            self.assertEqual(item["jlpt_level"], "N5")
            self.assertTrue(item["source_material_id"] and review.identify(item))
            self.assertNotIn(item["word"], {c.get("w") for kind, cs in calls if kind == "word" for c in cs})
            self.assertEqual(self.h.sql("SELECT count(*) AS n FROM gemini_item_bank WHERE daily_batch_id=? AND normalized_key=?",
                                        (result["job_id"], item["word"]))[0]["n"], 0)
        with app.app.test_client() as client:
            self.assertEqual(client.get("/api/materials", query_string={"material_key": key}).get_json(), loaded)
            self.assertEqual(client.get("/api/materials", query_string={"material_key": key}).get_json(), loaded)
        return loaded

    def run_case(self, n5_count, levels, expected):
        self.store([history_fixture()])
        self.limit_fresh(n5_count)
        job, steps = self.h.job(levels, DAY)
        result = self.h.complete(job, steps)
        self.assert_saved(result, expected, self.h.calls)
        calls = len(self.h.calls)
        self.assertTrue(app.finalize_gemini_generation_job(job["job_id"])[0]["already_done"])
        self.assertEqual(len(self.h.calls), calls)
        self.assertEqual(len(app.material_versions_for_date(DAY)), 1)
        with self.assertRaisesRegex(GenerationBusy, "material_already_saved"):
            self.h.job(levels, DAY)

    def test_fresh_2_review_0(self):
        self.run_case(2, LEVELS, 0)

    def test_fresh_1_review_1(self):
        self.run_case(1, LEVELS, 1)

    def test_fresh_0_review_2(self):
        self.run_case(0, LEVELS, 2)

    def test_n5_only_fresh_1_review_7(self):
        self.run_case(1, ["N5"], 7)

    def test_n5_only_fresh_0_review_8(self):
        self.run_case(0, ["N5"], 8)

    def test_insufficient_review_preserves_unknown_and_uses_zero_gemini(self):
        self.limit_fresh(0)
        job, steps = self.h.job(LEVELS, DAY)
        result = self.h.complete(job, steps)
        self.assertEqual(result["error"], "n5_word_review_pool_insufficient", result)
        self.assertEqual(result["gemini_call_count"], 0)
        self.assertEqual(self.h.calls, [])
        self.assertIsNone(app.material_by_date(DAY))

    def test_no_review_on_timeout_or_corrupt_cursor(self):
        plan = {"preparation_complete": True, "source_state_by_level": {"N5": {
                    "context": ["word", "N5"], "source_exhausted": True, "source_tier": 2}},
                "selector_meta_by_level": {"N5": {"source_scan_complete": True}},
                "primary_items": [], "reserve_items": [], "primary_candidates_by_level": {},
                "reserve_candidates_by_level": {}, "missing": [{"level": "N5"}]}
        with patch.object(app, "n5_review_saved_materials", side_effect=AssertionError("no review on failure")):
            for key in ("selector_failed", "selector_scan_incomplete", "selector_timeout_warning", "candidate_validation_failed"):
                self.assertEqual(app.fill_n5_word_review_plan({**plan, key: True}, {"N5": 2}, DAY), {**plan, key: True})
            changed = copy.deepcopy(plan)
            changed["source_state_by_level"]["N5"]["source_tier"] = -1
            self.assertEqual(app.fill_n5_word_review_plan(changed, {"N5": 2}, DAY), changed)

    def test_completed_scan_keeps_unknown_count(self):
        self.store([history_fixture()])
        self.limit_fresh(1)
        job, steps = self.h.job(LEVELS, DAY)
        original = app.fetch_daily_fresh_candidate_rows

        def with_uncertainty(item_type, level, *args, **kwargs):
            rows = original(item_type, level, *args, **kwargs)
            meta = rows[-1]
            if item_type == "word" and level == "N5" and meta.get("source_scan_complete"):
                meta.update(classifier_unknown_count=34, candidate_exhausted=False)
            return rows

        with patch.object(app, "fetch_daily_fresh_candidate_rows", with_uncertainty):
            result = self.h.complete(job, steps)
        self.assert_saved(result, 1, self.h.calls)
        cache = app.gemini_job_json(app.load_gemini_generation_job(job["job_id"])["vocab_json"], {})
        plan = cache["daily_fresh"]["word_basic"]["candidate_plan"]
        self.assertEqual(plan["n5_word_review_selection"]["unknown"], 34)

    def test_database_error_stops_before_gemini_or_review(self):
        self.store([history_fixture()])
        job, steps = self.h.job(LEVELS, DAY)
        with patch.object(app, "fetch_daily_fresh_candidate_rows", return_value=[
            {"__selector_meta": True, "selector_failed": True, "candidate_exhausted": False},
        ]), patch.object(app, "n5_review_saved_materials", side_effect=AssertionError("no review on DB failure")):
            result = self.h.complete(job, steps)
        self.assertEqual(result["error"], "candidate_validation_failed")
        self.assertEqual(result["gemini_call_count"], 0)
        self.assertEqual(self.h.calls, [])

    def test_bank_only_and_legacy_words_with_no_fresh_provenance_do_not_qualify(self):
        record = history_fixture()
        for word in record["vocab"]:
            word.pop("learning_mode")
            word["source"] = "gemini_bank_light"
        self.store([record])
        bank_row = app.gemini_bank_item_from_payload("word", record["vocab"][0], "N5")
        app.upsert_gemini_bank_items([bank_row], daily_batch_id="failed-unsaved-job")
        self.limit_fresh(0)
        job, steps = self.h.job(LEVELS, DAY)
        result = self.h.complete(job, steps)
        self.assertEqual(result["error"], "n5_word_review_pool_insufficient")
        self.assertEqual(self.h.calls, [])

    def test_sibling_surface_or_dictionary_alias_cannot_review(self):
        record = history_fixture()
        evidence = review.identify(next(w for w in record["vocab"] if w["word"] == "本"))
        self.assertIn("ほん", evidence["aliases"])
        self.assertTrue(evidence["lexical_identity"] in review.conflicting_identities([{"w": "ほん"}]))
        selected = review.select_review([record], DAY, 10, shortage=8,
                                       blocked=review.conflicting_identities([{"w": "ほん", "level": "N3"}]))["items"]
        self.assertNotIn("本", {c["w"] for c in selected})

    def test_history_source_semantics_and_interval(self):
        recent = history_fixture("2026-12-20")
        wrong = recent["vocab"][0]
        wrong["example_sentence"] = "どのが好きですか。"
        recent["vocab"][1]["learning_mode"] = "review"
        recent["vocab"][2]["meaning"] = "狗"
        recent["vocab"][3]["reading"] = ""
        recent["vocab"][4].pop("learning_mode")
        pool = review.select_review([recent], DAY, 8, shortage=2)
        self.assertEqual(pool["eligible_count"], 5)
        self.assertEqual(len(pool["items"]), 2)  # Do not relax the interval just to fill a reserve.
        self.assertTrue(all(c["interval_relaxed"] and c["last_seen_at"] == recent["date"] for c in pool["items"]))
        self.assertEqual(review.select_review([recent], DAY, 2, shortage=2,
                                              blocked=review.conflicting_identities([{"w": pool["items"][0]["w"]}]))["items"][0]["w"],
                         pool["items"][1]["w"])

    def test_failed_review_uses_unprocessed_same_level_reserve(self):
        self.store([history_fixture()])
        self.limit_fresh(0)
        job, steps = self.h.job(["N5"], DAY)
        original = review.validate_output
        rejected = []

        def fail_once(payload, candidate):
            if not rejected:
                rejected.append(candidate["w"])
                return False
            return original(payload, candidate)

        with patch.object(review, "validate_output", fail_once):
            result = self.h.complete(job, steps)
        loaded = self.assert_saved(result, 8, self.h.calls)
        self.assertNotIn(rejected[0], {w["word"] for w in loaded["vocabulary"]})

    def test_inflight_job_cannot_duplicate_save(self):
        job, steps = self.h.job(LEVELS, DAY)
        with exclusive_generation(app):
            self.assertTrue(app.run_gemini_daily_fresh_pack(job["job_id"], steps[0]["pack_type"])[0]["retryable"])
        self.assertEqual(self.h.calls, [])

    def test_usage_backfill_excludes_word_reviews(self):
        words = [{"word": "本", "learning_mode": "review"}, {"word": "猫", "learning_mode": "fresh"}]
        self.assertEqual(app.gemini_bank_extract_material_usage_keys({"vocab": words}, include_word_reviews=False)["word"], {"猫"})

    def test_history_presentation_remains_compatible(self):
        old = history_fixture()
        for word in old["vocab"]:
            word.pop("learning_mode")
        self.store([old])
        legacy = app.material_by_key(old["material_key"])
        self.assertNotIn("learning_mode", legacy["vocabulary"][0])
        reviewed = history_fixture("2026-12-21")
        reviewed["vocab"][0].update(learning_mode="review", review_label="複習單字")
        self.store([old, reviewed] if not app.DATABASE_URL else [reviewed])
        items = app.build_history_items_payload(item_type_filter="word", limit=500)["items"]
        word = next(i for i in items if i["word"] == "どの")
        self.assertEqual(word["review_seen_count"], 1)
        self.assertEqual(word["seen_count"], 2)
        self.assertTrue(any(e.get("learning_mode") == "review" for e in word["seen_records"]))


class PostgreSQLWordReview(WordReview):
    backend = "PostgreSQL18"

    def setUp(self):
        fixture = PostgreSQLRegression("test_real_prepare_enrich_finalize_save_reload")
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.h, self.output = fixture.h, fixture.output
        self.h.stack.enter_context(patch.object(app, "N5_REVIEW_POLICY_ENABLED", True))
        self.enable_policy()


def simulate_history(test, history, rows, levels, fresh_start, days=30, on_day=None):
    # Preserve every original save and every simulated subsequent save in the same isolated DB.
    snapshot = {"raw_material_projection": history, "items": [], "history_keys": []}
    for material in history:
        for field in ("vocab", "verbs"):
            for item in material.get(field, []):
                key = app.first_text(item, ["word", "dictionary_form", "surface", "term", "base_form"])
                if key:
                    snapshot["history_keys"].append(canonical(key))
    install(test.h, rows, snapshot)
    history_keys = app.gemini_bank_material_history_keys_for_item_type("word")
    source_rows = test.h.sql("SELECT * FROM vocabulary_pool WHERE jlpt_level='N5' ORDER BY id")
    eligible = [r for r in source_rows if not app.daily_fresh_candidate_rejection_reason(r, "word", "N5", history_keys)]
    eligible_keys = {r["normalized_key"] for r in eligible}
    if fresh_start == 1 and not eligible:
        raise ValueError("No genuinely unused N5 source word for Fresh=1 scenario")
    survivors = {eligible[0]["id"]} if fresh_start else set()
    discard = [r["id"] for r in source_rows if r["normalized_key"] in eligible_keys and r["id"] not in survivors]
    if discard:
        test.h.sql("DELETE FROM vocabulary_pool WHERE id IN (" + ",".join("?" for _ in discard) + ")", discard)
    results = []
    for i in range(days):
        day = (dt.date.fromisoformat(DAY) + dt.timedelta(days=i)).isoformat()
        start = len(test.h.calls)
        job, steps = test.h.job(levels, day)
        result = test.h.complete(job, steps)
        calls = test.h.calls[start:]
        row = {"day": day, "mock_calls": len(calls)}
        if not result["ok"]:
            row.update(error=result.get("error"), reason=result.get("reason"), missing=result.get("missing"))
            results.append(row)
            if on_day:
                on_day(results)
            break
        expected = result["learning_counts"]["word_review"]
        saved = test.assert_saved(result, expected, calls)
        review_words = [w for w in saved["vocabulary"] if w["learning_mode"] == "review"]
        new_words = [w for w in saved["vocabulary"] if w["learning_mode"] == "fresh"]
        test.assertFalse({w["normalized_key"] for w in new_words} & history_keys)
        history_keys.update(w["normalized_key"] for w in saved["vocabulary"])
        row.update(result["learning_counts"], saved=True,
                   review_distinct=len({w["lexical_identity"] for w in review_words}),
                   intervals=[(dt.date.fromisoformat(day) - dt.date.fromisoformat(w["last_seen_at"])).days for w in review_words],
                   interval_relaxed=sum(w["interval_relaxed"] for w in review_words))
        results.append(row)
        if on_day:
            on_day(results)
    return {"backend": test.backend, "levels": levels, "fresh_start": fresh_start,
            "source_initial_verified_eligible": len(eligible_keys), "days": results, "finished": True}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--pool", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--postgres", action="store_true")
    parser.add_argument("--days", type=int, choices=(7, 30), default=30)
    args = parser.parse_args()
    snapshot = json.loads(args.history.read_text(encoding="utf-8"))
    history = snapshot["raw_material_projection"]
    rows = load_snapshot(args.pool)
    audit = review.select_review(history, DAY, 0, shortage=0)
    result = {"history_captured_at": snapshot["captured_at"], "versions": len(history),
              "history_metadata_captured_at": snapshot.get("metadata_captured_at"),
              "n5_export_date": "2026-11-01", "other_jlpt": "OpenJLPT fixture", "review_pool": audit, "scenarios": []}
    backend = PostgreSQLWordReview if args.postgres else WordReview
    for levels in (LEVELS, ["N5"]):
        for fresh in (1, 0):
            test = backend()
            progress = {"backend": backend.backend, "levels": levels, "fresh_start": fresh, "finished": False}
            result["scenarios"].append(progress)

            def checkpoint(days):
                progress["days"] = days
                if len(days) == 7 or len(days) % 5 == 0:
                    print(f"{backend.backend} levels={levels} fresh={fresh} checked_days={len(days)}", file=sys.stderr, flush=True)
                    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            try:
                test.setUp()
                try:
                    scenario = simulate_history(test, history, rows, levels, fresh, args.days, checkpoint)
                except Exception:
                    print(test.output.getvalue()[-6500:], file=sys.stderr)
                    raise
            finally:
                test.doCleanups()
            progress.update(scenario)
            print(f"{backend.backend} levels={levels} fresh={fresh} completed={sum(d.get('saved', False) for d in scenario['days'])}", flush=True)
            args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
