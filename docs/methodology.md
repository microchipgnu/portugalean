# Methodology

How a sentence in a code becomes a finding, and what stands behind each claim.

## 1. From text to references

DRE's consolidated text has no links from a citation to the provision it cites. References
are found by a grammar written for Portuguese legislative drafting
(`ptlaw/parsers/references.py`). No statistical or language model is involved at any step.

The grammar reads:

- ascending chains: `alínea b) do n.º 3 do artigo 15.º do Código do Trabalho`;
- descending chains: `artigo 116.º, n.os 1 e 2`;
- lists and ranges at every level: `artigos 240.º a 242.º`, `alíneas a) a j), p) e q)`;
- relative forms: `número anterior`, `artigo seguinte`, `presente artigo`, `mesmo diploma`,
  also `precedente`, `antecedente`, `subsequente`;
- instruments: the nine codes by their names and acronyms, numbered acts
  (`Lei n.º 34/2009, de 14 de julho`), EU acts, named instruments, and the anaphors
  `o Código`, `o referido diploma`;
- shared heads: in `alínea e) do n.º 2 e do n.º 3 do artigo 1097.º` the first chain takes
  its article from the second.

It records the exact words and their offsets in the article, and what the text leaves
unsaid. It never looks at the corpus.

## 2. Resolution

`ptlaw/analysis/pipeline.py` decides what each citation points at. Its rule is that a
target is reported missing only when the text leaves no other reading. Each reference ends
in one status:

| Status | Meaning |
|---|---|
| `resolved` | the named provision exists and is in force |
| `resolved_revoked`, `resolved_suspended` | it exists and is marked repealed or suspended |
| `target_missing` | the instrument is in the corpus, the provision is not in it |
| `ambiguous` | the text does not determine the target |
| `not_ingested` | a numbered national act that is not in the corpus |
| `external_named` | an instrument cited by a name that is not in the corpus |
| `eu` | a European Union act |
| `historical` | the citing article is itself repealed, an approving law speaks of the code as it then stood, or the clause amends or repeals what it cites |
| `unsupported` | a pattern recognised and deliberately not resolved |
| `unverifiable_structure` | the target article could not be split reliably |
| `parser_error` | the resolver failed on the article (none in the current run) |

Rules that keep false positives out, each found by reading real cases:

- **Not ingested is not broken.** Only references into one of the ingested instruments can
  be `target_missing` or `resolved_revoked`. A test enforces this.
- **Any other plausible reading means `ambiguous`**: an article number that may belong to
  an instrument named later in the sentence, an alínea that may belong to a provision cited
  just before, an enumeration that ends in an instrument, a possessive (`na sua alínea b)`).
- **A shared head lowers confidence**, unless the target is missing under both readings.
- **Quoted text is not the law speaking.** Citations inside «…» (amending text quoted by an
  approving law) are `unsupported`.
- **Open sets are not enumerated.** `artigos 481.º e seguintes` counts as a reference to the
  first article only; plural relative forms (`números anteriores`) are `unsupported`.
- **Approving decrees speak of the past.** Their unqualified article numbers are
  `ambiguous`; their named references to the code are low confidence, and `historical`
  when the provision has since been repealed.
