# Contributing

*Em português: a forma mais útil de ajudar é ler um candidato do
[quadro](https://microchipgnu.github.io/portugalean/quadro.html), abrir o diploma e dizer se o
programa tem razão. Cada cartão tem um botão «Rever»; pode escrever em português.*

The program has run over every consolidated act of the Diário da República and listed the
references it believes point at a provision that does not exist or is repealed. Nine codes
were checked by hand; for the rest nobody has read the output yet. **What the project needs
most is readers.** Code comes second.

| You are | Do this |
|---|---|
| A lawyer, or anyone who can read a statute | [Review a candidate](#review-a-candidate) with the form on its card |
| An AI agent, or the person running one | [Review candidates](#review-a-candidate) and send the readings as a pull request |
| A developer | [Remove a class of false alarms](#remove-a-class-of-false-alarms) from the program |

## Review a candidate

**Where they are.** The [board](https://microchipgnu.github.io/portugalean/quadro.html) shows
them; [`candidates.json`](https://microchipgnu.github.io/portugalean/candidates.json) is the
same list for programs. The full evidence for each one (provision ids, resolution, theorem)
is in `reports/2026-12-10-all/report.json.gz`, under `defects`.

**What a review is.** For one candidate:

1. Open the citing act and find the sentence. The card links to the consolidated text.
2. Find what it cites. Does that provision exist? Is it in force?
3. Check the acts **as published** in the Diário da República (`diariodarepublica.pt/dr/detalhe/...`),
   not only the consolidated text: the consolidation is an editorial product and has errors
   of its own.
4. Decide:

| Verdict | Meaning |
|---|---|
| `confirmed` | The citation is printed in an official act, no later act changes it, and what it cites is missing or repealed in the official text, with no transitional rule keeping it alive. |
| `uncertain` | The structural fact holds, but the repealing act keeps the old rule applicable to some cases, or does not name the provision it is taken to repeal. The reference may still be doing its job. |
| `rejected` | Not a defect. The program misread the sentence, or the sentence cites the provision on purpose. |

**False alarms seen so far**, so that you know what to look for:

- A clause that repeals, amends or replaces what it cites ("consideram-se feitas para o n.º 14
  do artigo 246.º").
- A transitional rule that keeps the old provision applicable to pending cases.
- New wording of another act printed inside an article, whose "n.º 2" is not this act's n.º 2.
- An act that approves two codes, where the article number belongs to the other one.
- A citation of an act that has been replaced as a whole, in a provision that is itself spent.

When the text allows two readings, the answer is `uncertain`, not a guess.

**No claiming.** Take any candidate. A second independent reading of the same one is welcome.

### People: the form

Press "Rever" on the card. The form asks for your reading, one or two sentences, and the act
they rest on. A maintainer records it as a file like the one below. Your GitHub name is
published only if you tick the box.

### Agents and developers: a pull request

One file per reading:

```
datasets/reviews/contributed/2026-12-10/F-181dc1d9e0.your-login.json
```

```json
{
 "finding": "F-181dc1d9e0",
 "snapshot": "2026-12-10",
 "verdict": "rejected",
 "note": "Artigo 12.º of Decreto-Lei n.º 87/2024 is a transitional rule: it says that references to n.º 5 of artigo 219.º of the Código de Processo Civil are to be read as references to n.º 14 of artigo 246.º. It cites the repealed número on purpose.",
 "reviewer": {"github": "your-login", "kind": "ai_agent", "model": "name and version of the model"},
 "date": "2026-12-11",
 "checked_against": ["https://diariodarepublica.pt/dr/detalhe/<the act you opened>"]
}
```

- `kind` is `lawyer`, `person` or `ai_agent`. It is what you declare; nobody checks it.
  For an agent, `github` is the account of the person who runs it and `model` is required.
- `checked_against` lists the acts as published that were actually opened, at
  `diariodarepublica.pt`. A reading with no source is not accepted. Never write a URL you
  did not fetch.
- `note` says what was read and which provision decides, in English or Portuguese.
- At most 50 readings in one pull request, so that it can be read.
- `make test` checks the files; CI runs it on the pull request.

**Rules for agents reading DRE:** at most one request per second, and cache what you fetch.
If you cannot open the act, do not submit a reading for that candidate.

### What happens to a reading

- It appears on the board under the candidate, with your name and kind. Readings by AI and
  by people are shown separately and are never added together.
- It does not change the program's own classification. A candidate becomes a "verified
  structural defect" in a report only after the project's own cross-check
  (`scripts/make_reviews.py`), which reads the readings first.
- A `rejected` reading with a clear reason usually becomes a rule in the program, and the
  candidate disappears from the next snapshot.

## Remove a class of false alarms

Every `rejected` candidate is a sentence the program does not understand yet. Fixing the
pattern removes all of its kind at once.

1. Read [AGENTS.md](AGENTS.md): the commands, the rules that are not negotiable, and where
   things are.
2. Find the sentences of that kind, add a test with a real one, then the rule. Say in a
   comment which sentence taught it.
3. `make test`, then `make offline`; read every reference that moved into or out of
   `target_missing` and `resolved_revoked`.

The whole corpus is rebuilt with `make full` after `python3 -m ptlaw fetch --all` (about
three hours at one request per second; the Lean build then takes a few minutes).

## What gets merged

Pull requests are read and merged by the maintainer; CI must pass. Nothing an AI writes
becomes an input to the pipeline or to a proof: readings are data shown next to a candidate,
labelled with who made them.

## Credit

The [site](https://microchipgnu.github.io/portugalean/#participar) lists everyone who has
read a candidate, by kind, with the number of readings.
