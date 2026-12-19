"""Replay the N5 word incident from isolated source and saved-history snapshots."""

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import types
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from audit_phase3c import install, load_snapshot
from test_daily_fresh_generation import app
from test_phase3e_review import PostgreSQLReviewPolicy, ReviewPolicy

DAY = "2026-12-18"
BASE = "5b1fd48fca8455bae8928dac81dca970779cdb89"
# Reconstructed response fixtures, not a claim to have the provider's raw output.
WORDS = {
    "その": ("その", "那個", "連體詞", "その本を読みます。", "我讀那本書。"),
    "どの": ("どの", "哪一個", "連體詞", "どの本が好きですか。", "你喜歡哪本書？"),
    "小さな": ("ちいさな", "小的", "連體詞", "小さな家です。", "是一間小房子。"),
    "同じ": ("おなじ", "相同的", "連體詞", "同じ本を買いました。", "買了同一本書。"),
    "零": ("れい", "零", "名詞", "零から始めます。", "從零開始。"),
    "廊下": ("ろうか", "走廊", "名詞", "廊下を歩きます。", "走過走廊。"),
    "六": ("ろく", "六", "名詞", "六を選びます。", "選六。"),
    "六つ": ("むっつ", "六個", "名詞", "六つあります。", "有六個。"),
    "六日": ("むいか", "六日", "名詞", "六日に会います。", "六日見面。"),
    "話": ("はなし", "談話", "名詞", "話を聞きます。", "聽人說話。"),
}


def baseline_pos_contract():
    root = Path(__file__).resolve().parents[1]
    path = f"{BASE}:services/verb_candidate_audit.py"
    source = subprocess.check_output(["git", "show", path], cwd=root).decode("utf-8")
    module = types.ModuleType("incident_baseline_classifier")
    exec(compile(source, path, "exec"), module.__dict__)
    return module.pos_contract


def drive(job, steps, finalize=True):
    jid = job["job_id"]
    payloads = [dict(job_id=jid, stage=step["stage"], pack_type=step["pack_type"]) for step in steps]
    if finalize:
        payloads.append({"job_id": jid, "stage": "finalize"})
    with app.app.test_client() as client:
        for payload in payloads:
            for _ in range(40):
                response = client.post("/api/generate/gemini-step", json=payload)
                assert response.status_code == 200
                data = response.get_json()
                if not data["ok"] or not data.get("continue_same_step"):
                    break
            else:
                raise AssertionError("unexpected number of micro-steps")
            if not data["ok"]:
                return data
    return data


