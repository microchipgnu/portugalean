"""Cut a small, real dataset snapshot out of the database: datasets/fixtures/snapshot/.

A handful of articles from three codes, with their containers, amendment notes and
extraction issues, in the same format as `python -m ptlaw export`. The tests import
it and run the whole pipeline on it without touching the network.

The articles are chosen for what they exercise: a citation of an alínea that does not
exist (Código do Trabalho, arts. 285.º and 463.º), a relative citation left pointing
at a repealed número by a renumbering (Código de Processo Civil, art. 249.º), a
citation that was not updated when its target moved (Código Civil, art. 1937.º, next
to art. 2195.º, which was), a shared head (Código de Processo Civil, art. 1102.º),
articles that DRE's notes say are repealed while its state field says in force (Código
Civil, arts. 1505.º and 1506.º, cited by art. 1531.º), and
citations of acts outside the corpus (Código Civil art. 1775.º, Código de Processo
Civil art. 730.º, Código do Trabalho art. 334.º).
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ptlaw import paths  # noqa: E402
from ptlaw.db import connect  # noqa: E402
from ptlaw.ingestion.export import export_snapshot  # noqa: E402
from ptlaw.ingestion.normalize import _hash  # noqa: E402

ARTICLES = {
    "pt/lei/7/2009": ["3", "285", "334", "462", "463", "498"],
    "pt/dec-lei/47344/1966": ["1505", "1506", "1531", "1775", "1937", "2192", "2194", "2195"],
    "pt/lei/41/2013": ["248", "249", "730", "1097", "1098", "1102"],
}


def main() -> int:
    source = sqlite3.connect(paths.DB_PATH)
    source.row_factory = sqlite3.Row
    as_of = source.execute("SELECT max(as_of) FROM instrument").fetchone()[0]
    with tempfile.TemporaryDirectory() as tmp:
        target = connect(Path(tmp) / "fixture.sqlite")
        for instrument_id, designations in ARTICLES.items():
            instrument = dict(source.execute("SELECT * FROM instrument WHERE id = ?", (instrument_id,)).fetchone())
            marks = ",".join("?" * len(designations))
            articles = source.execute(
                f"SELECT id FROM provision WHERE instrument_id = ? AND kind = 'artigo' AND body = ? AND designation IN ({marks})",
                (instrument_id, instrument["principal_body"], *designations),
            ).fetchall()
            keep: dict[str, dict] = {}
            for article in articles:
                for row in source.execute("SELECT * FROM provision WHERE article_id = ?", (article["id"],)):
                    keep[row["id"]] = dict(row)
                parent = keep[article["id"]]["parent_id"]
                while parent and parent not in keep:  # the containers above the article
                    keep[parent] = dict(source.execute("SELECT * FROM provision WHERE id = ?", (parent,)).fetchone())
                    parent = keep[parent]["parent_id"]
            rows = sorted(keep.values(), key=lambda row: row["ord"])
            instrument["content_hash"] = _hash([(row["id"], row["content_hash"]) for row in rows])
            with target:
                target.execute(f"INSERT INTO instrument VALUES ({','.join('?' * len(instrument))})", tuple(instrument.values()))
                target.executemany(f"INSERT INTO provision VALUES ({','.join('?' * len(rows[0]))})", [tuple(row.values()) for row in rows])
                for table in ("amendment", "extraction_issue"):
                    for row in source.execute(f"SELECT * FROM {table} WHERE provision_id IN ({','.join('?' * len(keep))})", tuple(keep)):
                        target.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(row))})", tuple(row))
        target.close()
        export_snapshot(as_of, db_path=Path(tmp) / "fixture.sqlite", out_dir=paths.FIXTURES_DIR / "snapshot")
    return 0


if __name__ == "__main__":
    sys.exit(main())
