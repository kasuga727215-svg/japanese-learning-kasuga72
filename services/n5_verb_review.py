"""N5 review is saved-history-backed learning, never fresh or bank fallback."""

import datetime as dt
import hashlib
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from services.lexical_evidence import manifest, normalize, reading_key, text_digest

POLICY_VERSION = "n5-fresh-review-v1"
ALIGNMENTS = Path(__file__).resolve().parents[1] / "data/n5_review_alignments.json"
MIN_INTERVAL_DAYS = 7


def meaning_parts(value):
    text = normalize(value)
    text = re.sub(r"[()（）]", "", text)
    return {part.strip() for part in re.split(r"[、，,;/／；]+", text) if part.strip()}


@lru_cache(maxsize=1)
def senses():
    source = manifest()
    data = json.loads(ALIGNMENTS.read_text(encoding="utf-8"))
    if data["evidence_manifest_version"] != source["version"]:
        raise ValueError("review_evidence_version_mismatch")
    result = []
    for alignment in data["alignments"]:
        row = source["by_surface"][alignment["source_surface"]]
        matches = [m for m in row["matches"] if m["sense"] == alignment["sense"] and m["status"] == "verified_verb"]
        if len(matches) != 1:
            raise ValueError("review_sense_not_uniquely_attested")
        match = matches[0]
        identity = f"jmdict:{source['dictionary_sha256']}:{match['entry_id']}:{match['sense']}:{match['reading']}"
        result.append({**alignment, "lexical_identity": identity, "reading": match["reading"],
                       "verb_group": 2 if "v1" in match["pos"] else 3 if "vk" in match["pos"] else 1,
                       "lemma": alignment["source_surface"], "aliases": match["aliases"],
                       "entry_id": match["entry_id"], "sense": match["sense"],
                       "source_sense": row["source_gloss"], "dictionary_gloss": match["sense_glosses"],
                       "evidence_version": data["version"], "evidence_fingerprint": text_digest(ALIGNMENTS),
                       "source_manifest_sha256": source["fingerprint"]})
    return result


def identify(item):
    """Require attested spelling, reading AND reviewed meaning; no sound merging."""
    surface = normalize(item.get("dictionary_form") or item.get("surface") or item.get("d") or item.get("word"))
    reading = reading_key(item.get("reading_hiragana") or item.get("reading") or item.get("r"))
    meanings = meaning_parts(item.get("meaning_zh") or item.get("meaning") or item.get("m"))
    matches = [s for s in senses() if surface in s["aliases"] and reading == reading_key(s["reading"])
               and meanings and meanings <= set(s["accepted_zh"])]
    return matches[0] if len(matches) == 1 else None


def blocked_identities(candidates):
    blocked = set()
    for candidate in candidates:
        surface = normalize(candidate.get("d") or candidate.get("w") or candidate.get("surface") or candidate.get("dictionary_form"))
        proof = (candidate.get("classification_evidence") or {}).get("source_sense_evidence") or {}
        matches = proof.get("matches") or []
        for sense in senses():
            if surface not in sense["aliases"]:
                continue
            # Distinct attested senses stay distinct. Unresolved same-spelling
            # daily candidates are conservatively not paired with this review.
            if not matches or any(m["entry_id"] == sense["entry_id"] and m["sense"] == sense["sense"] for m in matches):
                blocked.add(sense["lexical_identity"])
    return blocked


def select_review(materials, material_date, count, excluded=(), minimum_interval=MIN_INTERVAL_DAYS):
    target = dt.date.fromisoformat(material_date)
    learned = {}
    reviews = Counter()
    last_review = {}
    last_exposure = {}
    seen_dates = set()
    rejected = Counter()
    for material in materials:
        key, day = material.get("material_key"), material.get("date")
        if not key or not day:
            continue
        day = dt.date.fromisoformat(day)
        if day > target:
            continue
        for raw in material.get("verbs") or []:
            if (raw.get("jlpt_level") or raw.get("level")) != "N5":
                continue
            evidence = identify(raw)
            if not evidence:
                rejected["unresolved_saved_sense"] += 1
                continue
            identity = evidence["lexical_identity"]
            last_exposure[identity] = max(last_exposure.get(identity, dt.date.min), day)
            if day == target:
                excluded = set(excluded) | {identity}
            mode = raw.get("learning_mode", "fresh")
            if mode == "review":
                state_key = (day, identity)
                if state_key not in seen_dates:
                    reviews[identity] += 1
                    last_review[identity] = max(last_review.get(identity, dt.date.min), day)
                    seen_dates.add(state_key)
                continue
            # Only genuine saved N5 verb items can establish learned status.
            previous = learned.get(identity)
            if previous is None or (day, key) < (previous["day"], previous["key"]):
                learned[identity] = {"item": raw, "evidence": evidence, "key": key, "day": day}
    candidates = []
    for identity, record in learned.items():
        if identity in excluded:
            continue
        evidence = record["evidence"]
        last = last_review.get(identity)
        last_seen = last_exposure[identity]
        interval_ok = (target - last_seen).days >= minimum_interval
        item = record["item"]
        candidate = {"d": item.get("dictionary_form") or item.get("surface") or item.get("d"),
                     "level": "N5", "jlpt_level": "N5", "part_of_speech": "動詞",
                     "source": "saved_material_n5_review", "reading_hiragana": evidence["reading"],
                     "normalized_key": normalize(item.get("dictionary_form") or item.get("surface") or item.get("d")),
                     "learning_mode": "review", "review_evidence": evidence,
                     "verb_group": evidence["verb_group"],
                     "lexical_identity": identity, "source_material_id": record["key"],
                     "source_material_date": record["day"].isoformat(), "review_count": reviews[identity],
                     "last_reviewed_at": last.isoformat() if last else None,
                     "last_seen_at": last_seen.isoformat(),
                     "review_reason": "verified_fresh_supply_insufficient",
                     "interval_reason": "review_pool_below_minimum_interval" if not interval_ok else "",
                     "interval_relaxed": not interval_ok}
        candidates.append((not interval_ok, last or dt.date.min, reviews[identity], identity, candidate))
    candidates.sort(key=lambda row: row[:4])
    selected = [row[-1] for row in candidates[:count]]
    return {"items": selected, "eligible_count": len(candidates), "learned_identities": len(learned),
            "rejected": dict(rejected), "interval_relaxed_count": sum(c["interval_relaxed"] for c in selected),
            "policy_version": POLICY_VERSION, "material_date": material_date}


def validate_output(payload, candidate):
    evidence = identify(payload)
    expected = candidate.get("review_evidence") or {}
    return bool(evidence and evidence["lexical_identity"] == candidate.get("lexical_identity")
                and evidence["evidence_fingerprint"] == expected.get("evidence_fingerprint")
                and normalize(payload.get("dictionary_form") or payload.get("d") or payload.get("surface")) == normalize(candidate.get("d")))


def review_metadata(candidate, material_date):
    return {key: candidate.get(key) for key in ("lexical_identity", "source_material_id", "source_material_date",
                                               "review_reason", "last_reviewed_at", "last_seen_at", "interval_relaxed", "interval_reason")} | {
        "learning_mode": "review", "review_label": "複習動詞", "material_date": material_date,
        "review_count": int(candidate.get("review_count") or 0) + 1,
        "source_sense": candidate["review_evidence"], "policy_version": POLICY_VERSION}
