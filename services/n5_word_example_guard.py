"""Conservative example checks for the four N5 words in the POS incident."""

from services.lexical_evidence import normalize, reading_key
from services.verb_candidate_audit import _nodes


_ATTRIBUTIVE = {"連体詞", "連體詞"}
_WORDS = {
    "その": ("その", _ATTRIBUTIVE),
    "どの": ("どの", _ATTRIBUTIVE),
    "小さな": ("ちいさな", _ATTRIBUTIVE | {"形容動詞"}),
    "同じ": ("おなじ", _ATTRIBUTIVE | {"形容動詞", "形状詞", "な形容詞"}),
}


def n5_word_example_hint(candidates):
    if any(c.get("level") == "N5" and c.get("w") in _WORDS for c in candidates):
        return (
            " For その, どの, 小さな and 同じ, illustrate the word directly before a noun "
            "(e.g. どの本が好きですか。), not by itself or in a quotation about the word. "
            "Translate that exact sentence into Traditional Chinese."
        )
    return ""


def _starts_with_noun_phrase(tokens):
    for _, status, fields in tokens:
        if status != 0:
            return False
        if fields[0] == "名詞":
            return True
        if fields[0] not in {"接頭辞", "形容詞"}:
            return False
    return False


def is_guarded_n5_word(surface, level):
    return level == "N5" and surface in _WORDS


def n5_word_payload_error(surface, level, payload):
    """Return a narrow rejection reason, not a general translation or grammar score."""
    if not is_guarded_n5_word(surface, level):
        return ""
    if not isinstance(payload, dict):
        return "invalid_word_payload"
    reading, allowed_pos = _WORDS[surface]
    if normalize(payload.get("word") or payload.get("w")) != surface:
        return "surface_mismatch"
    if reading_key(payload.get("reading") or payload.get("reading_hiragana") or payload.get("r")) != reading:
        return "reading_mismatch"
    pos = normalize(payload.get("part_of_speech") or payload.get("p"))
    if pos not in allowed_pos:
        return "incident_sense_pos_mismatch"
    example = normalize(payload.get("example_sentence") or payload.get("ex"))
    translation = normalize(payload.get("example_translation_zh") or payload.get("ex_zh"))
    if not translation or not any("\u3400" <= c <= "\u9fff" for c in translation):
        return "missing_chinese_example"
    if translation == example or any("\u3041" <= c <= "\u30ff" for c in translation):
        return "example_translation_not_chinese"
    if not example or surface not in example:
        return "missing_target_in_example"
    try:
        tokens = _nodes(example)
    except (ImportError, RuntimeError):
        return "example_dictionary_unavailable"
    found = False
    for index, (text, status, fields) in enumerate(tokens):
        if text != surface or status != 0:
            continue
        rest = tokens[index + 1:]
        # 同じ also has a predicative use (e.g. 同じです), but not with a 連体詞 label.
        if (surface == "同じ" and pos not in _ATTRIBUTIVE and fields[0] == "形状詞"
                and rest and rest[0][2][0] == "助動詞" and rest[0][2][7] in {"だ", "です"}):
            found = True
            continue
        # Allow a noun phrase such as どのお茶 or どの青い本, but never skip particles or punctuation.
        if fields[0] != "連体詞" or not _starts_with_noun_phrase(rest):
            return "example_requires_noun"
        found = True
    return "" if found else "example_requires_noun"
