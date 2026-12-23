# Marked citations, for measuring recall

`recall-1.jsonl` holds 400 articles of the nine codes with every citation of an article, número,
alínea or subalínea in them. `python scripts/measure_recall.py` compares it with the references
the program extracts. It is a measuring stick: nothing in the pipeline reads it.

**The marks were made by AI agents, not by people.** A person correcting a line is welcome.

## How it was made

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
