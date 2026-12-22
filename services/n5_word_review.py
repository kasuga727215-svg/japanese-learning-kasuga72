"""Verified, saved N5 words only. Review results never enter the fresh bank."""

import datetime as dt
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from services.lexical_evidence import manifest, normalize, reading_key, text_digest
from services.n5_word_example_guard import n5_word_payload_error
from services.verb_candidate_audit import DICTIONARY_VERSION, _nodes, classify_lexeme, pos_contract

POLICY_VERSION = "n5-word-fresh-review-v1"
ALIGNMENTS = Path(__file__).resolve().parents[1] / "data/n5_word_review_senses.txt"
MIN_INTERVAL = 7
RESERVE_LIMIT = 2
REVIEW_FIELDS = (
    "learning_mode", "review_label", "lexical_identity", "source_material_id", "source_material_date",
    "source_sense", "review_count", "last_reviewed_at", "last_seen_at", "review_reason",
    "policy_version", "interval_relaxed", "interval_reason",
)


def word_surface(item):
    return normalize(item.get("word") or item.get("w") or item.get("surface") or item.get("dictionary_form"))


def meanings(text):
    return {s.strip() for s in re.split(r"[、,;／/]+", normalize(text)) if s.strip()}


@lru_cache(maxsize=1)
def sense_index():
    source = manifest()
    lines = ALIGNMENTS.read_text(encoding="utf-8").splitlines()
    if lines[0] != "# dictionary_sha256=" + source["dictionary_sha256"]:
        raise ValueError("n5_word_review_evidence_version_mismatch")
    entries = defaultdict(list)
    for row in source["rows"]:
        if row["status"] == "verified_word":
            for match in row["matches"]:
                if match["status"] == "verified_word":
                    entries[f"{match['entry_id']}:{match['sense']}"].append((row, match))
    fingerprint = text_digest(ALIGNMENTS)
    index = defaultdict(dict)
    for line in lines[1:]:
        if not line or line.startswith("#"):
            continue
        sense, pos, zh = line.split("|")
        if not entries[sense] or pos_contract(pos) != "word" or not meanings(zh):
            raise ValueError("n5_word_review_alignment_invalid")
        for record, match in entries[sense]:
            reading = reading_key(match["reading"])
            identity = f"jmdict:{source['dictionary_sha256']}:{sense}:{reading}"
            evidence = {
                "lexical_identity": identity, "entry_id": match["entry_id"], "sense": match["sense"],
                "reading": reading, "pos": pos, "dictionary_pos": match["pos"], "meaning_zh": zh,
                "dictionary_gloss": match["sense_glosses"], "source_gloss": record["source_gloss"],
                "source_line": record["source_line"], "source_manifest_sha256": source["fingerprint"],
                "alignment_sha256": fingerprint, "unidic_version": DICTIONARY_VERSION,
                "aliases": sorted({normalize(a) for a in match["aliases"]}),
            }
            for alias in evidence["aliases"]:
                index[alias][identity] = evidence
    return index


_POS_ALIAS = {"連體詞": "連体詞", "形容動詞": "形状詞", "な形容詞": "形状詞", "い形容詞": "形容詞",
              "イ形容詞": "形容詞", "接續詞": "接続詞"}


def identify(item):
    surface = word_surface(item)
    pos = normalize(item.get("part_of_speech") or item.get("p"))
    pos = _POS_ALIAS.get(pos, pos)
    reading = reading_key(item.get("reading") or item.get("reading_hiragana") or item.get("r"))
    zh = meanings(item.get("meaning") or item.get("meaning_zh") or item.get("m"))
    if not reading or not zh or pos_contract(pos) != "word":
        return None
    matched = [
        e for e in sense_index().get(surface, {}).values()
        if reading == e["reading"] and pos == e["pos"] and zh <= meanings(e["meaning_zh"])
    ]
    if len(matched) != 1:
        return None
    proof = classify_lexeme(surface, reading, pos)
    if proof["reason"] == "dictionary_unavailable":
        raise ValueError("n5_word_review_dictionary_unavailable")
    return matched[0] if proof["status"] == "verified_word" else None


