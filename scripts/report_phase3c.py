"""Summarize executed reports, without copying production rows or material bodies."""

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/phase3c_2026_11_01"


def main(report=REPORT, supply_name="supply_tests.json", baseline="3c6b2a6e08364b3bc11c90aced1f81ff47139a41", extra_tests=()):
    reports = {name: json.loads((report / f"{name}_tests.json").read_text(encoding="utf-8"))
               for name in ("generation", "selector", "lexical", "snapshot", *extra_tests)}
    results = {}
    for name, data in reports.items():
        skipped = data.get("skipped", data.get("skips", 0))
        skipped = len(skipped) if isinstance(skipped, list) else skipped
        run = data.get("tests_run", data.get("run"))
        results[name] = {"run": run, "passed": run - skipped - data["failures"] - data["errors"],
                         "failed": data["failures"], "errors": data["errors"], "skipped": skipped}
    supply = json.loads((report / supply_name).read_text(encoding="utf-8"))
    summary = {"baseline": baseline, "readiness": "NOT READY",
               "snapshot_sha256": supply["snapshot_sha256"], "available_verified_fresh_N5_verbs": supply["available_count"],
               "regression": results, "tests_passed": sum(r["passed"] for r in results.values()),
               "tests_skipped": sum(r["skipped"] for r in results.values()),
               "capacity": [{k: r[k] for k in ("backend", "days", "successful_days", "capacity_acceptance")}
                            for r in supply["supply"]],
               "capacity_scope": "Formal N5 export + saved formal history; other JLPT levels are public fixtures, not formal inventories",
               "formal_postgres_live_inventory": "NOT VERIFIED; no direct read-only DSN",
               "formal_live_commit": "NOT VERIFIED; last known user-provided deployed baseline 69207c2",
               "real_gemini_calls": 0, "formal_writes": 0, "formal_backfill": False, "render_deployed": False}
    (report / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rows = []
    for scenario in supply["supply"]:
        for day in scenario["daily"]:
            rows.append({"backend": scenario["backend"], "horizon": scenario["days"], "day": day["day"], "ok": day["ok"],
                         "error": day["error"], "mock_calls": day["mock_calls"],
                         **{f"before_{key}": value for key, value in day["inventory_before"].items()},
                         **{f"after_{key}": value for key, value in day["inventory_after"].items()}})
    with (report / "daily_inventory.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report-dir", type=Path, default=REPORT)
    parser.add_argument("--supply-name", default="supply_tests.json")
    parser.add_argument("--baseline", default="3c6b2a6e08364b3bc11c90aced1f81ff47139a41")
    parser.add_argument("--extra-tests", nargs="*", default=[])
    args = parser.parse_args()
    main(args.report_dir, args.supply_name, args.baseline, args.extra_tests)
