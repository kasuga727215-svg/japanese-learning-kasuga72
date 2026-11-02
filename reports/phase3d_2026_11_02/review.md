# Phase 3D recovery acceptance

## Decision: NOT READY

The seven-day supply gate is not met. This is not a production recovery release.
No production database writes, Gemini calls, deployment or backfill were performed.
Production Web Service logs and Live SHA remain NOT VERIFIED, as requested by the
user after Render authentication expired. An old application log is not evidence
of the latest failing job. The last known deployed SHA remains 69207c2, unverified.

## Version and data boundaries

- Isolated branch: `codex/phase3d-n5-supply-20261102`, based on exact
  `71fb3be1f36d030bff13f9400806ca70f6121311`.
- GitHub Phase 3C branch was read-only checked and still points to that SHA.
- Original dirty main worktree was left untouched. No branch switching/reset there.
- No application, selector, classifier, Gemini config, UI, storage contract,
  grammar rotation, bank fallback or production schema changes in this phase.
- New scripts capture GET-only history, qualify external sources and generate
  private review evidence. The isolated replay script now preserves a saved
  item's actual reading instead of overwriting it with aggregate history reading.
- Raw production pool/history and per-row findings remain under ignored
  `tmp-starter-db/phase3d-private/`; they must not be committed.

## Fresh production history check: CONFIRMED

170 public GET requests captured all 151 saved versions, with archive equality
before/after capture. Canonical primary-item history contains 1,169 keys.
Latest saved material: **2026-10-28-1**. Missing dates:

| Date | Action now |
| --- | --- |
| 2026-10-29 | Not generated; separate approval required |
| 2026-10-30 | Not generated; separate approval required |
| 2026-10-31 | Not generated; separate approval required |
| 2026-11-01 | Not generated; separate approval required |
| 2026-11-02 | Not generated; separate approval required |

The capture is not a transactional PostgreSQL snapshot. The pool is the exact
SHA-verified 2026-11-01 export, while history was freshly captured on 2026-11-02.
No claim is made about unobserved pool updates since the export.

## Exact N5 replay: CONFIRMED for supplied pool + captured history

| First exclusion reason | Deployed baseline replay | Phase 3C replay |
| --- | ---: | ---: |
| SQL source/category | 1281 | 1281 |
| Exact saved history / current batch | 374 | 374 |
| Old not_verified_dictionary_verb | 244 | 0 |
| Variant separator | 11 | 11 |
| Known non-verb | 4 | 4 |
| Counter/number | 36 | 36 |
| Verified source non-verb | 0 | 204 |
| Verified lattice non-verb | 0 | 23 |
| Unresolved POS/segmentation | 0 | 7 |
| Historical lexical identity pending | 0 | 9 |
| Safely selectable N5 verbs | 0 | **1** |

Each column sums to 1,950; these are disjoint first-reason counts, not independent
overlapping filters. The 1,281 synthetic business/advanced rows remain excluded;
this phase does not relabel them or claim every raw N5 row is a verb.

Of the 669 eligible rows, classification is verb=111, word=521, unknown=37.
The old 244 unresolved rows become verb=3, word=234, unknown=7. Classification
count is not fresh capacity: saved usage and attested aliases still matter.

**Safely selectable:** `はく`, clothing/trousers sense, attested reading はく.
Historical 着く with reading つく is an arrival verb, not a sound-based duplicate.
`used_in_material_count=0` was not used as freshness evidence.

## Unknown review and source investigation

The 37 still-Unknown eligible rows break down as: 14 exact history exclusions,
11 multi-orthography rows, 5 counters/numbers and 7 unresolved post-history rows.
The last seven were checked against pinned newer OpenJLPT and pinned JMdict:

| Surface | Evidence | Verb result |
| --- | --- | --- |
| それから | expression, JMdict 1006980 | not dictionary-form verb |
| それでは | expression, JMdict 1406050 | not dictionary-form verb |
| ゆっくりと | source links stem ゆっくり, 1013050; not exact full-form alignment | hold; do not invent ゆっくりする |
| 地下鉄 | noun, 1420900 | not verb |
| 毎月 | noun/adverb, 1584350; multi-reading source | not verb |
| 毎年 | noun/adverb, 1584360; multi-reading source | not verb |
| より、ほう | comparison construction; no single aligned lexeme | unresolved, not promoted |

