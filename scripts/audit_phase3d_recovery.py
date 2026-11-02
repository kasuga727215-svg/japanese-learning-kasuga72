"""Reproducible capacity/review artefacts, not a production data repair."""

import argparse
import hashlib
import json
from pathlib import Path

from audit_phase3c import load_snapshot
from audit_phase3d_sources import dictionary_index
from services.lexical_evidence import identity_options

UPSTREAM_SHA = "cbb221c9a3a92108fcd02fb088d9afacc70bc8c96570d5730425de0a49dad5f3"
UPSTREAM_URL = "https://github.com/evanclan/OpenJLPT/blob/bf4e1eecd5d11406aaecdee910464507aef7fcdc/data/json/vocab/n5.json"


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def review_phone_history(snapshot, dictionary):
    index = dictionary_index(dictionary)
    entry = next(e for e in index["掛ける"] if e["id"] == "1207610")
    records = [{"material_key": m["material_key"], "item_type": kind,
                "record_sha256": fingerprint(row), "saved_item": row}
               for m in snapshot["raw_material_projection"] for kind in ("vocab", "verbs") for row in m[kind]
               if (row.get("word") or row.get("dictionary_form")) == "掛ける"]
    # This is a review request, not inferred permission to change history identity.
    # Every saved occurrence is retained so a reviewer can check coverage.
    return {"candidate": "かける", "reading": "かける", "source_gloss": "to call by phone",
            "source_identity": identity_options({"surface": "かける", "jlpt_level": "N5"}),
            "dictionary_entry": entry["id"], "proposed_history_sense": 1,
            "history_sense_glosses": [g["text"] for g in entry["sense"][0]["gloss"]],
            "proposed_candidate_sense": 4,
            "candidate_sense_glosses": [g["text"] for g in entry["sense"][3]["gloss"]],
            "records": records, "coverage_count": len(records),
            "approval": "PENDING_MANUAL_APPROVAL", "runtime_identity_override": False,
            "warning": "Different senses do not authorize a global reading-based identity split or release the existing conservative alias guard."}


def unknown_review(details, upstream, index):
    by_word = {row["word"]: row for row in upstream}
    by_id = {entry["id"]: entry for entries in index.values() for entry in entries}
    result = []
    for row in details:
        if not row["new_reason"].startswith("classifier_unknown:") or "identity" in row["new_reason"]:
            continue
        source = by_word.get(row["surface"])
        entries = [e for e in index.get(row["surface"], []) if source and e["id"] == str(source.get("jmdict_id"))]
        exact_surface = bool(entries)
        if not entries and source and str(source.get("jmdict_id")) in by_id:
            entries = [by_id[str(source["jmdict_id"])]]
        dictionary_evidence = [{"entry_id": e["id"], "sense": number,
                                "pos": sense["partOfSpeech"], "glosses": [g["text"] for g in sense["gloss"]]}
                               for e in entries for number, sense in enumerate(e["sense"], 1)]
        result.append({"surface": row["surface"], "runtime_reason": row["new_reason"],
                       "upstream_pos": source.get("pos") if source else None,
                       "upstream_reading": source.get("reading") if source else None,
                       "dictionary_entry": source.get("jmdict_id") if source else None,
                       "source_meanings": source.get("meanings") if source else None,
                       "dictionary_evidence": dictionary_evidence,
                       "dictionary_surface_match": exact_surface,
                       "dictionary_headwords": sorted({k["text"] for e in entries for k in e["kanji"] + e["kana"]}),
                       "verb_admission": False,
                       "review": ("not_dictionary_form_verb" if exact_surface else
                                  "source_links_stem_not_exact_form" if source else
                                  "unresolved_construction_not_a_single_lexeme")})
    return result


def main(args):
    load_snapshot(args.pool)
    history = json.loads(args.history.read_text(encoding="utf-8"))
    assert history["exact_history_set_consistent"]
    details = json.loads(args.row_audit.read_text(encoding="utf-8"))
    raw = args.upstream.read_bytes()
    if hashlib.sha256(raw).hexdigest() != UPSTREAM_SHA:
        raise ValueError("Unreviewed OpenJLPT version")
    review = review_phone_history(history, args.dictionary)
    args.private_dir.mkdir(parents=True, exist_ok=True)
    (args.private_dir / "phone_sense_review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # No candidate passes the import gate in this audit. Empty means no SQL and
    # no misleading import/rollback PASS; any future list needs separate approval.
    plan = {"version": "phase3d-reviewed-import-v1", "approved": False, "candidates": [],
            "reason": "No net-new candidate with complete N5 sense, POS, license and history evidence",
            "production_apply_allowed": False, "requires_separate_approval": True}
    args.report_dir.mkdir(parents=True, exist_ok=True)
    (args.report_dir / "proposed_import.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    unknown = unknown_review(details, json.loads(raw), dictionary_index(args.dictionary))
    available = [r["surface"] for r in details if not r["new_reason"]]
    public = {"basis_commit": "71fb3be1f36d030bff13f9400806ca70f6121311",
              "formal_pool_export_date": "2026-11-01", "history_capture": "2026-11-02 GET-only, not a single PostgreSQL transaction snapshot",
              "runtime_safe_unused_N5_verbs": available, "runtime_safe_unused_count": len(available),
              "unknown_after_history": unknown, "recovered_unknown_verbs_this_phase": 0,
              "upstream_source": UPSTREAM_URL, "upstream_sha256": UPSTREAM_SHA,
              "attribution": "OpenJLPT contributors + EDRDG JMdict, CC BY-SA 4.0; pinned revisions recorded above and in source qualification",
              "phone_review": {k: v for k, v in review.items() if k != "records"},
              "seven_day_primary_deficit": max(0, 7 - len(available)),
              "thirty_day_primary_deficit": max(0, 30 - len(available)),
              "reserve_shortage_is_not_primary_shortage": True,
              "production_web_logs": "NOT VERIFIED - user chose source audit without Render login",
              "formal_pool_changed_since_export": "NOT VERIFIED - no direct PostgreSQL readonly access",
              "formal_other_level_inventory": "NOT VERIFIED",
              "production_import_rows": 0, "real_gemini_calls": 0, "deployment": "NOT AUTHORIZED",
              "release": "NOT READY"}
    (args.report_dir / "recovery_review.json").write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: public[k] for k in ("runtime_safe_unused_N5_verbs", "recovered_unknown_verbs_this_phase", "seven_day_primary_deficit", "release")}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("pool", "history", "row-audit", "dictionary", "upstream", "private-dir", "report-dir"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    main(parser.parse_args())