def example_valid(payload):
    surface = word_surface(payload)
    if n5_word_payload_error(surface, "N5", payload):
        return False
    jp = normalize(payload.get("example_sentence") or payload.get("ex"))
    zh = normalize(payload.get("example_translation_zh") or payload.get("ex_zh"))
    if (not jp or not zh or jp == zh or not re.search(r"[\u3041-\u30ff]", jp)
            or not re.search(r"[\u3400-\u9fff]", zh) or re.search(r"[\u3041-\u30ff]", zh)):
        return False
    tokens = _nodes(jp)
    # Match the actual word token rather than a substring in an unrelated word.
    reading = reading_key(payload.get("reading") or payload.get("reading_hiragana") or payload.get("r"))
    pos = normalize(payload.get("part_of_speech") or payload.get("p"))
    pos = _POS_ALIAS.get(pos, pos)
    return any(status == 0 and len(fields) > 11 and surface in {token, fields[10]}
               and reading in {reading_key(fields[6]), reading_key(fields[9]), reading_key(fields[11])}
               and fields[0] == pos
               for token, status, fields in tokens)


def verified_fresh_source(material, word):
    if word.get("learning_mode") == "fresh":
        return True
    if word.get("learning_mode") or word.get("source") != "gemini_bank_light":
        return False
    meta = material.get("metadata") or {}
    words = material.get("vocab") or material.get("vocabulary") or []
    job = meta.get("gemini_job_id")
    return (bool(job) and meta.get("daily_batch_id") == job and meta.get("generated_source") == "daily_fresh_jit"
            and meta.get("fallback_used") is False and (meta.get("fallback_count") or {}).get("word") == 0
            and (meta.get("daily_fresh_count") or {}).get("word") == len(words)
            and not any(w.get("learning_mode") == "review" for w in words))


def conflicting_identities(items):
    blocked = set()
    for item in items:
        options = sense_index().get(word_surface(item), {})
        if not options:
            continue
        if item.get("learning_mode") == "review":
            chosen = options.get(item.get("lexical_identity"))
            if chosen and chosen == item.get("source_sense"):
                blocked.add(chosen["lexical_identity"])
                continue
        evidence = identify(item) if item.get("meaning") or item.get("meaning_zh") else None
        if evidence:
            blocked.add(evidence["lexical_identity"])
            continue
        proof = (item.get("classification_evidence") or {}).get("source_sense_evidence") or {}
        matches = {(m["entry_id"], m["sense"]) for m in proof.get("matches", [])}
        blocked.update(identity for identity, e in options.items()
                       if not matches or (e["entry_id"], e["sense"]) in matches)
    return blocked


def identity_aliases(items):
    aliases = {word_surface(item) for item in items}
    blocked = conflicting_identities(items)
    for evidence in sense_index().values():
        for identity in blocked & evidence.keys():
            aliases.update(evidence[identity]["aliases"])
    return aliases - {""}


def conflicts_with_review(candidate, other_items):
    if candidate.get("learning_mode") != "review":
        return False
    return candidate.get("lexical_identity") in conflicting_identities(other_items)