No new verb is admitted from these seven. This does not globally convert unknown
classifier results into known non-verbs, nor change their runtime Word status.
Sense-level dictionary evidence is recorded in `recovery_review.json`.
The new audit test caught the source/stem mismatch for ゆっくりと; the audit was
corrected to record linked-ID evidence separately from exact-surface evidence.

### Licensed source audit

1. Pinned [Wiktionary N5 revision 85459359](https://en.wiktionary.org/w/index.php?title=Appendix:JLPT/N5&oldid=85459359):
   667 table rows; 110 surface rows matching dictionary-form verb senses;
   105 distinct dictionary entries. All 110 surface rows have attested dictionary
   aliases in saved history. They are **not** 110 net-new fresh verbs.
   They require identity/sense review; the report does not assert every alias is
   the same used sense. No row passed a complete net-new import gate.
   Attribution: Wiktionary contributors; CC BY-SA 4.0.
2. [Newer OpenJLPT, pinned bf4e1ee](https://github.com/evanclan/OpenJLPT/blob/bf4e1eecd5d11406aaecdee910464507aef7fcdc/data/json/vocab/n5.json):
   its POS can support review, but reimporting the same lexical population does
   not create new supply. Its N5 verbs do not establish six additional approved
   fresh senses. CC BY-SA 4.0; credit OpenJLPT, Waller and EDRDG.
3. [MLC N5 vocabulary](https://www.mlcjapanese.co.jp/n5_04_01.html):
   a possible independent teaching-level review source, **not an approved import**.
   Redistribution permission for a derived import list was not established;
   web PDF text extraction was corrupted. Its free download is not treated as
   proof of reusable licensing. No capacity is credited to it.
4. [Hanabira content repository](https://github.com/tristcoil/hanabira.org-japanese-content):
   CC BY 4.0 content is available, but a 600-verbs book/content collection is not
   per-sense N5 grade evidence. No new N5 entries are inferred from it.

This is an audit of the checked sources, not proof that no other source exists.
JMdict verb evidence alone cannot assign N5 or promote N4/N3 entries.

## かける / 掛ける sense review

- N5 source explicitly means phone-call: JMdict 1207610, sense 4.
- Two actual saved 掛ける items (one word, one verb) show wall/calendar/picture
  hanging: sense 1. Both saved records were read, not just their canonical keys.
- Private `phone_sense_review.json` retains every occurrence and record digest.
- This supports a distinct-sense **proposal**, not a global reading merge or
  automatic override. Runtime still conservatively holds かける.
- Historical 浴びる is the same bathing sense as あびる and remains excluded.
- Even admitting the phone sense after a separately reviewed runtime identity
  integration would bring this known supply to at most two, still short of seven.

## Seven/thirty-day acceptance

See `replay_and_supply.json` and `daily_inventory.csv` for actual isolated runs.
They use the supplied formal N5 export and latest captured saved history.
N1-N4 vocabulary and grammar are the existing public test fixtures, **not full
formal pool snapshots**; these runs cannot certify complete formal capacity.

| Backend | Requested horizon | Successful saved/reloaded days | Capacity gate |
| --- | ---: | ---: | --- |
| SQLite | 7 | 1 | FAIL |
| SQLite | 30 | 1 | FAIL |
| PostgreSQL 17, isolated | 7 | 1 | FAIL |
| PostgreSQL 17, isolated | 30 | 1 | FAIL |

Successful day: word=8, verb=5, grammar=5, verb and grammar each level=1,
fallback=0, 14 mocked enrich calls, successful save/reload. History grows
1169 -> 1182 and N5 safe inventory 1 -> 0. It is not reset on the next day.
Remaining attempts stop in Phase A with `classifier_uncertainty`, no new enrich
calls, no save and unchanged used history. Unknown=7 plus alias-pending=9 are
not falsely reported as proven source exhaustion. Real Gemini calls: **0**.

Executed regression results (latest rerun):

| Suite | PASS | SKIP | FAIL/ERROR |
| --- | ---: | ---: | ---: |
| Existing daily generation | 18 | 0 | 0 |
| Existing selector, SQLite + actual isolated PostgreSQL | 20 | 3 | 0 |
| Existing lexical contracts, both backends | 24 | 0 | 0 |
| Existing source/formal-N5 snapshot regressions, both backends | 15 | 0 | 0 |
| New Phase 3D real evidence / snapshot boundary tests | 12 | 0 | 0 |
| Total | **89** | **3** | **0** |

The original 77 PASS / 3 SKIP is preserved. PostgreSQL skips are explicit:
invalid UTF8 cannot be inserted as PG text; raw CSV history normalization is a
SQLite test with separate real PG material-table E2E; driver corruption injection
is SQLite-backed. They are not a substitute for testing formal PostgreSQL.
Public empty-history control: N5-only succeeds 21/30 then stops safely; that is
not 30/30 and is not the supplied production-history capacity result.
The 89 regression passes test correct behavior, including safe refusal. They do
not turn the failed 1/7 supply acceptance into PASS.

Seven days require at least **6 additional approved primary verbs**; thirty days
require at least **29**. These are lower bounds before failed candidates. For
seven days plus two unused same-level reserves, target at least nine safe senses,
therefore eight additional to the one now verified. Reserves are not pre-enriched
and are not consumed when primary succeeds.

## Import, release, rollback and backfill gates

`proposed_import.json` is deliberately empty and unapproved. There is no legitimate
seven-day import manifest to execute, so import/rollback execution is **NOT TESTED**,
not PASS. No formal pool row was inserted or changed.

For a future individually approved list:
1. Pin license, N5 source/sense, dictionary evidence and current history proof.
2. Validate additive insert-only plan in a new isolated PostgreSQL schema with the
   same application schema; do not overwrite normalized-key collisions.
3. Keep an import receipt of inserted IDs and content fingerprints; test repeating
   the same import is a no-op. Rollback only unchanged rows inserted by that receipt,
   and refuse rollback if referenced by a saved material. Test that refusal too.
4. Rerun persistent-history 7/30-day generation/save/reload with no extra mock supply.
5. Obtain explicit production import approval, confirmed backup/restore point and
   Live/rollback deploy IDs. Code rollback is not database rollback.
6. Only after the user's capacity and regression gates pass, request explicit
   Render deployment approval, then one bounded real generation verification.
   Current Live SHA, rollback deploy ID and backup point remain NOT VERIFIED.
7. Backfill only after separate approval, recheck each date, oldest missing date
   first, never overwrite, commit history after each successful save/reload.
   Stop on first failure; do not batch several dates into today's material.

There is no new commit/push in this phase because the required seven-day gate
failed and there is no deployable capacity fix. Existing 71fb3be remains the
verified GitHub Phase 3C commit. All Phase 3D work is retained for review.

## Alternative requiring explicit policy approval

If new licensed and grade-verified senses cannot fill the deficit, propose a
separately labelled **N5 review/rotation mode** after genuine unused verbs are
exhausted. It must not claim to be strict-fresh material, delete history, change
levels, silently enable bank fallback or hide reuse. It requires an explicit
user-approved product/metadata contract and isolated tests before implementation.
It has NOT been implemented or enabled here. Keeping permanent N5 novelty with
one N5 verb/day has finite capacity regardless of timeout or model settings.

## Changes and protection

- `scripts/capture_phase3d_history.py`: detailed GET-only primary-history capture.
- `scripts/audit_phase3d_sources.py`: pinned, structured HTML/dictionary review.
- `scripts/audit_phase3d_recovery.py`: private sense review, empty import plan,
  uncertainty/capacity qualification.
- `scripts/test_phase3d_recovery.py`: real pinned evidence and snapshot boundaries.
- `scripts/audit_phase3c.py`: preserve saved readings; configurable isolated run date;
  correct nontransactional snapshot wording.
- `scripts/report_phase3c.py`: optional report directory and extra-test inputs;
  original Phase 3C defaults remain unchanged.
- `reports/phase3d_2026_11_02/`: redacted derived reports and executed test results.

`git diff --check` passed; protected application/services/data/template/static
paths have zero diff from 71fb3be. A targeted credential-pattern scan of the new
scripts and reports found no matches (not a comprehensive security audit).
Private snapshot and downloaded raw-source paths are confirmed Git-ignored.

No application change needs rolling back. Leave this branch aside to return to
unchanged 71fb3be; do not discard the original dirty worktree or delete private
evidence. No claim is made that the formal website is restored.
