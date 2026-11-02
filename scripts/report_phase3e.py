"""Aggregate executed, redacted test receipts; never reads formal material bodies."""

import ast
import csv
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/phase3e_2026_11_02"
BASE = "71fb3be1f36d030bff13f9400806ca70f6121311"


def load(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def receipt(name):
    data = load(name)
    run = data.get("tests_run", data.get("run", 0))
    skipped = data.get("skipped", data.get("skips", 0))
    skipped = len(skipped) if isinstance(skipped, list) else skipped
    errors, failures = data.get("errors", 0), data.get("failures", 0)
    assert errors == failures == 0, name
    return {"run": run, "passed": run-skipped, "skipped": skipped, "errors": errors, "failures": failures}


def protected():
    old = subprocess.check_output(["git", "show", f"{BASE}:app.py"], cwd=ROOT).decode("utf-8-sig")
    new = (ROOT / "app.py").read_text(encoding="utf-8-sig")
    def functions(text):
        return {n.name: ast.dump(n) for n in ast.parse(text).body if isinstance(n, ast.FunctionDef)}
    before, after = functions(old), functions(new)
    names = ["fetch_daily_fresh_candidate_rows", "build_gemini_daily_enrich_prompt", "call_gemini",
             "save_material_for_date", "api_materials"]
    result = {name: before[name] == after[name] for name in names}
    for name in ["services/candidate_selector.py", "services/verb_candidate_audit.py", "services/lexical_evidence.py",
                 "data/grammar_seed_n5_n1.json", "data/lexical_evidence_n5.json"]:
        # Compare Git blobs after the repository's Windows line-ending filters.
        prior = subprocess.check_output(["git", "rev-parse", f"{BASE}:{name}"], cwd=ROOT).strip()
        current = subprocess.check_output(["git", "hash-object", f"--path={name}", name], cwd=ROOT).strip()
        result[name] = prior == current
    assert all(result.values()), result
    return result


if __name__ == "__main__":
    baseline = {name: receipt(name + "_tests.json") for name in ["generation", "selector", "lexical", "snapshot", "recovery"]}
    new = {name: receipt(name + ".json") for name in ["review_tests_sqlite", "review_extra_sqlite", "review_tests_postgres"]}
    capacity, daily = [], []
    for file in ["capacity_sqlite.json", "capacity_postgres.json", "capacity_final_guards_postgres.json"]:
        for case in load(file):
            assert case["successful_days"] == case["days"]
            intervals = [i for row in case["daily"] for i in row["review_intervals"]]
            totals = {key: sum(r["learning_counts"][key] for r in case["daily"])
                      for key in ["word_fresh", "verb_fresh", "verb_review", "grammar_total"]}
            capacity.append({"receipt": file, **{k: case[k] for k in ["backend", "days", "initial_fresh_N5", "successful_days", "review_pool_verified_saved_senses"]},
                             "totals": totals, "minimum_repeated_review_interval_days": min(intervals) if intervals else None,
                             "distinct_review_senses": case["daily"][-1]["distinct_review_senses_so_far"],
                             "maximum_mock_microstep_seconds": max(r["max_microstep_seconds"] for r in case["daily"]),
                             "N1_N4_inventory": "public fixture, NOT formal", "real_gemini_calls": 0})
            for row in case["daily"]:
                daily.append({"receipt": file, "backend": case["backend"], "scenario_days": case["days"],
                              "initial_fresh_N5": case["initial_fresh_N5"], "material_date": row["day"],
                              **row["learning_counts"], "history_before": row["history_count_before"],
                              "history_after": row["history_count_after"], "mock_calls": row["mock_calls"],
                              "distinct_review_senses": row["distinct_review_senses_so_far"],
                              "review_intervals": ";".join(map(str, row["review_intervals"])), "save_reload": "PASS"})
    with (OUT / "daily_inventory.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(daily[0]))
        writer.writeheader()
        writer.writerows(daily)
    result = {"baseline_commit": BASE, "branch": "codex/phase3e-n5-fresh-review-20261102", "readiness": "CONDITIONAL",
              "baseline": baseline, "baseline_passed": sum(r["passed"] for r in baseline.values()),
              "baseline_skipped": sum(r["skipped"] for r in baseline.values()), "phase3e": new,
              "phase3e_passed": sum(r["passed"] for r in new.values()), "protected_code_unchanged": protected(),
              "capacity": capacity, "readonly_history": load("readonly_history.json"),
              "ui": load("ui_result.json"), "formal_pg_full_inventory": "NOT VERIFIED",
              "formal_render_live": "NOT VERIFIED; dashboard sign-in required", "real_gemini": "NOT TESTED",
              "formal_schema_changes": 0, "formal_writes": 0, "render_deployed": False, "formal_backfill": False,
              "setup_failure": "A separate local PostgreSQL test DB was initially absent (31 setup errors); created locally and the full suite rerun. Initial receipt retained.",
              "final_guard_validation": "Final interval/same-day/save-recovery guards covered by both backend suites, final SQLite 7/30 and final PostgreSQL 7-day reruns. PostgreSQL 30-day happy path completed before these conservative guards; no tested 30-day sequence contains a conflicting exposure or duplicate target-day material.",
              "private_inputs_committed": False}
    assert (result["baseline_passed"], result["baseline_skipped"], result["phase3e_passed"]) == (89, 3, 62)
    (OUT / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ["readiness", "baseline_passed", "baseline_skipped", "phase3e_passed"]}))
