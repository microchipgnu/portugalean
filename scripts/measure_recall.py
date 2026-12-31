#!/usr/bin/env python3
"""Measure how many printed citations the reference grammar misses, on a marked sample of articles.

`datasets/recall/recall-1.jsonl` holds 400 articles of the nine codes in which two AI readers
marked every citation of an article, número, alínea or subalínea without seeing the program's
references (datasets/recall/README.md). This script rebuilds the references from the committed
snapshot and compares. `recall-2.jsonl` holds 400 articles of the other acts, which only a
database of the whole corpus has: `--db build/full/build/ptlaw.sqlite` after `make full-offline`.
The script reads the sample and writes nothing: no marked citation enters the pipeline.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ptlaw import paths
from ptlaw.analysis import model as M
from ptlaw.analysis.pipeline import _quoted_spans, extract_and_resolve
from ptlaw.cli import DEFAULT_AS_OF
from ptlaw.corpus import BY_SLUG
from ptlaw.ingestion.export import import_snapshot

FOLDER = paths.ROOT / "datasets" / "recall"
CODES, OTHERS, SIZE = "recall-1", "recall-2", 400
MARKED = ("artigo", "numero", "alinea", "sub")
TARGET = ("target_article", "target_numero", "target_alinea", "target_sub")
# A name DRE does not use for the act.
ALSO = {"código do irc": "código do imposto sobre o rendimento das pessoas coletivas"}


def draw(article_ids, seed: str = CODES) -> list[str]:
    """The articles with the smallest hash of the seed and their id: anyone can redo the draw."""
    return sorted(article_ids, key=lambda i: hashlib.sha256(f"{seed}|{i}".encode()).hexdigest())[:SIZE]


def read_sample(seed: str = CODES) -> list[dict]:
    return [json.loads(line) for line in (FOLDER / f"{seed}.jsonl").read_text(encoding="utf-8").splitlines()]


def label(row: dict, levels: tuple[str, ...] = MARKED) -> tuple[str, ...]:
    return tuple(str(row[level] or "").upper() for level in levels)


def pair(marked: list[dict], found: list[dict]) -> list[dict | None]:
    """For each marked citation, the reference that covers its words, or None.

    One printed label is one row on both sides, so each reference is used once: the same
    target first, then a reference on the same words whose target was read differently.
    """
    free = list(found)
    out: list[dict | None] = [None] * len(marked)
    for same_target in (True, False):
        for position, citation in enumerate(marked):
            if out[position] is not None:
                continue
            near = [
                r for r in free
                if r["start"] < citation["end"] and citation["start"] < r["end"]
                and (not same_target or label(r, TARGET) == label(citation))
            ]
            if near:
                best = min(near, key=lambda r: abs(r["start"] - citation["start"]) + abs(r["end"] - citation["end"]))
                out[position] = best
                free.remove(best)
    return out


def names(act: str, number: str | None, name: str) -> bool:
    """Is the act the sentence names, by number or by name, the one with this number and name?"""
    if printed := re.search(r"n\.º ([\w-]+/[\w/-]+)", act):
        return printed[1].casefold() == (number or "").casefold()
    return ALSO.get(act.casefold(), act.casefold()) in name.casefold()


def outcome(citation: dict, reference: dict | None, citing: str = "") -> str:
    """With ``citing``, the act being read, a target is also wrong when it is in another act than the
    one the sentence names, or outside the act being read when it names none."""
    if reference is None:
        return "missed"
    if reference["status"] not in (M.RESOLVED, M.RESOLVED_REVOKED, M.RESOLVED_SUSPENDED):
        return "left open"
    if citing and not (names(citation["act"], reference["target_number"], reference["target_name"]) if citation["act"] else reference["target_instrument"] == citing):
        return "other target"
    return "right target" if label(reference, TARGET) == label(citation) else "other target"


def interval(per_article: list[Counter], hit, total) -> tuple[float, float]:
    """95% bootstrap interval that redraws whole articles: citations of one article are not independent."""
    rng = random.Random(CODES)
    shares = []
    for _ in range(2000):
        picked = rng.choices(per_article, k=len(per_article))
        shares.append(sum(hit(c) for c in picked) / max(1, sum(total(c) for c in picked)))
    shares.sort()
    return shares[49], shares[1949]


def measure(db: sqlite3.Connection, sample: list[dict], seed: str, quoted: bool = True) -> tuple[list[Counter], list[tuple], list[dict]]:
    """Without ``quoted``, leave out what stands in the wording an article quotes for another act:
    the program notes one reference per expression there and does not read it (docs/methodology.md)."""
    per_article, differences, extra = [], [], []
    for row in sample:
        text = db.execute("SELECT text FROM provision WHERE id = ?", (row["article"],)).fetchone()[0] or ""
        if any(text[c["start"] : c["end"]] != c["quote"] for c in row["citations"]):
            sys.exit(f"{row['article']} does not have the text that was marked.")
        citations = row["citations"]
        found = [dict(r) for r in db.execute(
            "SELECT r.*, i.numero AS target_number, i.name AS target_name FROM reference r LEFT JOIN instrument i ON i.id = r.target_instrument"
            " WHERE r.source_article_id = ? ORDER BY r.start", (row["article"],))]
        if not quoted:
            spans = _quoted_spans(text)
            citations, found = ([c for c in side if not any(lo <= c["start"] < hi for lo, hi in spans)] for side in (citations, found))
        pairs = pair(citations, found)
        # In the nine codes nine sentences name a code printed in the same act: no check there.
        citing = row["article"].split("#")[0] if seed == OTHERS else ""
        outcomes = [outcome(c, r, citing) for c, r in zip(citations, pairs)]
        per_article.append(Counter(outcomes))
        differences += [(row["article"], what, c) for c, what in zip(citations, outcomes) if what in ("missed", "other target")]
        used = {id(r) for r in pairs if r is not None}
        extra += [r for r in found if id(r) not in used]
    return per_article, differences, extra


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--as-of", default=DEFAULT_AS_OF)
    parser.add_argument("--db", type=Path, help="a database of the whole corpus with its references: measures the acts outside the nine codes")
    args = parser.parse_args()
    seed = OTHERS if args.db else CODES
    sample = read_sample(seed)
    with tempfile.TemporaryDirectory() as tmp:
        path = args.db or Path(tmp) / "ptlaw.sqlite"
        if not args.db:
            import_snapshot(args.as_of, db_path=path, log=lambda _: None)
            extract_and_resolve(db_path=path, log=lambda _: None)
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            in_force = [
                r["id"] for r in db.execute("SELECT p.id, i.slug FROM provision p JOIN instrument i ON i.id = p.instrument_id WHERE p.kind = 'artigo' AND p.status = 'in_force'")
                if (r["slug"] in BY_SLUG) == (seed == CODES)
            ]
            if [row["article"] for row in sample] != draw(in_force, seed):
                sys.exit("The sample is not the draw of this snapshot.")
            everything, own = measure(db, sample, seed), measure(db, sample, seed, quoted=False)
    per_article, differences, extra = own
    print(f"{len(sample)} of {len(in_force)} articles in force, {sum(everything[0], Counter()).total()} marked citations, {sum(per_article, Counter()).total()} outside quoted wording")
    for name in ("right target", "left open", "other target", "missed"):
        print(f"  {name:13}{sum(everything[0], Counter())[name]:5}{sum(per_article, Counter())[name]:5}")
    seen = (lambda c: c.total() - c["missed"]), (lambda c: c.total())
    right = (lambda c: c["right target"]), (lambda c: c["right target"] + c["other target"])
    for name, counts, (hit, base) in (("found", everything[0], seen), ("found, outside quoted wording", per_article, seen), ("right, of those given a target", per_article, right)):
        total = sum(counts, Counter())
        low, high = interval(counts, hit, base)
        print(f"{name}: {hit(total)} of {base(total)} = {hit(total) / base(total):.1%} (95% interval {low:.1%} to {high:.1%})")
    for article, what, c in differences:
        print(f"  {what}: {article} [{c['start']}] {' / '.join(filter(None, label(c)))} in {c['quote']!r}")
    print(f"{len(extra)} references where no reader marked a citation: {dict(Counter(r['status'] for r in extra))}")
    for r in extra:
        print(f"  {r['status']}: {r['source_article_id']} [{r['start']}] {r['quote']!r}")


if __name__ == "__main__":
    main()