def select_review(materials, material_date, count, *, shortage, blocked=(), blocked_surfaces=(), tracked=()):
    target = dt.date.fromisoformat(material_date)
    blocked = set(blocked)
    blocked_surfaces = set(blocked_surfaces)
    learned, exposures, reviews = {}, {}, defaultdict(set)
    rejected = Counter()
    for material in materials:
        key, date = material.get("material_key"), material.get("date")
        if not key or not date:
            continue
        day = dt.date.fromisoformat(date)
        if day > target:
            continue
        for word in material.get("vocab") or material.get("vocabulary") or []:
            if day == target:
                blocked_surfaces.add(word_surface(word))
                blocked.update(conflicting_identities([word]))
            if (word.get("jlpt_level") or word.get("level")) != "N5":
                continue
            e = identify(word)
            if not e:
                rejected["unverified_pos_reading_or_sense"] += 1
                continue
            identity = e["lexical_identity"]
            exposures[identity] = max(day, exposures.get(identity, dt.date.min))
            if day == target:
                continue
            if word.get("learning_mode") == "review":
                if word.get("lexical_identity") == identity:
                    reviews[identity].add(day)
                continue
            if not verified_fresh_source(material, word) or not saved_example_valid(
                word_surface(word), word.get("reading") or word.get("reading_hiragana") or "",
                word.get("part_of_speech") or "", word.get("example_sentence") or "",
                word.get("example_translation_zh") or "",
            ):
                rejected["unverified_fresh_or_example"] += 1
                continue
            if identity not in learned or (day, key) < learned[identity][:2]:
                learned[identity] = (day, key, word, e)
    ranked = []
    for identity, (day, key, word, e) in learned.items():
        surface = word_surface(word)
        if identity in blocked or surface in blocked_surfaces:
            continue
        last_seen = exposures[identity]
        last_review = max(reviews[identity], default=None)
        relaxed = (target - last_seen).days < MIN_INTERVAL
        ranked.append((relaxed, last_seen, len(reviews[identity]), identity, {
            "w": surface, "normalized_key": surface, "level": "N5", "jlpt_level": "N5",
            "reading_hiragana": e["reading"], "part_of_speech": e["pos"],
            "saved_payload": {**word, "meaning": word.get("meaning") or word.get("meaning_zh")},
            "learning_mode": "review", "review_label": "\u8907\u7fd2\u55ae\u5b57", "lexical_identity": identity,
            "source_material_id": key, "source_material_date": day.isoformat(), "source_sense": e,
            "review_count": len(reviews[identity]) + 1, "last_reviewed_at": last_review.isoformat() if last_review else None,
            "last_seen_at": last_seen.isoformat(), "review_reason": "verified_fresh_supply_insufficient",
            "policy_version": POLICY_VERSION, "interval_relaxed": relaxed,
            "interval_reason": "review_pool_below_minimum_interval" if relaxed else "",
        }))
    selected = []
    for relaxed, _, _, _, candidate in sorted(ranked, key=lambda item: item[:4]):
        if len(selected) >= count or (relaxed and len(selected) >= shortage):
            break
        if candidate["w"] in blocked_surfaces:
            continue
        blocked_surfaces.add(candidate["w"])
        selected.append(candidate)
    result = {"items": selected, "learned_identities": len(learned), "eligible_count": len(ranked),
              "interval_relaxed_count": sum(c["interval_relaxed"] for c in selected), "rejected": dict(rejected)}
    if tracked:
        result["tracking"] = {
            c["lexical_identity"]: {k: c[k] for k in ("last_seen_at", "last_reviewed_at", "review_count")}
            for *_, c in ranked if c["lexical_identity"] in tracked
        }
    return result


def validate_output(payload, candidate):
    return (candidate.get("policy_version") == POLICY_VERSION and word_surface(payload) == candidate.get("w")
            and identify(payload) == candidate.get("source_sense") and example_valid(payload))


@lru_cache(maxsize=16384)
def saved_example_valid(surface, reading, pos, example, translation):
    return example_valid({"word": surface, "reading": reading, "part_of_speech": pos,
                          "example_sentence": example, "example_translation_zh": translation})


def review_metadata(candidate):
    return {field: candidate[field] for field in REVIEW_FIELDS}


def source_still_valid(payload, candidate, material):
    return (material["date"] == candidate.get("source_material_date")
            and any(word_surface(w) == candidate["w"] and w.get("jlpt_level") == "N5"
                    and verified_fresh_source(material, w) and validate_output(w, candidate)
                    and all(normalize(w.get(field)) == normalize(payload.get(field))
                            for field in ("example_sentence", "example_translation_zh"))
                    for w in material.get("vocab") or material.get("vocabulary") or []))


def public_pack_state(value):
    """Keep operational review payloads in the job, not the material's diagnostics."""
    if isinstance(value, dict):
        return {k: public_pack_state(v) for k, v in value.items() if k not in {"saved_payload", "n5_word_review_results"}}
    if isinstance(value, list):
        return [public_pack_state(v) for v in value]
    return value
