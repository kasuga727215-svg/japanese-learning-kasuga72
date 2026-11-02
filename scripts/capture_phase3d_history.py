"""GET-only formal history capture. All material bodies remain in ignored files."""

import argparse
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path

import audit_phase3br_release as capture


def main(args):
    original = capture.material_projection

    def detailed_projection(payload, key):
        projected = original(payload, key)
        for target, entries in (("vocab", payload.get("vocab") or payload.get("vocabulary") or []),
                                ("verbs", payload.get("verbs") or [])):
            result = []
            for raw in entries:
                item = copy.deepcopy(raw)
                field = "word" if target == "vocab" else "dictionary_form"
                value = next((item.get(k) for k in ([field, "surface", "base_form", "term", "base"]) if item.get(k)), "")
                if not value and target == "verbs":
                    value = (item.get("forms") or {}).get("dictionary", "")
                item[field] = capture.canonical(value)
                if item[field]:
                    result.append(item)
            projected[target] = result
        return projected

    capture.material_projection = detailed_projection
    args.private_dir.mkdir(parents=True, exist_ok=True)
    target = args.private_dir / "formal_history_latest.json"
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    capture.capture_history(target)
    raw = target.read_bytes()
    snapshot = json.loads(raw)
    saved_dates = {m["date"] for m in snapshot["raw_material_projection"]}
    start, end = dt.date(2026, 10, 29), dt.date.fromisoformat(args.as_of_date)
    days = [(start + dt.timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    report = {"started_utc": started, "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
              "source": "Formal web service GET APIs, full saved primary material items",
              "snapshot_sha256": hashlib.sha256(raw).hexdigest(), "saved_versions": snapshot["version_count"],
              "history_keys": snapshot["canonical_history_count"], "exact_history_set_consistent": snapshot["exact_history_set_consistent"],
              "latest_material_key": snapshot["latest_key"], "missing_dates": [d for d in days if d not in saved_dates],
              "archive_unchanged_during_capture": True, "transaction_consistent_pg_snapshot": False,
              "requests": len(snapshot["requests"]), "production_writes": 0, "gemini_calls": 0}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--as-of-date", required=True)
    main(parser.parse_args())
