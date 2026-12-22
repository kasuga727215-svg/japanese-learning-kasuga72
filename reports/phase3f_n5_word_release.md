# Phase 3F: N5 Word Fresh / Review

## Cause and scope

- Production 2026-12-22: the N5 word scan finished (669 eligible SQL rows,
  34 unresolved), with one verified Fresh candidate for two required slots.
  It stopped before Gemini. This is a verified shortage, not an alias failure,
  selector timeout, or proof that all unknown entries are non-words.
- Live and starting Git revision: `c489ce7b6331107feac0fb4acc40abf2233522b5`,
  Render deploy `dep-dckd768m7kps73ctqg6g`. It includes the
  `b8f0d44` POS/example fix and the Phase 3E verb policy. Auto-Deploy is off.
- Only N5 Word can use this Review policy. No migration, retag, model changes,
  cross-level fallback, bank fallback, history rewrite, or automatic deployment.

## Evidence and behavior

- Only material JSON read from persisted materials is a source. A historical
  word needs an explicit Fresh mode, or a saved Daily Fresh job/batch match,
  all words accounted for as Fresh, and no fallback. A historical Review
  updates exposure/rotation but cannot establish that a word was learned fresh.
- N5 grade comes from the saved material and the pinned OpenJLPT evidence.
  Spelling, reading, word POS, and a manually aligned Traditional Chinese gloss
  must identify a pinned JMdict sense, supported by UniDic. Exposures are not
  grouped by reading alone. Known aliases are withheld from sibling word packs.
- Saved examples and their translations are reused as pairs, subject to
  token/POS/reading checks and the N5 attributive guard. Unverified pairs are
  excluded; the token checks are not a general semantic translation evaluator.
  On rejection, the job can move to at most two prepared same-level Review
  reserves. No additional Gemini call is made for N5 Word Review.
- Review rows live in the job until finalize. Source, sense, example, latest
  history and quota are rechecked before save. Bank usage and fresh selection
  logs do not count the review. Existing post-save recovery and advisory lock
  remain in place. The same-date guard pauses generation rather than overwrite.
- API returns additive per-word metadata and `word_fresh` / `word_review`
  counts. Older rows without enough provenance are not silently marked Fresh.
  Daily/history views and today's learning report display the distinction.

## Data and reproducibility

- Saved archive snapshot: 199 versions through `2026-12-21-1`. The 12/22
  Taipei read found no saved 12/22 material; legacy running jobs existed from
  July through September, not 12/22. Do not delete or retry those jobs.
- Actual N5 source snapshot: 2026-11-01 export, SHA-256
  `334ea156d466a359b8297b100e8e29c28208ce8e6d7cdc2c65c52c6c33420b7a`.
  Not live December inventory. N1–N4 source rows in the simulations are public
  fixtures. Neither simulation resets history between dates.
- Review-pool audit for 12/22: 64 distinct evidenced senses from saved history.
  889 N5 word records did not meet POS/reading/sense checks; 69 more did not
  meet Fresh provenance or example checks. These are record counts, not unique
  words. Any remaining material-level provenance is only in the ignored local
  history and review metadata, not in the branch.
- Reproduce using `scripts/test_phase3f_word_review.py --history <private archive>
  --pool <N5 export> --report <private aggregate result>`. Add `--postgres`
  with `TEST_SELECTOR_POSTGRES_DSN` pointing at an isolated loopback instance.
  Gemini is mocked in both backends. The 7-day result is the uninterrupted
  first seven days of each 30-day run.

## Regression evidence

- SQLite: 87 combined selector, lexical, daily generation, Phase 3E and initial
  Phase 3F tests passed; the later targeted suite passed 16 Phase 3F tests plus
  the protected-function test. The legacy strict N5-only run still completed
  21/30 before exhausting its deliberately unchanged no-review vocabulary.
- PostgreSQL 18.6: all 16 Phase 3F tests passed. Prior Phase 3E and selector
  regressions also passed (three existing SQLite-only cases skipped).
- Playwright Chromium rendered the daily mode labels and history Review label
  at 390px and 1440px; legacy word cards remained present without false labels.
  No horizontal overflow in the word list. Node parsed the changed scripts.
- AST comparison verified that the model call/config, storage/API contract,
  materials-only exclusions, Fresh selector, grammar pool and the existing
  N5 Verb Review planning/finalization functions listed in the audit are unchanged.

## Capacity results

The full 30-day totals matched between SQLite and PostgreSQL 18.6. A separate
PostgreSQL 7-day run also passed all four scenarios. Both backends started from
the same saved history; the Fresh=0 scenario additionally withheld the one
qualified N5 Fresh word in the imported November snapshot.

| Configuration | Initial N5 Fresh | Day 1 word Fresh / Review | Day 1 verb Fresh / Review | 7 days | 30 days | Re-exposure interval (days) | Relaxed | Mock Gemini calls (30 days) |
| --- | ---: | --- | --- | ---: | ---: | --- | ---: | ---: |
| All levels | 1 | 7 / 1 | 4 / 1 | 7/7 | 30/30 | 45–94 | 0 | 340 |
| All levels | 0 | 6 / 2 | 4 / 1 | 7/7 | 30/30 | 43–93 | 0 | 339 |
| N5 only | 1 | 1 / 7 | 0 / 5 | 7/7 | 30/30 | 8–93 | 0 | 171 |
| N5 only | 0 | 0 / 8 | 0 / 5 | 7/7 | 30/30 | 8–93 | 0 | 170 |

Word Review interval histogram (7–13 / 14–29 / 30+ days), same row order:
`0 / 0 / 59`, `0 / 0 / 60`, `178 / 3 / 58`, `179 / 3 / 58`. No interval
under seven days. All saved/reloaded days had 8 words, 5 verbs and 5 grammar
items, with no fallback. Per-day records and per-sense source provenance are
kept in the ignored local audit outputs. Actual Gemini calls in this acceptance
run: zero. Full live-pool capacity and the production rollout are not verified.

**Release assessment: CONDITIONAL.** The isolated seven- and thirty-day gates
passed. Production deployment, a single real generation, and any dated
backfill remain separately authorized actions.

## Deployment guard

After separate authorization, record the current Live SHA/Deploy ID and confirm
the target commit manually with Auto-Deploy off. The database Recovery page
shows a 3-day point-in-time window; no export or restore was started. Verify Live
SHA and no startup migration. Before any separately authorized single live
generation, reread material date and job state. Verify 8/5/5, modes, examples,
source IDs, no fallback, and two saved reads. Stop on error; roll back the
application to the verified `c489ce7` deployment. Do not delete saved materials
or use a database restore as an application rollback. Backfill 12/22 only if
still missing and separately authorized; preserve 12/21.