- **A clause that changes what it cites is not a reference to today's text.** `São revogados
  os artigos 14.º a 18.º-A ... do Decreto Legislativo Regional n.º 5/2003/A`, `Os artigos
  162.º ... e 173.º do Decreto-Lei n.º 314/78 ... passam a ter a seguinte redacção`, and
  anything under a heading such as `Norma revogatória` or `Alteração ao ...`: a repealed or
  missing target there is `historical`. `na sua redação atual` does not make a clause amending.
- **Names outside the nine codes come from the acts themselves.** An instrument is known by
  DRE's designation and by the name under which its own summary or first articles approve
  it (`Aprova o Código de Procedimento e de Processo Tributário`), never from a sentence
  that speaks of another act (`... que aprova o Código ...`). Such a name means what the act
  annexes, not the decree's own articles. Names are compared without the letters the 1990
  spelling agreement dropped (`Infracções`, `Infrações`). A name carried by two instruments
  means the one that still has articles in force; if both or neither do, it is `ambiguous`.
- **A repealed parent explains a missing child.** `alínea a) do n.º 2` where n.º 2 is
  repealed is a reference to a repealed provision, not to a missing one.
- **Unreliable structure is not evidence.** If the structure parser saw an irregularity in
  the target article, a missing unit there is `unverifiable_structure`.

## 3. Classification

`ptlaw/analysis/findings.py` turns statuses into the categories of the brief.

| Classification | From |
|---|---|
| verified structural defect | `target_missing`, `resolved_revoked` or `resolved_suspended`, when all four conditions below hold |
| potential defect requiring legal review | the same statuses, when any condition fails |
| valid historical reference | `historical` |
| ambiguous reference | `ambiguous` |
| external reference | `eu`, `external_named` |
| missing source data | `not_ingested`, `unverifiable_structure`, and data anomalies |
| unsupported reference pattern | `unsupported` |
| parser error | `parser_error` |
| rejected after review | a defect candidate that the review found wrong; it stays visible |

A finding is a **verified structural defect** only if:

1. the resolver's confidence is high;
2. the citation writes the target out, or cites nothing else (a provision in the middle of
   a range such as `alíneas a) a d)` is only implied);
3. a Lean theorem states the fact, and the Lean build that contains it passed the check
   (`build/lean_check.json` carries the hash of the manifest it checked; a stale result
   does not count);
4. a review with verdict `confirmed` is on file.

"Structural defect" means: a provision in force cites something that does not exist, or
that is repealed, in the same snapshot. It says nothing about the legal effect. Courts and
lawyers routinely read past such slips.

Candidates are ranked: verified before potential; missing targets before repealed ones;
high confidence before lower; single citations before list members.

Other analyses in the report:

- **Data anomalies**: identifier formats that differ from the label, articles marked in
  force whose text is "(Revogado.)", entry into force earlier than the wording's own date,
  wordings not yet in force on the snapshot date, irregular numbering, a malformed ELI.
- **Circular references**: strongly connected components of the article graph. Reported as
  measurements; mutual citation is ordinary drafting.
- **References affected by amendments**: resolved references whose target article has a
  newer wording than the citing article (1,563 in the current run). A review queue, not a
  list of defects.

## 4. Cross-check against the acts as published

The consolidated text has no legal value; the Diário da República as published does. For
every defect candidate, `python -m ptlaw crosscheck` fetches the acts that wrote the citing
article and the target article (from DRE's amendment notes) and records in
`build/crosscheck.json`:

- the latest act that prints the citing sentence: the citation, with up to 90 characters
  before it and 60 after, must appear inside the citing article as that act prints it;
- how every later act prints the citing número (`[...]`, `...`, `(Anterior n.º 2.)`): a
  later act printing other words would contradict the consolidated text;
- the target article as the amending acts print it, any line that shows the target as
  `(Revogado.)`, and any repeal clause that names the article;
- lines of the repealing act that may keep the repealed rule alive (transitional clauses).

A reviewer then reads that evidence and records a verdict in `datasets/reviews/<as-of>.json`:

| Verdict | Meaning |
|---|---|
| `confirmed` | the citation is printed in an official act, no later printing changes it, the target is missing or repealed in the official text, and no transitional rule keeps it alive |
| `uncertain` | the structural fact holds, but the repealing act keeps the repealed rule applicable to some cases, or does not name the provision it is taken to repeal, so the reference may still be doing its job |
| `rejected` | the finding is wrong |

For snapshot 2026-12-10 all 32 candidates were reviewed: 23 confirmed, 9 uncertain, none
rejected. The citing words were found in an act as published for all 32. **The reviewer was
an AI agent, not a lawyer**, and each record says so. The verdict table is in
`scripts/make_reviews.py`, with one paragraph of reasons per finding.

Two patterns were removed during the review because reading them showed they were not
defects: an approving law listing the articles it repeals (now `historical`), and a
possessive reference (`na sua alínea d)`, now `ambiguous`).

A sample of resolved references was also read: the 40 with the smallest
`sha256("sample-1|" + uid)`, source sentence against target text. All 40 point at the
provision the sentence means; one is coarser than what is written (an article where the
text names one of its alíneas).

## 5. Lean

### What is encoded

For each instrument: every article, número, alínea, subalínea and item as a `Node` (key,
status, date of the wording) in a binary search tree ordered by a number computed from the
key; the provisions that contain a citation; and every reference whose target lies in that
instrument, as a pair (reference id, target key). 27,205 provisions; 1,262 structural
containers are left out, because the resolver does not resolve references to chapters or
sections.

### What is proved, per instrument

| Theorem | Statement |
|---|---|
| `tree_wf` | the tree is a search tree with all keys in range |
| `keys_unique` | no two provisions have the same key |
| `parents_exist` | every número, alínea and subalínea has its parent in the tree |
| `sources_exist` | every provision that contains a citation exists |
| `exceptions_eq` | the list of references that do not land on a provision in force, **recomputed by Lean from the data**, equals the list the pipeline claims |
| `refs_resolve` | every reference not on that list points at a provision that exists and is in force |
| `absent_<uid>` | no provision of the instrument has the key the citation names |
| `repealed_<uid>`, `suspended_<uid>` | the cited provision exists and has that status |

`exceptions_eq` is what ties the findings to the data: if the pipeline left out a broken
reference, or listed a sound one, the kernel finds the computed list different and the
build fails. The tests do exactly that to a copy of the data and expect the failure.

### Trust boundary

Checked by the Lean kernel: the statements above, about the generated data.

Not checked by Lean, and therefore trusted:

- that the data matches DRE's consolidated text (the normalizer and structure parser);
- that DRE's consolidated text matches the Diário da República (addressed by the
  cross-check, for defect candidates only);
- that the grammar read each citation correctly (addressed by the review and the sample);
- that the key encoding in `leangen.py` is faithful (tests check that ids round-trip
  through keys and that keys are unique; `Key.code_inj` is proved in Lean);
- Lean's kernel and the three axioms it reports.

### How the proofs are kept honest

`scripts/check_lean.py` runs three checks and fails unless all pass:

1. a source guard: no `sorry`, `admit`, `axiom`, `native_decide`, `unsafe`, `opaque`,
   `implemented_by`, `extern`, `partial` or `csimp` anywhere under `verification/`;
2. `lake build` with the pinned toolchain (`leanprover/lean4:v4.36.0`, no dependencies);
3. `#print axioms` for all 115 theorems: only `propext`, `Classical.choice` and `Quot.sound`
   may appear, which are the axioms `decide` and `omega` rely on.

Data theorems are closed by `decide +kernel`, which evaluates in the kernel itself and
adds no axiom. No AI output is an input to any proof.

## 6. Reproducing

```
make all          # fetch from DRE (cached afterwards), then the whole pipeline
make reviews      # cross-check against the acts as published, record verdicts, re-classify
make test
```

Without network, given a dataset snapshot: `make offline`. Without either: `make test` and
`make check` run on what is committed (the fixture and the generated Lean data).
