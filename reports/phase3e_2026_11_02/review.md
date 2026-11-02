# Phase 3E Engineering Acceptance

Status: CONDITIONAL. Isolated implementation and release branch only. No formal
database write, Render deployment, formal Gemini call or backfill was performed.

## A. Baseline and Preservation

Baseline: `71fb3be1f36d030bff13f9400806ca70f6121311`.
Branch: `codex/phase3e-n5-fresh-review-20261102`.
The original dirty main worktree and Phase 3D worktree were left intact. Necessary
Phase 3D audit scripts and derived reports were copied into a new worktree and
compared before implementation. Phase 3D reports retain their historical NOT READY
conclusion: strict-fresh N5 supply was one safe candidate, not seven-day capacity.
Phase 3E changes the authorized N5 learning policy; it does not manufacture new verbs.

## B. Learning Contract and Data Flow

- Word: eight strict-fresh items, source level/POS and saved-history protections unchanged.
- Verb: five at the configured level quotas; N1-N4 remain strict-fresh.
- N5: verified fresh primary first. Only a healthy, completed source scan can authorize
  saved-history-backed Review for a missing primary. A reserve shortage alone does not
  replace a valid fresh primary. Unknown statistics remain Unknown, not proven exhaustion.
- Grammar: existing level rotation, bank reuse, primary/reserve/refill unchanged.
- No cross-level replacement and no old-bank fallback introduced.
- Phase A selects and caches modes/candidates before Gemini. Review results use the
  existing job JSON cache, not a retagged bank entry or a fake fresh daily-batch row.
- After a fresh candidate is explicitly rejected, same-level fresh reserve/refill is
  attempted first; only a completed healthy scan with verified rejection can then
  authorize Review. API errors, malformed JSON and empty responses alone cannot do so.

## C. Changed Files and Functions

Runtime:

- `services/n5_verb_review.py`: pinned sense evidence, identity checks, saved-history
  rotation, interval policy, output identity validation and compatible review metadata.
- `data/n5_review_alignments.json`: 18 reviewed Chinese sense alignments constrained
  by the existing OpenJLPT/JMdict manifest. Attribution and evidence version included.
- `services/generation_guard.py`: nonblocking PostgreSQL advisory lock or SQLite file
  lock; existing storage only, no table or environment setting added.
- `app.py`: job creation/resume guards; N5 review preparation/replacement; cached result
  quota accounting; review-only output verification; finalize evidence/quota/history
  rechecks; save recovery; optional history counts and Telegram content labels.
- `index.html`: verb badge, history date/count marker and generation result counts.
- `.gitignore`: local generation lock files.

Tests/tools: `test_phase3e_review.py`, `audit_phase3e_capacity.py`,
`check_phase3e_ui.py`, `check_phase3e_ui.cjs`, `report_phase3e.py` and narrowly scoped
changes to the existing harness/protected-function tests. Retained Phase 3D scripts
are evidence and test tooling, not additional production classification changes.

Protected classifier, selector, lexical evidence, grammar seeds, Gemini API helper,
compact prompt builder, materials API and save function are compared to baseline by
`report_phase3e.py`. See `summary.json` for exact checks and executed test receipts.

## D. Review Evidence and Privacy

Formal N5 CSV SHA-256:
`334ea156d466a359b8297b100e8e29c28208ce8e6d7cdc2c65c52c6c33420b7a`.
The 1,950-row export is not committed. It contains 669 general entries and 1,281
blocked synthetic-category entries. The inherited audit identifies 111 verified verbs
but only one safely unused source sense after history/ambiguity guards: はく.

Latest GET-only history capture: 2026-11-02 04:17:09-04:19:49 UTC, 170 requests,
151 saved versions, 1,169 canonical history keys; latest `2026-10-28-1`.
Capture receipt: `readonly_history.json`; raw bodies remain private and ignored.
Pool and history are separate snapshots, not a single PostgreSQL transaction.

