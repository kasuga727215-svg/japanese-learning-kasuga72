# N5 Word supply: proposal, not enabled

## Short-term release

The 2026-12-18 fix preserves the exact `連體詞` → `連体詞` POS alias and adds a narrow content gate for その, どの, 小さな, and 同じ. It does not increase fresh inventory, change quotas, add Word Review, or change history deduplication. A cache hit still needs to pass the same checks as new enrichment; an invalid cache is not retagged. A later, authorized generation may refresh that entry only through the existing pipeline after valid enrichment. An invalid row already in a running batch cannot be saved by Finalize.

- Use `どの本が好きですか。` / 「你喜歡哪本書？」 for attributive usage. Standalone `どれが好きですか。` is a different word, not a substitute for どの. See [Tokyo University of Foreign Studies grammar](https://www.coelang.tufs.ac.jp/mt/ja/gmod/contents_m/card/014.html).
- The content gate verifies established readings, incident-specific POS, target usage, and a nonempty Chinese translation. It is not a general-purpose semantic translation verifier. Check translation meaning manually during release smoke acceptance.
- Release only the reviewed SHA, after separate authorization and confirming Render's current Live SHA and previous successful Deploy ID. Keep Auto-Deploy Off. Use a specific-commit deploy with no migration or import.
- Recheck the exact material date before any authorized generation. 2026-12-18 already has a saved version and must not be generated again. For a later date with no material, use at most one authorized job with a request budget. Check 8/5/5, labels, duplicate history, fallback=0, successful save/readback and target examples. Never reopen a failed job by changing its status in SQL.
- If the release regresses, stop generation and roll back to the verified pre-release deployment. App rollback does not undo database writes; do not delete or overwrite existing materials or manually edit Bank. By design this patch has no migration to reverse.

Release evidence: the 12/19 read-only production check found one 12/18 saved version, with 8/5/5 and fallback=0, from a different job and without the four incident words. The original production job, Bank, and raw logs could not be inspected without a Render login. On local SQLite and PostgreSQL 18.6, each of five incident scenarios (baseline shortfall, fixed, same-level replacement, rejected cache/re-enrichment, and preexisting bad batch) passed against the pre-incident saved history and SHA-checked N5 export. The 14 additional targeted tests passed. Gemini was mocked throughout. This is evidence for review, not production deployment acceptance.

## Fresh supply first

Inventory from the 11/01 pool export joined to the 12/17 saved history was 10 verified remaining N5 words and 34 unresolved, **not an estimate of live stock after the 12/18 save**. With N5-only quota 8, the incident replay saved one day and stopped the next day with 2 verified remaining and zero Gemini calls. Keep an inventory count by level of eligible, verified unused, ambiguous history aliases, unknown POS/reading, and rejected source. Count normalized lexical identities, not rows or Bank entries.

1. Recalculate live stock with read-only pool and saved-material history snapshots. Review the 34 unresolved entries without admitting them automatically: resolve surface/reading alternatives, dictionary sense and POS, and whether the same sense was already learned. Do not use a shared reading as proof of synonymy.
2. Supplement verified N5 stock from a source with explicit level provenance and redistribution rights. Use [JMdict](https://www.edrdg.org/jmdict/j_jmdict.html) to verify sense and reading and preserve source version, licence, evidence ID, and history exclusions. [JLPT](https://www.jlpt.jp/sp/e/faq/) does not publish a complete official current vocabulary list; label N5 as the documented teaching-source level.
3. Use quota × horizon + reserve as a planning floor: N5-only needs 58 verified unused entries for seven future days with two spare, or 242 for 30 days. Subtract the **newly measured** eligible stock. Monitor and alert below the seven-day floor; stop before Gemini if the daily primary quota cannot be filled. Do not let reserves substitute for another level. Simulate against real history in an isolated store before requesting a separate approved import.

## Optional future Word Review

Keep Fresh-only the default. If verified supply cannot meet demand, propose a separately approved and explicitly enabled study mode, not hidden fallback. Choose review from actually saved, evidence-verified words at the same level with a repeat interval and within-day identity deduplication. Count Fresh and Review separately, label each item in the UI, and log its original saved material. Do not count Review against Fresh supply or rewrite historical materials. No cross-level substitution and no silent switch from Fresh to Review.

Acceptance for that future design: disabled by default; fresh priority; reviewed items never emitted as fresh; no same-day duplicates; deterministic retry/save-once; no new Gemini calls for validated cache; and seven-/30-day tests with real history, at different fresh and review capacities. Neither this design nor any data import is part of the 12/18 commit.
