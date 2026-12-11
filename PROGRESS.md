# Progress

Last updated 2026-12-11. The repository was made public on 2026-12-10.

## Milestones

| # | Milestone | State |
|---|---|---|
| 1 | Research of sources, with tested endpoints | done: docs/research.md |
| 2 | Data model with stable identifiers and temporal fields | done: `ptlaw/db.py`, `schemas/`, docs/architecture.md |
| 3 | Ingestion pipeline for the initial corpus | done for the nine codes; every consolidated diploma DRE lists is now in the raw cache (6,069 of 6,120; the other 51 have no consolidated text at DRE). The committed snapshot of the nine codes still carries the partial catalog (2,260 headers) |
| 4 | Reference parser and resolver, dependency graph | done: 12,812 references, incoming and outgoing queries |
| 5 | Static analysis with the eight classifications | done |
| 6 | Lean 4 verification | done: 27,205 provisions, 115 theorems, axiom audit clean |
| 7 | Reports (JSON and Markdown) and manual cross-check | done: 32 of 32 candidates cross-checked, 40 resolved references sampled |
| 8 | Monitoring | design only, in docs/architecture.md, as the brief asks |
| 9 | Tests, CI, documented commands | 49 tests; CI runs them, the Lean check and the schema checks on every push |
| 10 | Final report | delivered with this state |

## Measured results (snapshot 2026-12-10)

From `reports/2026-12-10/report.json`.

| | |
|---|---:|
| Instruments / provisions / articles | 9 / 28,467 / 6,065 |
| References | 12,812 |
| resolved | 9,415 |
| unsupported | 2,138 |
| ambiguous | 800 |
| external_named / not_ingested / eu | 235 / 88 / 18 |
| historical | 85 |
| resolved_revoked | 24 |
| target_missing | 8 |
| unverifiable_structure | 1 |
| parser_error | 0 |
| Defect candidates | 32 |
| verified structural defects | 22 (7 missing targets, 15 repealed targets) |
| potential defects | 10 (7 with a transitional clause in the repealing act, 2 whose repeal no act states in words, 1 not encodable in Lean) |
| Review verdicts | 23 confirmed, 9 uncertain, 0 rejected |
| Resolved-reference sample | 40 read, 40 correct |
| Data anomalies | 321 |
| Lean | 115 theorems audited, axioms `propext`, `Classical.choice`, `Quot.sound` only |

## The whole corpus (snapshot 2026-12-10, not reviewed)

From `reports/2026-12-10-all/report.json.gz`, produced by `make full`. Nobody has read these
candidates; the 22 verified ones are those of the nine codes.

| | |
|---|---:|
| Instruments / provisions / articles | 6,068 / 1,094,953 / 187,457 |
| References | 406,473 |
| resolved | 226,115 |
| unsupported | 70,027 |
| historical | 47,823 |
| ambiguous | 33,282 |
| external_named / not_ingested / eu | 11,649 / 6,924 / 5,139 |
| resolved_revoked | 3,185 |
| target_missing | 1,317 |
| unverifiable_structure | 1,012 |
| Defect candidates | 4,502 (22 verified, 4,480 potential; 4,361 with a kernel-checked theorem) |
| Instruments with no article in force | 1,817 |
| Lean | 1,035,145 provisions encoded, 52,923 theorems audited, the same three axioms |

Running it needed four changes, none of which alters the nine codes: Lean module names
derived from the act's identifier, repeated designations numbered by key, numbering bodies
found through the parent chain where DRE gives a nested fragment level 0, and an index for
the neighbouring-reference query.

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
- After comparing results with [pt_lean](https://github.com/luistodobom/pt_lean), which reads
  DRE's amendment notes, three of its ideas were taken up, written from scratch here: an
  article whose latest note is a repeal counts as repealed even where DRE's state field says
  in force (98 articles in the nine codes, 5 new candidates); a repeal that is published but
  not yet in effect leaves the article in force and is reported separately; and an act
  outside the nine codes is also known by the name under which it approves its code.
  Citations inside clauses that amend or repeal what they cite are `historical`.
- The full-text dataset was first kept out of Git because DRE states no licence. It was
  committed on 2026-12-10, after the owner confirmed permission to crawl and to redistribute.
- The whole corpus is run in a copy (`make full`) and only its report is committed, so the
  reviewed dataset of the nine codes and its proofs stay as they were published.
- Readings from outside are data shown next to a candidate, in two tiers that are never
  added together (AI, people); "lawyer" is self-declared. They do not feed `analyze`.
- Manifest hashes of dataset files are taken over the uncompressed content: gzip output
  differs between Python builds (found by running the tests on two versions).

## Open, in order of value

1. **A lawyer reads the 32 findings.** The review file is prepared for it: one paragraph of
   reasons and the URLs of the acts per finding. The site and the issue form now ask for it.
2. **The 4,480 unread candidates of the whole corpus get read**, by people and by AI agents
   (CONTRIBUTING.md), and each class of false alarm found becomes a resolver rule. Known
   classes: clauses that redirect references ("consideram-se feitas para"), citations of
   acts replaced as a whole, acts that approve two codes.
3. **Measure recall** of the reference grammar on a hand-annotated sample of articles.
4. **Resolve the alíneas of lists that follow a shared head**, and references to chapters,
   sections and annexes.
5. **Second snapshot and diff**, the first step of the monitoring design.
6. Add a linter.

## Environment notes

- Lean was installed with Homebrew `elan-init`; the toolchain `leanprover/lean4:v4.36.0` is
  under `~/.elan`.
- Developed on Python 3.15; tests also pass on 3.14. CI runs on 3.12.
