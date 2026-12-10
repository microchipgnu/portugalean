# Progress

Last updated 2026-12-10. The repository is private; nothing has been published or announced.

## Milestones

| # | Milestone | State |
|---|---|---|
| 1 | Research of sources, with tested endpoints | done: docs/research.md |
| 2 | Data model with stable identifiers and temporal fields | done: `ptlaw/db.py`, `schemas/`, docs/architecture.md |
| 3 | Ingestion pipeline for the initial corpus | done for the nine codes; catalog of the known universe partial (2,260 of 6,120 headers) |
| 4 | Reference parser and resolver, dependency graph | done: 12,812 references, incoming and outgoing queries |
| 5 | Static analysis with the eight classifications | done |
| 6 | Lean 4 verification | done: 27,205 provisions, 110 theorems, axiom audit clean |
| 7 | Reports (JSON and Markdown) and manual cross-check | done: 27 of 27 candidates cross-checked, 40 resolved references sampled |
| 8 | Monitoring | design only, in docs/architecture.md, as the brief asks |
| 9 | Tests, CI, documented commands | 35 tests; CI runs them, the Lean check and the schema checks on every push |
| 10 | Final report | delivered with this state |

## Measured results (snapshot 2026-12-10)

From `reports/2026-12-10/report.json`.

| | |
|---|---:|
| Instruments / provisions / articles | 9 / 28,467 / 6,065 |
| References | 12,812 |
| resolved | 9,442 |
| unsupported | 2,138 |
| ambiguous | 800 |
| external_named / not_ingested / eu | 235 / 88 / 18 |
| historical | 63 |
| resolved_revoked | 19 |
| target_missing | 8 |
| unverifiable_structure | 1 |
| parser_error | 0 |
| Defect candidates | 27 |
| verified structural defects | 20 (7 missing targets, 13 repealed targets) |
| potential defects | 7 (6 with a transitional clause in the repealing act, 1 not encodable in Lean) |
| Review verdicts | 21 confirmed, 6 uncertain, 0 rejected |
| Resolved-reference sample | 40 read, 40 correct |
| Data anomalies | 223 |
| Lean | 110 theorems audited, axioms `propext`, `Classical.choice`, `Quot.sound` only |

## Decisions taken along the way

- DRE's internal endpoints are the source; no other source tested had article-level
  consolidated text with status and dates (docs/research.md).
- Articles are grouped into numbering bodies, because a diploma and the code it approves
  number their articles independently.
- The resolver reports a missing target only when no other reading exists. Missing-target
  candidates in the codes went from 83 to 8 as false-positive patterns were read and fixed.
- One Lean tree per instrument and a recomputed exception list, instead of one theorem per
  reference: kernel time is proportional to tree size per theorem.
- A defect is "verified" only with a Lean theorem, a passing audited build and a confirmed
  review. An AI review is labelled as such everywhere it appears.
- Repealed targets whose repealing act keeps the old rule applicable stay potential defects.
- The full-text dataset is not committed, because DRE states no licence.
- Manifest hashes of dataset files are taken over the uncompressed content: gzip output
  differs between Python builds (found by running the tests on two versions).

## Open, in order of value

1. **A lawyer reads the 27 findings.** The review file is prepared for it: one paragraph of
   reasons and the URLs of the acts per finding.
2. **Decide on redistribution and automated access** (docs/limitations.md): whether to
   commit `datasets/snapshots/`, and whether to ask INCM about scheduled access.
3. **Finish the catalog** (`python -m ptlaw catalog`, about 65 minutes at one request per
   second), then match numbered acts to consolidated diplomas so that `not_ingested`
   references can name their target.
4. **Widen the corpus** to the instruments the nine codes cite most; the `external_named`
   and `not_ingested` findings give the list.
5. **Measure recall** of the reference grammar on a hand-annotated sample of articles.
6. **Resolve the alíneas of lists that follow a shared head**, and references to chapters,
   sections and annexes.
7. **Second snapshot and diff**, the first step of the monitoring design.
8. Add a linter.

## Environment notes

- Lean was installed with Homebrew `elan-init`; the toolchain `leanprover/lean4:v4.36.0` is
  under `~/.elan`.
- Developed on Python 3.15; tests also pass on 3.14. CI runs on 3.12.