The earlier same-day capture used for the first PostgreSQL capacity run and the new
capture have identical saved material bodies and canonical history sets. Canonical
raw-material projection SHA-256:
`5771577ad0e63b5b73d16e3f5cb72e46bb078b386ecd7dfd85679f64b289c418`.
Later reruns use the new capture directly.

Eighteen distinct, genuinely saved N5 verb senses are eligible. Each requires exact
attested spelling/alias, reading and reviewed meaning against a uniquely matched
pinned dictionary sense. Bank entries, failed jobs, Unknowns and unaligned mixed
meanings cannot establish learned status. The alignment file is not an unchecked
word whitelist or a replacement POS classifier. Homophones are not globally merged.
Bathing spellings share evidence; phone/hanging かける senses are not guessed or released.

## E. Rotation and Time

Exclude the target material date and all current-job lexical identities. Sort by
interval eligibility, oldest previous review (never reviewed first), review count,
then stable dictionary sense identity. Minimum interval is seven material days,
considering the latest saved fresh or review exposure. If the pool cannot satisfy
that interval, preserve explicit `interval_relaxed` and reason metadata. Same-day
duplicates are still forbidden. Target material date, not wall-clock generation time,
drives backfill rotation. Source material ID/date, reading, lemma, source sense,
evidence fingerprints, count, prior exposure and policy version are saved.

## F-G. API, UI and Compatibility

Existing required payloads and `/api/materials` schema contract remain unchanged.
New per-verb and metadata fields are optional. Legacy materials without them still
load. `learning_counts` separates word_fresh, verb_fresh, verb_review, grammar_total,
cross_level_fallback and generation_status. Review does not inflate fresh counts.

Actual isolated HTTP API reload and history aggregation tests run on both backends.
Playwright with installed Edge, fresh profile, checked 1365x900 and 390x844 views:
visible 複習動詞, fitting text, history review count/date markers, 4 fresh + 1 review,
no JavaScript page errors. Screenshots were visually inspected and remain ignored.
Receipt: `ui_result.json`. Telegram content identifies fresh/review counts; no
authentication, schedule or sending behavior was changed or exercised formally.

## H. Executed Regressions

The five original suites were rerun, not inherited: generation18, selector20+3 skips,
lexical24, formal-snapshot15 and Phase3D-recovery12 = 89 PASS / 3 SKIP.
Existing strict-fresh exhaustion tests explicitly use the old policy as a control;
production enables Phase3E, exercised separately by the new integration suites.
The N5-only strict-fresh public-source control still succeeds 21/30 days and stops
on days22-30; this is not reported as 30/30 strict-fresh capacity.

New tests: 31 distinct cases on SQLite and isolated PostgreSQL, 62 executions.
They use actual source rows, selector, parser, job cache, finalize and save/reload;
only Gemini output is mocked. SQLite receipts split 28+3; PostgreSQL runs all31.
Coverage includes healthy exhaustion vs errors, failed fresh response not becoming
Review, aliases/sense separation, correct forms, bounded review rejection, old API,
same-day conflicts, nonblocking concurrent request guard, job resume, retry idempotence
and recovery after material saved but job status not committed. The initial separate
PG test database was absent, causing31 setup errors; it was created locally and the
full suite rerun. The initial setup-failure receipt is retained, not counted as PASS.

The three original skips remain explicit: PostgreSQL rejects invalid UTF8 on insert;
SQLite corruption/driver fault injection and CSV-history-specific checks run separately.
Actual PG query/cancellation/resume/save tests do run, not mock SQL acceptance.

## I-J. Seven-/Thirty-Day Capacity

See `capacity_sqlite.json`, `capacity_postgres.json`, final-guard PG rerun receipt,
`summary.json`, and per-day `daily_inventory.csv`. Formal N5 export + real saved
history are combined with PUBLIC N1-N4/grammar fixtures. Formal N1-N4 supply is
NOT VERIFIED. No real Gemini credits are consumed. Each successful day checks
8/5/5, level quotas, fallback0, saved history monotonicity, genuine review source,
no fresh reuse and save/reload. History is never reset within a scenario.

