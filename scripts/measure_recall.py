#!/usr/bin/env python3
"""Measure how many printed citations the reference grammar misses, on a marked sample of articles.

`datasets/recall/recall-1.jsonl` holds 400 articles in which two AI readers marked every
citation of an article, número, alínea or subalínea without seeing the program's references
(datasets/recall/README.md). This script rebuilds the references from the committed snapshot
and compares. It reads the sample and writes nothing: no marked citation enters the pipeline.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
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
from ptlaw.analysis.pipeline import extract_and_resolve
from ptlaw.cli import DEFAULT_AS_OF
from ptlaw.ingestion.export import import_snapshot

SAMPLE = paths.ROOT / "datasets" / "recall" / "recall-1.jsonl"
SEED, SIZE = "recall-1", 400
MARKED = ("artigo", "numero", "alinea", "sub")
TARGET = ("target_article", "target_numero", "target_alinea", "target_sub")


def draw(article_ids) -> list[str]:
    """The articles with the smallest hash of the seed and their id: anyone can redo the draw."""
    return sorted(article_ids, key=lambda i: hashlib.sha256(f"{SEED}|{i}".encode()).hexdigest())[:SIZE]


def read_sample(path: Path = SAMPLE) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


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


def outcome(citation: dict, reference: dict | None) -> str:
    if reference is None:
        return "missed"
    if reference["status"] not in (M.RESOLVED, M.RESOLVED_REVOKED, M.RESOLVED_SUSPENDED):
        return "left open"
    return "right target" if label(reference, TARGET) == label(citation) else "other target"


def interval(per_article: list[Counter], hit, total) -> tuple[float, float]:
    """95% bootstrap interval that redraws whole articles: citations of one article are not independent."""
    rng = random.Random(SEED)
    shares = []
    for _ in range(2000):
        picked = rng.choices(per_article, k=len(per_article))
        shares.append(sum(hit(c) for c in picked) / max(1, sum(total(c) for c in picked)))
    shares.sort()
    return shares[49], shares[1949]


def measure(db: sqlite3.Connection, sample: list[dict]) -> tuple[list[Counter], list[tuple], list[dict]]:
    per_article, differences, extra = [], [], []
    for row in sample:
        found = [dict(r) for r in db.execute("SELECT * FROM reference WHERE source_article_id = ? ORDER BY start", (row["article"],))]
        pairs = pair(row["citations"], found)
        counts = Counter(outcome(c, r) for c, r in zip(row["citations"], pairs))
        per_article.append(counts)
        differences += [(row["article"], outcome(c, r), c) for c, r in zip(row["citations"], pairs) if outcome(c, r) in ("missed", "other target")]
        used = {id(r) for r in pairs if r is not None}
        extra += [r for r in found if id(r) not in used]
    return per_article, differences, extra


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--as-of", default=DEFAULT_AS_OF)
    as_of = parser.parse_args().as_of
    sample = read_sample()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ptlaw.sqlite"
        import_snapshot(as_of, db_path=path, log=lambda _: None)
        extract_and_resolve(db_path=path, log=lambda _: None)
        with closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            in_force = [r[0] for r in db.execute("SELECT id FROM provision WHERE kind = 'artigo' AND status = 'in_force'")]
            if [row["article"] for row in sample] != draw(in_force):
                sys.exit("The sample is not the draw of this snapshot.")
            per_article, differences, extra = measure(db, sample)
    total = sum(per_article, Counter())
    marked = total.total()
    print(f"{len(sample)} of {len(in_force)} articles in force, {marked} marked citations")
    for name in ("right target", "left open", "other target", "missed"):
        print(f"  {name:13}{total[name]:5}")
    seen = (lambda c: c.total() - c["missed"]), (lambda c: c.total())
    right = (lambda c: c["right target"]), (lambda c: c["right target"] + c["other target"])
    for name, (hit, base) in (("found", seen), ("right, of those given a target", right)):
        low, high = interval(per_article, hit, base)
        print(f"{name}: {hit(total)} of {base(total)} = {hit(total) / base(total):.1%} (95% interval {low:.1%} to {high:.1%})")
    for article, what, c in differences:
        print(f"  {what}: {article} [{c['start']}] {' / '.join(filter(None, label(c)))} in {c['quote']!r}")
    print(f"{len(extra)} references where no reader marked a citation: {dict(Counter(r['status'] for r in extra))}")
    for r in extra:
        print(f"  {r['status']}: {r['source_article_id']} [{r['start']}] {r['quote']!r}")


if __name__ == "__main__":
    main()
