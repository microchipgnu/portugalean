"""A throwaway workspace: the fixture snapshot imported into a temporary database,
with every path the pipeline writes to pointed inside a temporary directory."""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
from pathlib import Path

from ptlaw import paths

REAL_ROOT = paths.ROOT
FIXTURE = REAL_ROOT / "datasets" / "fixtures" / "snapshot"
AS_OF = "2026-12-10"
_PATCHED = ("ROOT", "BUILD_DIR", "DB_PATH", "DATASETS_DIR", "MANIFESTS_DIR", "SNAPSHOTS_DIR", "REPORTS_DIR", "LEAN_DIR")


def quiet(*_args, **_kwargs) -> None:
    pass


class Workspace:
    """`with Workspace() as ws:` imports the fixture and redirects ptlaw.paths."""

    def __enter__(self) -> "Workspace":
        self._saved = {name: getattr(paths, name) for name in _PATCHED}
        self.root = Path(tempfile.mkdtemp(prefix="ptlaw-test-"))
        paths.ROOT = self.root
        paths.BUILD_DIR = self.root / "build"
        paths.DB_PATH = paths.BUILD_DIR / "ptlaw.sqlite"
        paths.DATASETS_DIR = self.root / "datasets"
        paths.MANIFESTS_DIR = paths.DATASETS_DIR / "manifests"
        paths.SNAPSHOTS_DIR = paths.DATASETS_DIR / "snapshots"
        paths.REPORTS_DIR = self.root / "reports"
        paths.LEAN_DIR = self.root / "verification" / "PtLaw"
        paths.LEAN_DIR.mkdir(parents=True)
        for name in ("lakefile.toml", "lean-toolchain", "lake-manifest.json"):
            if (REAL_ROOT / name).exists():
                shutil.copy(REAL_ROOT / name, self.root / name)
        shutil.copy(REAL_ROOT / "verification" / "PtLaw" / "Basic.lean", paths.LEAN_DIR / "Basic.lean")

        from ptlaw.ingestion.export import import_snapshot

        import_snapshot(AS_OF, in_dir=FIXTURE, log=quiet)
        return self

    def __exit__(self, *_exc) -> None:
        for name, value in self._saved.items():
            setattr(paths, name, value)
        shutil.rmtree(self.root, ignore_errors=True)

    def db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(paths.DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn

    def link_a_name(self) -> str:
        """Print the act cited by Código Civil, art. 1937.º, al. d), as a link, the way DRE does in
        Decreto Legislativo Regional n.º 28/2011/A, art. 31.º, and return the words of the citation."""
        words = 'artigo 2192.º do <a href="https://diariodarepublica.pt/dr/detalhe/lei/1"><u>Código Civil'
        conn = self.db()
        conn.execute("UPDATE provision SET text = replace(text, 'artigo 2192.º', ?) WHERE id LIKE '%#b1/art-1937%'", (words + "</u></a>",))
        conn.commit()
        conn.close()
        return "n.º 3 do " + words

    def reference(self, source_local: str, quote: str) -> sqlite3.Row:
        """The reference made by provision `...#<source_local>` with exactly this quote."""
        conn = self.db()
        rows = conn.execute("SELECT * FROM reference WHERE source_id LIKE ? AND quote = ?", (f"%#{source_local}", quote)).fetchall()
        conn.close()
        assert len(rows) == 1, f"{len(rows)} references from {source_local} quoting {quote!r}"
        return rows[0]