def replay(rows, snapshot, postgres, mode):
    fixture = (PostgreSQLReviewPolicy if postgres else ReviewPolicy)("test_02_complete_scan_uses_real_saved_review")
    try:
        fixture.setUp()
        h = fixture.h
        install(h, rows, snapshot)
        prior = {m["material_key"]: m for m in app.n5_review_saved_materials()}
        assert not any(m["date"] == DAY for m in prior.values()), "target day already saved in replay history"
        history = app.gemini_bank_material_history_keys_for_item_type("word")
        calls, rejected = [], []

        def enrich(prompt, **kwargs):
            payload = json.JSONDecoder().raw_decode(prompt.split("Input candidates: ", 1)[1])[0]
            if "w" not in payload["items"][0]:
                return h.gemini(prompt, **kwargs)
            result = []
            for item in payload["items"]:
                surface = item["w"]
                assert item["level"] == "N5" and surface in WORDS
                calls.append(surface)
                reading, meaning, pos, example, zh = WORDS[surface]
                if mode in {"reserve", "baseline", "cache_reuse"} and surface == "どの" and not rejected:
                    rejected.append(surface)
                    example, zh = "どのが好きですか。", "你喜歡哪一個？"
                result.append([surface, reading, meaning, pos, example, zh])
            return json.dumps({"items": result}, ensure_ascii=False)

        job, steps = h.job(["N5"], DAY)
        selected = app.gemini_daily_fresh_steps(job)
        assert selected[0]["quota_by_level"] == {"N5": 8}
        pos = baseline_pos_contract() if mode in {"baseline", "cache_reuse"} else app.pos_contract
        with patch.object(app, "call_gemini", enrich), patch.object(app, "pos_contract", pos):
            result = drive(job, steps, finalize=mode != "preexisting_bad_batch")
        jid = job["job_id"]
        initial_summary = app.gemini_daily_batch_summary(jid)
        initial_calls = len(calls)
        if mode in {"baseline", "cache_reuse"}:
            assert not result["ok"] and result["error"] == "fresh_generation_incomplete", result
            assert result["missing"] == ["word=2"] and initial_summary["word"] == {"N5": 6}, result
            assert app.load_gemini_generation_job(jid)["status"] == "failed"
            mock_calls = (len(h.calls), len(calls))
            assert not drive(job, steps)["ok"]
            assert (len(h.calls), len(calls)) == mock_calls
            assert {m["material_key"]: m for m in app.n5_review_saved_materials()} == prior
            if mode == "baseline":
                return {"mode": mode, "expected_failure": "fresh_generation_incomplete:word=2",
                        "word_bank": initial_summary["word"], "failed_job_replay_no_calls_or_save": True}
            old_rows = h.sql("SELECT normalized_key FROM gemini_item_bank WHERE item_type='word' AND daily_batch_id=?", [jid])
            old_keys = {row["normalized_key"] for row in old_rows}
            bad = app.gemini_bank_item_from_payload("word", {
                "w": "どの", "r": "どの", "m": "哪一個", "p": "連體詞",
                "ex": "どのが好きですか。", "ex_zh": "你喜歡哪一個？",
            }, "N5")
            assert app.upsert_gemini_bank_items([bad], daily_batch_id=jid)["inserted"] == 1
            candidate = app.build_daily_fresh_candidate_payload({"surface": "どの"}, "word", "N5")
            before_cache = h.sql("SELECT * FROM gemini_item_bank WHERE item_type='word' AND normalized_key=?", ["どの"])
            assert app.tag_existing_bank_cache_item_for_daily_batch("word", candidate, daily_batch_id="audit")["cache_invalid"] == 1
            assert h.sql("SELECT * FROM gemini_item_bank WHERE item_type='word' AND normalized_key=?", ["どの"]) == before_cache
            calls.clear()
            job, steps = h.job(["N5"], DAY)
            with patch.object(app, "call_gemini", enrich):
                result = drive(job, steps)
            assert result["ok"], result
            assert not old_keys.intersection(calls), (old_keys, calls)
            assert calls.count("どの") == 1
            assert "[bank-cache] invalid item_type=word key=どの" in fixture.output.getvalue()
        if mode == "preexisting_bad_batch":
            bad = app.gemini_bank_item_from_payload("word", {
                "w": "どの", "r": "どの", "m": "哪一個", "p": "連體詞",
                "ex": "どのが好きですか。", "ex_zh": "你喜歡哪一個？",
            }, "N5")
            h.sql("UPDATE gemini_item_bank SET payload_json=? WHERE item_type='word' AND daily_batch_id=? AND normalized_key=?",
                  (bad["payload_json"], jid, "どの"))
            before_calls = len(calls), len(h.calls)
            with patch.object(app, "call_gemini", side_effect=AssertionError("finalize must not call Gemini")):
                result = drive(job, [])
            assert not result["ok"] and "invalid_word_content_before_save" in app.load_gemini_generation_job(jid)["error_message"]
            assert (len(calls), len(h.calls)) == before_calls
            assert {m["material_key"]: m for m in app.n5_review_saved_materials()} == prior
            assert not h.sql("SELECT id FROM gemini_item_bank WHERE daily_batch_id=? AND status='reserved'", (jid,))
            return {"mode": mode, "bad_legacy_row_not_saved": True, "reservation_released": True, "gemini_calls": 0}
        assert result["ok"], result
        key = result["material_key"]
        with app.app.test_client() as client:
            a = client.get("/api/materials", query_string={"material_key": key}).get_json()
            b = client.get("/api/materials", query_string={"material_key": key}).get_json()
        assert a == b and key == DAY + "-1"
        assert [len(a[k]) for k in ("vocabulary", "verbs", "grammar_points")] == [8, 5, 5]
        assert all(item["jlpt_level"] == "N5" for k in ("vocabulary", "verbs", "grammar_points") for item in a[k])
        assert a["metadata"]["fallback_count"] == {"word": 0, "verb": 0, "grammar": 0}
        words = {app.normalize_vocab_key(item["word"]) for item in a["vocabulary"]}
        assert all(app.n5_word_payload_error(item["word"], item["jlpt_level"], item) == "" for item in a["vocabulary"])
        fresh_verbs = {app.normalize_vocab_key(v["dictionary_form"]) for v in a["verbs"] if v.get("learning_mode") != "review"}
        assert len(words) == 8 and not (words & fresh_verbs or (words | fresh_verbs) & history)
        if mode == "reserve":
            assert rejected and set(rejected).isdisjoint(words) and len(calls) == 9
            assert "[word-replacement] use_reserve level=N5" in fixture.output.getvalue()
        else:
            assert {"その", "どの", "小さな", "同じ"} <= words
        assert len(calls) == (4 if mode == "cache_reuse" else 9 if mode == "reserve" else 8)
        if mode == "cache_reuse":
            assert len(words & old_keys) == 4
        mock_calls = (len(h.calls), len(calls))
        assert drive(job, steps)["already_done"]
        assert (len(h.calls), len(calls)) == mock_calls
        after = {m["material_key"]: m for m in app.n5_review_saved_materials()}
        assert after.keys() == prior.keys() | {key} and all(after[k] == m for k, m in prior.items())
        record = {"mode": mode, "saved": key, "counts": [8, 5, 5], "fallback": 0, "historical_duplicates": 0,
                  "word_mock_items": len(calls), "baseline_word_mock_items": initial_calls if mode == "cache_reuse" else None,
                  "same_level_replacement": mode == "reserve", "word_cache_reused": 4 if mode == "cache_reuse" else 0,
                  "readbacks_match": True, "repeat_no_calls_or_new_version": True}
        if mode == "fixed":
            next_day = (dt.date.fromisoformat(DAY) + dt.timedelta(days=1)).isoformat()
            next_job, next_steps = h.job(["N5"], next_day)
            with patch.object(app, "call_gemini", side_effect=AssertionError("insufficient stock must stop before Gemini")):
                shortfall = drive(next_job, next_steps)
            assert not shortfall["ok"] and shortfall["error"] == "classifier_uncertainty", shortfall
            assert any(row["level"] == "N5" and row["available"] == 2 for row in shortfall["missing"]), shortfall
            assert {m["material_key"]: m for m in app.n5_review_saved_materials()} == after
            record.update(next_day_available=2, next_day_error=shortfall["error"], next_day_gemini_calls=0)
        return record
    finally:
        fixture.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", type=Path, required=True)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--backend", choices=["sqlite", "postgres"], required=True)
    args = parser.parse_args()
    rows = load_snapshot(args.pool)
    raw = args.history.read_bytes()
    snapshot = json.loads(raw)
    assert snapshot["latest_key"] == (dt.date.fromisoformat(DAY) - dt.timedelta(days=1)).isoformat() + "-1"
    assert len(snapshot["raw_material_projection"]) == snapshot["version_count"]
    print(json.dumps({"backend": args.backend, "latest_history": snapshot["latest_key"], "versions": snapshot["version_count"],
                      "history_sha256": hashlib.sha256(raw).hexdigest(), "real_gemini_calls": 0}), flush=True)
    for mode in ("baseline", "fixed", "reserve", "cache_reuse", "preexisting_bad_batch"):
        print(json.dumps(replay(rows, snapshot, args.backend == "postgres", mode), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
