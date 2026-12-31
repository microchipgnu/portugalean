# Marked citations, for measuring recall

`recall-1.jsonl` holds 400 articles of the nine codes with every citation of an article, número,
alínea or subalínea in them. `python scripts/measure_recall.py` compares it with the references
the program extracts. It is a measuring stick: nothing in the pipeline reads it.
`recall-2.jsonl` does the same for 400 articles of the other acts ([below](#the-acts-outside-the-nine-codes)).

**The marks were made by AI agents, not by people.** A person correcting a line is welcome.

## How the first was made

1. **Draw.** The articles in force of snapshot 2026-12-10 (5,858), ordered by
   `sha256("recall-1|" + article id)`; the first 400. The script redoes the draw and stops if the
   file does not match it.
2. **Two readers.** Claude Opus 5.5 (A) and DeepSeek V4.1 Flash (B) each read every article and
   listed its citations, without seeing the program's references, its code or each other. They
   were told to read and not to search with expressions.
3. **Comparison.** The two lists and the program's were lined up, and every citation that was
   not in all three was read in its sentence. The readers agree on 720 of the 722. Two are
   marked by A alone ("neste artigo", "número anterior") and are citations. B alone marked a
   pronoun ("nele"), which is left out. In 12 more, B put "artigo anterior" or
   "artigo seguinte" in the column of the número; the file has A's columns.
4. **A net for what all three missed.** Every other occurrence of "artigo", "n.º", "número",
   "alínea", "anterior", "seguinte", an ordinal or a letter with a parenthesis in the 400 articles
   was listed and read. None was a citation of a numbered provision.

## What counts

One line per printed label at the deepest level: "n.os 1 e 2 do artigo 5.º" is two, a range is
its two ends. `artigo`, `numero`, `alinea` and `sub` are the target as a reader understands it, so
"número anterior" in n.º 3 has `numero` 2. `act` is the act the sentence names, and is empty when
it names none; the script does not compare it. `readers` says who marked it. `form` is:

| form | example |
|---|---|
| `printed` | "n.º 2 do artigo 5.º" |
| `relative` | "número anterior", "artigo seguinte" |
| `pointed` | "neste artigo", "mesmo número" |
| `open` | "números anteriores": no single target, the level is left empty |

Left out: chapters, sections, titles and annexes, which the program does not resolve
(docs/limitations.md), whole acts cited with no provision, and "as disposições seguintes".

## The acts outside the nine codes

`recall-2.jsonl` was made the same way on 31 December 2026: the 400 articles with the smallest
`sha256("recall-2|" + article id)` among the 144,974 in force outside the nine codes, from 347
acts, 220 of them with a citation. The readers were Claude Opus 5.6 (A) and DeepSeek V4.1 Flash
(B). The committed snapshot holds only the nine codes, so the script needs the database of the
whole corpus; it redoes the draw and checks every quote there:

```
make full-offline
python scripts/measure_recall.py --db build/full/build/ptlaw.sqlite
```

Of the 1,298 marks, 424 are inside the wording an article quotes for another act, which the program
notes and does not read. The other 874, in the program of 28 December (0668f37) and with the
rules written from this sample:

| outside quoted wording | before | after |
|---|---|---|
| found | 811 of 874 | the same |
| found, without Decreto-Lei n.º 24/2024, art. 7.º | 807 of 815, 99.0% (98.0% to 99.8%) | the same |
| right, of those given a target | 515 of 571, 90.2% (76.0% to 99.0%) | 531 of 540, 98.3% (96.4% to 99.8%) |

Both columns use the limits of quoted wording that the program has now. The intervals draw whole
articles again, and a few articles carry most of the errors:

- **One misprint is 55 of the 63 misses.** `Os artigos 2.º, 3.º, 6.º, 7.º; 8.º, 9.º ... e 99.º do
  Decreto-Lei n.º 152-D/2017` (Decreto-Lei n.º 24/2024, art. 7.º): the list ends at the semicolon,
  and its first four articles are read as those of the citing act. No other act in the corpus
  has this misprint, so there is no rule for it.
- **Five misses are in articles DRE keeps under a fragment id**, which are not searched
  (docs/limitations.md). The other three are `neste preceito`, `alíneas b) e seguintes` and
  `subalíneas anteriores`.
- **40 of the 56 wrong targets were one kind:** the act's name is printed as a link, and the
  citation was read as one of the citing act (Decreto Legislativo Regional n.º 28/2011/A,
  art. 31.º). Seven more took a number of a table or of a part of an annex for the act's own.
- **Nine wrong targets remain:** the four of the misprint; two articles of a regulation named
  further on (Decreto-Lei n.º 67/2020, art. 8.º); two números of a regime printed inside art. 228.º
  of Lei n.º 83-C/2013 and read as that law's own art. 3.º (Lei n.º 2/2020, art. 376.º); and one
  `artigo 361.º, alínea a)` read without its letter (Lei n.º 59/2007, annex, art. 362.º).

The rules were written from these errors, so the figure after them says nothing about new text.

Four differences from the first file. `act` is empty when the sentence names the act being read,
and the script compares it, by number or by name: the same article of another act is a wrong
target. A número or a letter of an annex has no `artigo`. Every mark of B is also one of A; 165 are of A alone, 161 of them in art. 7.º of Decreto-Lei n.º 24/2024, nearly
all notes of renumbering inside the quoted wording (`[Anterior alínea i)]`). And seven of B's
seventeen batches were read twice: during the first pass A's answers lay in the folder B read
from, so those answers were thrown away.
