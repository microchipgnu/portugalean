# Progress

Last updated 2026-12-11. The repository was made public on 2026-12-10.

## Milestones

| # | Milestone | State |
|---|---|---|
| 1 | Research of sources, with tested endpoints | done: docs/research.md |
| 2 | Data model with stable identifiers and temporal fields | done: `ptlaw/db.py`, `schemas/`, docs/architecture.md |
| 3 | Ingestion pipeline for the initial corpus | done for the nine codes; every consolidated diploma DRE lists is now in the raw cache (6,069 of 6,120; the other 51 have no consolidated text at DRE). The committed snapshot carries the complete catalog (6,065 headers) |
| 4 | Reference parser and resolver, dependency graph | done: 12,812 references, incoming and outgoing queries |
| 5 | Static analysis with the eight classifications | done |
| 6 | Lean 4 verification | done: 27,205 provisions, 116 theorems, axiom audit clean |
| 7 | Reports (JSON and Markdown) and manual cross-check | done: 33 of 33 candidates cross-checked, 40 resolved references sampled (and 60 of the whole corpus); for the whole corpus the evidence was gathered for every candidate and a sample of 50 was read |
| 8 | Monitoring | design in docs/architecture.md, as the brief asks; its first step exists: a second snapshot (2026-12-11) and `ptlaw diff` |
| 9 | Tests, CI, documented commands | 67 tests; CI runs them, the Lean check and the schema checks on every push |
| 10 | Final report | delivered with this state |

## Measured results (snapshot 2026-12-10)

From `reports/2026-12-10/report.json`.

| | |
|---|---:|
| Instruments / provisions / articles | 9 / 28,467 / 6,065 |
| References | 12,812 |
| resolved | 9,406 |
| unsupported | 2,138 |
| ambiguous | 807 |
| external_named / not_ingested / eu | 235 / 88 / 18 |
| historical | 86 |
| resolved_revoked | 25 |
| target_missing | 8 |
| unverifiable_structure | 1 |
| parser_error | 0 |
| Defect candidates | 33 |
| verified structural defects | 23 (7 missing targets, 16 repealed targets) |
| potential defects | 10 (7 with a transitional clause in the repealing act, 2 whose repeal no act states in words, 1 not encodable in Lean) |
| Review verdicts | 24 confirmed, 9 uncertain, 0 rejected |
| Resolved-reference sample | 40 read, 40 correct |
| Data anomalies | 320 |
| Lean | 116 theorems audited, axioms `propext`, `Classical.choice`, `Quot.sound` only |

## The whole corpus (snapshot 2026-12-10, not reviewed)

From `reports/2026-12-10-all/report.json.gz`, produced by `make full`. The 23 verified
candidates are those of the nine codes.

| | |
|---|---:|
| Instruments / provisions / articles | 6,068 / 1,094,953 / 187,457 |
| References | 404,724 |
| resolved | 224,913 |
| unsupported | 70,164 |
| historical | 48,073 |
| ambiguous | 32,620 |
| external_named / not_ingested / eu | 13,226 / 6,921 / 5,139 |
| resolved_revoked | 2,106 |
| target_missing | 827 |
| unverifiable_structure | 735 |
| Defect candidates | 2,933 (23 verified, 2,910 potential; 2,799 with a kernel-checked theorem) |
| by kind | 827 missing targets, 1,288 repealed targets, 818 targets in an act with no article in force |
| citing words found in an act as published | 2,512 |
| Read | 33 by the project's review (the nine codes), 41 contributed readings by an AI agent |
| Instruments with no article in force | 1,817 |
| Data anomalies | 23,828 |
| Lean | 1,035,294 provisions encoded, 51,361 theorems audited, the same three axioms |

The candidates were 4,502 on 2026-12-10. They fell as each class of false alarm found by
reading was given a rule (below); no rule was added without reading the references it moved.

**The sample.** For each kind, the candidates with the smallest `sha256("reading-1|" + uid)`
were read against the acts as published: 20 missing targets, 20 repealed targets, 10 targets
in a repealed act. Nine were false alarms of four kinds that then became rules, and left the
board. The readings of the other 41 are in `datasets/reviews/contributed/2026-12-10/`:

| Kind | Read | Confirmed | Uncertain | Rejected |
|---|---:|---:|---:|---:|
| missing target | 20 | 16 | 0 | 4 |
| repealed target | 14 | 7 | 4 | 3 |
| target in an act with no article in force | 7 | 3 | 2 | 2 |

Of the 9 rejected, 6 are errors of DRE's consolidated text: an act repealed as a whole whose
articles DRE still shows in force (Decreto-Lei n.º 306/2007, Decreto-Lei n.º 381/98), a número
repealed in the act and not in the consolidation, an article cut short, an article number
that the republication does not print. The other 3: a republication that a later one
replaced, a provision that did its work once, and a sentence that keeps a repealed
supplement alive on purpose.

**Two days.** The corpus was fetched again on 2026-12-11 and compared with `ptlaw diff`
(docs/limitations.md has the result).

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
- Each class of false alarm found by reading whole-corpus candidates became a rule on
  2026-12-11, with the sentence that taught it in a comment (docs/methodology.md, section 2):
  a wording in time; the budget of one year; numbers that belong to a name or to a register;
  an article number outside the act's numbering; a repealing act that says how references to
  what it repeals are read (`ambiguous`); a republication annexed to an amending act
  (`historical`); an article heading in capitals inside an article; an enumeration whose last
  member names the article (`ambiguous`). Three more came from examining DRE's data
  anomalies: a label DRE gives without the word "Artigo", an article number that a body has
  more than once, and a relative form in an article that could not be split. The classes
  found and left without a rule are listed in docs/limitations.md.
- A reading that finds DRE's consolidated text wrong and the act as published right is
  `rejected`, and names the error. Those are errors to report to DRE, not defects of the law.
- The cross-check of the whole corpus (2,529 requests to DRE, one per second) gathers
  evidence and reads nothing: the report says in which act the citing words were found, and
  the board links to it.
- Manifest hashes of dataset files are taken over the uncompressed content: gzip output
  differs between Python builds (found by running the tests on two versions).

## Open, in order of value

1. **A lawyer reads the 33 findings.** The review file is prepared for it: one paragraph of
   reasons and the URLs of the acts per finding. The site and the issue form now ask for it.
2. **The 2,859 unread candidates of the whole corpus get read**, by people and by AI agents
   (CONTRIBUTING.md), and each class of false alarm found becomes a resolver rule. The classes
   already known and not handled are in docs/limitations.md.
3. **DRE is told of the errors of consolidation** that the sample found. The owner decides.
4. **Measure recall** of the reference grammar on a hand-annotated sample of articles.
5. **Resolve the alíneas of lists that follow a shared head**, references to chapters,
   sections and annexes, and citations made from articles kept under a fragment id.
6. **A snapshot every day**, compared with the one before: the rest of the monitoring design.
7. Add a linter.

## Environment notes

- Lean was installed with Homebrew `elan-init`; the toolchain `leanprover/lean4:v4.36.0` is
  under `~/.elan`.
- Developed on Python 3.15; tests also pass on 3.14. CI runs on 3.12.
