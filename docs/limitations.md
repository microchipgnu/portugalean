# Limitations

What the results do not show, and what a reader should check before relying on them.

## The source

- **The consolidated text has no legal value.** Decreto-Lei n.º 83/2016, art. 2.º, describes
  it as "texto consolidado, sem valor legal". It is an editorial product of INCM. An error
  in the consolidation appears here as an error in the law. The cross-check against the acts
  as published covers the 32 defect candidates and nothing else.
- **DRE has no documented API.** The pipeline uses the internal endpoints of the website
  (docs/research.md, Part 2). They can change without notice; the client then stops with an
  error instead of ingesting something else.
- **DRE's site states no licence and no rule on automated access.** Since 2023 the law lets
  INCM "celebrar acordos, com ou sem contrapartidas financeiras, para acesso automatizado"
  (docs/research.md, section 1). The project owner states that they have permission to crawl
  DRE and to redistribute the text, which is public legislation. On that basis:
  - the normalized dataset with full text is committed under `datasets/snapshots/`. It is
    INCM's consolidated text, unchanged; it is not an official version and has no legal value;
  - the pipeline keeps to one request per second, caches everything and never fetches in
    parallel.
  Anyone reusing the dataset elsewhere should check the terms that apply to them.
- **Snapshots contain the future.** The text "as in force on 2026-12-10" includes nine
  articles of the Código de Processo Civil whose wording enters into force on 2027-06-10.
  They are flagged (`not_yet_in_force`), not removed.
- **DRE's metadata is not always consistent.** 31 articles are marked in force while their
  whole text is "(Revogado.)" (treated as repealed, and flagged); 98 more are marked in force
  and keep their wording while DRE's own latest amendment note says "Revogado pelo/a ..."
  (treated as repealed, and flagged `status_note_conflict`). The note is DRE's editorial
  reading: for the chapter on enfiteuse of the Código Civil the acts it names abolish the
  institute without naming the articles. Where the article's text has a "(Revogado.)" inside,
  the note may concern that part alone and the state field is followed; 14 have an entry into
  force earlier than the date of their own wording; the Constitution's ELI is malformed.
- **Repeal dates exist only for articles.** A repealed número or alínea is recognised by its
  text, "(Revogado.)"; DRE does not say when or by which act. The cross-check finds that in
  the amending acts.

## Coverage

- **Nine instruments** out of the 6,120 consolidated diplomas DRE lists. 341 references name
  something outside them (235 named instruments, 88 numbered acts, 18 EU acts); they are
  reported as external or missing source data. Whether those targets exist is unknown.
- **The catalog is partial** in this snapshot: headers for 2,260 of 6,120 diplomas.
  `python -m ptlaw fetch --all` completes it while it downloads every diploma. Until it is complete,
  a numbered act cannot always be matched to a consolidated diploma.
- **One snapshot.** Earlier wordings of provisions are not ingested. A reference in a
  transitional rule to "the wording before Lei X" cannot be checked.
- **Only the consolidated diplomas.** Acts as published are fetched one by one for the
  cross-check, not ingested as a corpus.

## The structure parser

- Units below the article are **derived**, not given. The parser follows the numbering
  (`1 -`, `a)`, `i)`, `1)`) and reports an anomaly when the sequence breaks: 11 articles.
  A missing unit in one of those is never reported as a defect.
- 154 article labels do not match DRE's own number field (`identifier_format`); the label
  wins, and the mismatch is recorded.
- Tables, formulas and annex lists inside an article stay inside the unit they follow.

## The reference parser and resolver

- **Recall is unmeasured.** A citation the grammar does not recognise at all is not counted
  anywhere. The 40-reference sample measures whether resolved references are right, not how
  many references were missed. Known misses: in `as alíneas a) do n.º 2 do artigo 65.º e c) do n.º 1 do artigo 67.º` the
  bare `c)` is lost and the second citation is read as n.º 1 of artigo 67.º; references to
  chapters, sections and annexes are not resolved.
- **2,138 references are `unsupported`**: 1,566 sit inside quoted amending text and 572 are
  open sets or plural relative forms. They are not analysed.
- **800 are `ambiguous`.** The policy prefers this to a wrong answer; some of them hide real
  defects.
- **A reference that resolves is not thereby correct.** A citation of artigo 12.º where
  artigo 13.º was meant passes. Structural analysis cannot see that.
- **Lists are judged item by item.** In `n.os 3, 4, 6 e 10 do artigo 72.º` only n.º 10 is
  flagged, although the article has been renumbered since the sentence was written and the
  other numbers may also point at the wrong content.
- **Approving and amending decrees** (body 0 of each diploma) are parsed, but almost
  everything they say about the code is historical. They contribute no defects.

## The findings

- **"Repealed target" is a statement about text.** Repealing acts often keep the repealed
  rule applicable to earlier facts. Where the cross-check found such a clause the verdict is
  `uncertain` (6 findings). Where it found none, there may still be one in an act that was
  not fetched.
- **"Structural defect" is not "legal defect".** Most of the 20 are stale cross-references
  that any practitioner reads past. A few change what the sentence says on its face.
- **The reviewer was an AI agent.** It read the official texts and wrote down its reasons,
  one paragraph per finding (`scripts/make_reviews.py`). No lawyer has reviewed the verdicts.
  Treat them as a prepared file for a legal reviewer, not as a legal opinion.
- **One confirmed finding has no Lean theorem** (Código do IRC art. 51.º n.º 1 b), "número
  anterior" in a first número): the model has no way to say "the número before the first".
  It stays a potential defect.

## The proofs

- Lean proves properties of the **encoded dataset**. It does not prove that the dataset is
  the law, nor that the citations were read correctly (docs/methodology.md, trust boundary).
- The key encoding allows numbers below 100,000 per field and at most three-letter article
  suffixes. Every provision in the nine codes fits; an instrument that does not would fail
  at generation, not silently.
- A clean Lean build of the nine codes takes about 15 seconds of wall time (67 seconds of
  CPU time) on the laptop it was developed on. Kernel evaluation costs roughly
  0.3 ms per tree node per theorem, so the design of a few large theorems per instrument
  matters at scale; the whole consolidated corpus has not been tried.

## The tooling

- No linter is configured. CI runs on Python 3.12; local development used 3.14 and 3.15.
