"""Formal N5 snapshot/history capacity, real isolated stores, no Gemini network."""

import argparse
import contextlib
import datetime as dt
import io
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

from test_phase3e_review import ReviewPolicy, PostgreSQLReviewPolicy
from test_daily_fresh_generation import LEVELS, app
from audit_phase3c import install, load_snapshot
from services.n5_verb_review import select_review


def complete(h, job, steps):
    maximum = 0
    for step in steps:
        for _ in range(100):
            started = time.perf_counter()
            result, code = app.run_gemini_daily_fresh_pack(job["job_id"], step["pack_type"])
            maximum = max(maximum, time.perf_counter()-started)
            assert code == 200
            if not result.get("ok"):
                return result, maximum
            if not result.get("continue_same_step"):
                break
        else:
            raise AssertionError("unbounded microstep loop")
    return app.finalize_gemini_generation_job(job["job_id"])[0], maximum


def run(rows, snapshot, days, postgres, initial_fresh):
    fixture = (PostgreSQLReviewPolicy if postgres else ReviewPolicy)("test_02_complete_scan_uses_real_saved_review")
    fixture.setUp()
    try:
        h = fixture.h
        install(h, rows, snapshot)
        original_history = set(snapshot["history_keys"])
        pool = select_review(app.n5_review_saved_materials(), "2026-11-02", 100)
        warmup = None
        if initial_fresh == 0:
            job, steps = h.job(LEVELS, "2026-11-01")
            warmup, _ = complete(h, job, steps)
            assert warmup["ok"] and warmup["learning_counts"]["verb_review"] == 0
        previous = app.gemini_bank_material_history_keys_for_item_type("verb")
        records, review_dates = [], {}
        for index in range(days):
            day = (dt.date(2026, 11, 2) + dt.timedelta(days=index)).isoformat()
            before, calls_before = len(h.saved), len(h.calls)
            job, steps = h.job(LEVELS, day)
            result, maximum = complete(h, job, steps)
            record = {"day": day, "ok": result.get("ok"), "error": result.get("error"),
                      "mock_calls": len(h.calls)-calls_before, "max_microstep_seconds": round(maximum, 3),
                      "history_count_before": len(previous)}
            if result.get("ok"):
                material = app.material_by_key(result["material_key"])
                counts = material["metadata"]["learning_counts"]
                assert [len(material[k]) for k in ("vocabulary", "verbs", "grammar_points")] == [8, 5, 5]
                assert Counter(v["jlpt_level"] for v in material["verbs"]) == dict.fromkeys(LEVELS, 1)
                assert Counter(v["jlpt_level"] for v in material["grammar_points"]) == dict.fromkeys(LEVELS, 1)
                assert material["metadata"]["fallback_count"] == {"word": 0, "verb": 0, "grammar": 0}
                fresh_keys = {app.normalize_vocab_key(v["word"]) for v in material["vocabulary"]}
                fresh_keys |= {app.normalize_vocab_key(v["dictionary_form"]) for v in material["verbs"] if v.get("learning_mode") != "review"}
                assert not (fresh_keys & previous)
                record["learning_counts"] = counts
                record["review_intervals"] = []
                for v in material["verbs"]:
                    if v.get("learning_mode") != "review":
                        continue
                    assert v["jlpt_level"] == "N5" and v["source_material_id"]
                    identity = v["lexical_identity"]
                    if identity in review_dates:
                        interval = (dt.date.fromisoformat(day)-review_dates[identity]).days
                        record["review_intervals"].append(interval)
                        assert interval >= 7 or v["interval_relaxed"]
                    review_dates[identity] = dt.date.fromisoformat(day)
                current = app.gemini_bank_material_history_keys_for_item_type("verb")
                assert original_history <= current and previous <= current
                previous = current
                assert len(h.saved) == before+1
            else:
                assert len(h.saved) == before
            record["history_count_after"] = len(previous)
            record["distinct_review_senses_so_far"] = len(review_dates)
            records.append(record)
            print(f"capacity backend={fixture.backend} initial_fresh={initial_fresh} day={index+1}/{days} ok={bool(result.get('ok'))}", file=sys.stderr, flush=True)
        return {"backend": fixture.backend, "days": days, "initial_fresh_N5": initial_fresh,
                "review_pool_verified_saved_senses": pool["eligible_count"],
                "warmup_consumed_real_fresh_in_isolation": initial_fresh == 0,
                "successful_days": sum(bool(r["ok"]) for r in records), "daily": records,
                "history_source": "latest captured saved formal materials", "N5_pool_source": "SHA-verified formal N5 export",
                "other_levels_source": "public fixture, NOT formal N1-N4 inventory", "real_gemini_calls": 0,
                "release_scope": "isolated integration, not formal Render acceptance"}
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pool", type=Path, required=True)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--backend", choices=["sqlite", "postgres"], required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--days", type=int, nargs="+", default=[7, 30])
    parser.add_argument("--initial-fresh", type=int, nargs="+", choices=[0, 1], default=[1, 0])
    args = parser.parse_args()
    rows = load_snapshot(args.pool)
    snapshot = json.loads(args.history.read_text(encoding="utf-8"))
    assert snapshot["exact_history_set_consistent"]
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        result = [run(rows, snapshot, days, args.backend == "postgres", fresh) for fresh in args.initial_fresh for days in args.days]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps([{k: r[k] for k in ("backend", "days", "initial_fresh_N5", "successful_days", "review_pool_verified_saved_senses")} for r in result], indent=2))
