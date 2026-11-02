"""Offline, read-only source qualification; never imports or relabels pool rows."""

import argparse
import csv
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from build_lexical_evidence import DICT_SHA, allowed, gloss_key, norm

SOURCE_URL = "https://en.wiktionary.org/w/index.php?title=Appendix:JLPT/N5&oldid=85459359"
SOURCE_SHA = "673de95a07ffb0f6dee41e2ae61961ceb742201b9f0a8eaba171dc86a6317ecc"


class LexiconTables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.table_depth = 0
        self.selected = False
        self.row = None
        self.cell = None
        self.tables = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            if self.table_depth == 0:
                self.selected = "wikitable" in dict(attrs).get("class", "").split()
                if self.selected:
                    self.tables.append([])
            self.table_depth += 1
        elif self.selected and self.table_depth == 1:
            if tag == "tr":
                self.row = []
            elif tag in {"td", "th"} and self.row is not None:
                self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if self.selected and self.table_depth == 1:
            if tag in {"td", "th"} and self.cell is not None:
                self.row.append(" ".join("".join(self.cell).split()))
                self.cell = None
            elif tag == "tr" and self.row is not None:
                self.tables[-1].append(self.row)
                self.row = None
        if tag == "table":
            self.table_depth -= 1
            if not self.table_depth:
                self.selected = False


def source_rows(html):
    parser = LexiconTables()
    parser.feed(html)
    result = []
    for table in parser.tables:
        if not table or table[0] != ["Kanji", "Reading", "Meaning", "Frequency"]:
            raise ValueError("Unreviewed Wiktionary table schema")
        for row in table[1:]:
            if len(row) != 4:
                raise ValueError("Malformed source row")
            surface, reading, meaning, frequency = row
            if not reading or not meaning:
                raise ValueError("Missing source evidence")
            result.append({"surface": norm(surface or reading), "reading": norm(reading),
                           "source_gloss": meaning, "source_row": len(result) + 1})
    if not result:
        raise ValueError("No source rows")
    return result


def dictionary_index(path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DICT_SHA:
        raise ValueError("Unreviewed JMdict snapshot")
    with zipfile.ZipFile(path) as archive:
        data = json.loads(archive.read(archive.namelist()[0]))
    index = defaultdict(list)
    for entry in data["words"]:
        for surface in {norm(k["text"]) for k in entry["kanji"] + entry["kana"]}:
            index[surface].append(entry)
    return index


def verb_matches(row, index):
    result = []
    surface = row["surface"]
    glosses = {gloss_key(g) for g in re.split(r"\[\d+\]|;", row["source_gloss"])} - {""}
    for entry in index.get(surface, []):
        kanji = {k["text"] for k in entry["kanji"]}
        for kana in entry["kana"]:
            if kana["text"] != row["reading"]:
                continue
            if surface in kanji and not allowed(kana["appliesToKanji"], surface):
                continue
            if surface not in kanji and surface != kana["text"]:
                continue
            for number, sense in enumerate(entry["sense"], 1):
                if not allowed(sense["appliesToKana"], kana["text"]):
                    continue
                if surface in kanji and not allowed(sense["appliesToKanji"], surface):
                    continue
                pos = sense["partOfSpeech"]
                verb = any(re.match(r"^(?:v[1-5]|vk|vz|vn|vr)", p) for p in pos)
                verb |= surface.endswith(("する", "ずる")) and any(p.startswith("vs") for p in pos)
                if not verb or set(sense["misc"]) & {"arch", "obs"}:
                    continue
                exact = [g["text"] for g in sense["gloss"] if gloss_key(g["text"]) in glosses]
                if not exact:
                    continue
                aliases = {kana["text"]}
                aliases.update(k for k in kanji if allowed(kana["appliesToKanji"], k)
                               and allowed(sense["appliesToKanji"], k))
                result.append({"entry_id": entry["id"], "sense": number, "reading": kana["text"],
                               "pos": pos, "aliases": sorted(aliases), "matched_gloss": exact})
    return result


def audit(html, dictionary, pool_rows, history_keys):
    index = dictionary_index(dictionary)
    levels = defaultdict(set)
    for level in ("N5", "N4", "N3", "N2", "N1"):
        with (ROOT / f"data/external_lexicon/openjlpt-vocab-{level.lower()}.csv").open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                levels[norm(row["word"])].add(level)
    formal_surfaces = {norm(row["surface"]) for row in pool_rows}
    findings = []
    for row in source_rows(html):
        matches = verb_matches(row, index)
        if not matches:
            continue
        aliases = {a for m in matches for a in m["aliases"]}
        collisions = sorted(aliases & history_keys)
        conflicts = sorted({level for a in aliases for level in levels[a] if level != "N5"})
        pool_aliases = sorted(aliases & formal_surfaces)
        # A lexeme list can embed unrelated advanced dictionary senses. It is not
        # independent N5 evidence for every sense, even with an exact gloss match.
        disposition = ("history_identity_review_required" if collisions else
                       "grade_conflict_review_required" if conflicts else
                       "existing_pool_alias_review_required" if pool_aliases else
                       "independent_sense_grade_review_required")
        findings.append({**row, "dictionary_matches": matches, "history_alias_matches": collisions,
                         "existing_N5_pool_aliases": pool_aliases, "other_source_levels": conflicts,
                         "disposition": disposition, "approved_for_import": False})
    return {"source": SOURCE_URL, "source_sha256": SOURCE_SHA, "license": "CC BY-SA 4.0",
            "attribution": "Wiktionary contributors, Appendix:JLPT/N5, revision 85459359; derived qualification report under CC BY-SA 4.0",
            "dictionary_sha256": DICT_SHA, "source_table_rows": len(source_rows(html)),
            "verb_surface_rows_with_exact_dictionary_evidence": len(findings),
            "distinct_verb_dictionary_entries": len({m["entry_id"] for r in findings for m in r["dictionary_matches"]}),
            "disposition_counts": dict(Counter(r["disposition"] for r in findings)),
            "history_unmatched_rows": sum(not r["history_alias_matches"] for r in findings),
            "approved_import_rows": 0, "production_writes": 0,
            "warning": "Dictionary POS does not independently establish N5 sense grading. No automatic import or historical alias merging.",
            "findings": findings}


def main(args):
    from audit_phase3c import load_snapshot
    raw = args.html.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError("Unreviewed source revision/digest")
    history = json.loads(args.history.read_text(encoding="utf-8"))
    assert history["exact_history_set_consistent"]
    report = audit(raw.decode("utf-8"), args.dictionary, load_snapshot(args.pool), set(history["history_keys"]))
    args.private_output.parent.mkdir(parents=True, exist_ok=True)
    args.private_output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    public = {k: v for k, v in report.items() if k != "findings"}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(public, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("html", "dictionary", "pool", "history", "private-output", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    main(parser.parse_args())