Both initial-fresh1 and initial-fresh0 scenarios execute7 and30 days on both databases.
Initial0 is reached by a real isolated warmup consuming the sole safe fresh verb,
not by marking all source rows used. With initial1, day1 has5 fresh verbs/0 review;
subsequent days have4/1. With initial0, every day has4/1. Word remains8 fresh/day.
Totals: initial1 seven days verb_fresh29/review6; thirty121/29.
Initial0 seven28/7; thirty120/30. Grammar5/day, fallback0 throughout.
Thirty-day review diversity and actual repeat intervals are computed from saved
material dates, not assumed; see receipts. Insufficient pool and interval conflict
are separate failure/explicit-relaxation tests, not fabricated capacity success.

Final interval/same-day/save-recovery hardening is tested on both backend suites,
the full final SQLite7/30 scenarios, and final PostgreSQL7-day scenarios. The PG
30-day happy path completed before that conservative overlay; its sequence contains
none of the newly blocked recent-exposure/same-day/retry conflicts. This timing is
disclosed rather than claiming every command ran after every edit.

## K. Storage and Failure Safety

No new formal schema or migration. Existing JSON material/job storage is sufficient.
Only fully valid quotas save. Per-request cross-worker guards serialize job changes;
same date/settings resumes the active job, another date/settings is explicitly busy.
Older pre-policy running jobs require restart, not silent reinterpretation. Completed
chunks do not recall Gemini. A previously saved job material is recovered without a
second write. Failed/rejected attempts do not create learned-history records.

The advisory lock protects this application policy, not arbitrary external database
writers. A fresh-history recheck and target-date review conflict check precede save.
There remains a narrow external-write race because the existing save contract is not
rewritten into a new cross-service transaction. An upstream API charge after a network
failure but before local durable acknowledgment also cannot be guaranteed exactly-once.

## L-M. Release and Rollback

Only the independent Phase3E branch is authorized for Commit/Push. No PR, merge or
deployment. Remote main was read-only checked at `1b9fafe98830de329fa62eeeba108137686f39c3`;
remote Phase3C remains71fb3be. Do not auto-deploy main.

Render Dashboard remains at Sign In. The URL identifies service
`srv-d88bcm19rddc73bbin3g`, but actual Live SHA, linked branch, Auto-Deploy state,
last successful Deploy ID and database backup/recovery point are NOT VERIFIED.
Last user-reported deployed baseline69207c2 is not promoted to verified status.

After separate user approval: record those live values, confirm DB recovery point,
select this tested commit manually, and retain the actual previous successful deploy
for rollback. Do not enable Auto-Deploy. One bounded real generation must inspect
PostgreSQL selector, API token/call logs, fresh/review counts, 8/5/5, labels, save and
reload. Stop immediately on failure; restore the verified prior app deploy if the
release harms service. App rollback never reverses database writes. Retain materials.
Old code safely reads optional fields and still excludes their already learned keys,
but may not display review labels; rollback is compatibility, not feature preservation.

## N. Missing Dates and Backfill Plan

GET-only capture confirms missing: 2026-10-29,10-30,10-31,11-01,11-02.
No backfill was executed. After separate approval and successful bounded live smoke
test, recheck each date, skip existing versions, generate independent dated jobs from
oldest to newest, validate quotas/modes, save/reload, then include that save in the
next date's history. Stop on any failure. Never overwrite existing materials or use
the execution date as every backfilled material date. Recheck history immediately
before approved execution because the receipt is a point-in-time GET observation.

## O. Conclusion and Remaining Gates

CONDITIONAL for release preparation, NOT a claim that the formal website recovered.
N5 strict-new source capacity remains one proven safe verb; Review supplies sustainable
authorized practice, not extra fresh vocabulary. The18-sense pool is pinned and finite;
new meanings require reviewed evidence, not blanket admission. Real Gemini adherence
to sense-specific examples, production connection-pool/advisory-lock permissions,
formal latency/worker behavior, all-level formal supply, Render identity and backup
must be checked before and during separately authorized deployment. No formal generation
or schema/data import is authorized by this report.
