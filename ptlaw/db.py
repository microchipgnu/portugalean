"""The local SQLite database: schema and connection.

One file, ``build/ptlaw.sqlite``, rebuilt from the raw cache (or from a dataset
snapshot). It is a build product, never committed. Column meanings are documented
in docs/architecture.md and mirrored in schemas/*.schema.json.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS instrument (
    id               TEXT PRIMARY KEY,   -- canonical, e.g. pt/dec-lei/47344/1966
    slug             TEXT UNIQUE,        -- corpus short name, e.g. cc
    name             TEXT NOT NULL,      -- DRE designation, e.g. "Código Civil - CC"
    tipo_diploma     TEXT,               -- "Decreto-Lei"
    acronimo         TEXT,               -- ELI type, "dec-lei"
    numero           TEXT,
    ano              INTEGER,
    sumario          TEXT,
    emissor          TEXT,
    publication_date TEXT,               -- of the original diploma
    eli_consolidated TEXT,               -- as DRE reports it (may be malformed, kept verbatim)
    dre_tipo         TEXT NOT NULL,
    dre_key          TEXT NOT NULL,
    diploma_legis_id TEXT,
    source_url       TEXT NOT NULL,
    original_url     TEXT,               -- the diploma as published
    as_of            TEXT NOT NULL,      -- snapshot date: the text as in force on this day
    last_consolidated TEXT,              -- date of DRE's latest consolidation
    consolidation_id TEXT,
    retrieved_at     TEXT,
    raw_sha256       TEXT,               -- hash of the raw DRE answer
    content_hash     TEXT,               -- hash over the normalized provisions
    principal_body   INTEGER NOT NULL,   -- body that the instrument's short name designates
    bodies           TEXT NOT NULL       -- JSON: [{"body":0,"label":"...","articles":23}, ...]
);

CREATE TABLE IF NOT EXISTS provision (
    id            TEXT PRIMARY KEY,      -- <instrument>#b1/art-1691/n-1/al-e, or <instrument>#frag-<id>
    instrument_id TEXT NOT NULL REFERENCES instrument(id),
    parent_id     TEXT,
    article_id    TEXT,                  -- enclosing article (itself, for an article)
    kind          TEXT NOT NULL,         -- diploma, anexo, livro, ..., artigo, numero, alinea, subalinea, item
    body          INTEGER,               -- numbering scope within the instrument; NULL above article level
    label         TEXT,                  -- as printed: "Artigo 1691.º", "Capítulo II"
    designation   TEXT,                  -- normalized: "1691", "10-A", "2", "e", "ii"
    epigrafe      TEXT,
    text          TEXT,                  -- original Portuguese text, unmodified
    path          TEXT,                  -- "Diploma > Anexo > Livro IV > ... > Artigo 1691.º"
    ord           INTEGER NOT NULL,      -- document order within the instrument
    level         INTEGER NOT NULL,
    text_start    INTEGER,               -- derived units: slice of the article text
    text_end      INTEGER,
    status        TEXT NOT NULL,         -- in_force | revoked | suspended
    version_date  TEXT,                  -- date of the act that produced this wording
    valid_from    TEXT,                  -- entry into force of this wording, when DRE records it
    effects_date  TEXT,
    suspended_date TEXT,
    repealed_on   TEXT,                  -- entry into force of the repeal
    dre_fragment_id TEXT,                -- stable across consolidations
    dre_version_id  TEXT,
    dre_identificacao TEXT,              -- DRE's own number field, kept verbatim
    dre_tipo_fragmento INTEGER,
    dre_estado    INTEGER,
    provenance    TEXT NOT NULL,         -- dre:fragment | derived:text
    structure_ok  INTEGER NOT NULL DEFAULT 1,  -- articles: 0 if the unit parser saw an anomaly
    content_hash  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS provision_instrument ON provision(instrument_id, ord);
CREATE INDEX IF NOT EXISTS provision_article ON provision(article_id);
CREATE INDEX IF NOT EXISTS provision_lookup ON provision(instrument_id, body, kind, designation);

CREATE TABLE IF NOT EXISTS amendment (
    provision_id    TEXT NOT NULL REFERENCES provision(id),
    seq             INTEGER NOT NULL,
    action          TEXT NOT NULL,       -- alterado | revogado | aditado | retificado | suspenso | reposto | republicado | inconstitucional | other
    amending_title  TEXT,
    amending_url    TEXT,
    amending_article TEXT,
    effective_date  TEXT,
    raw             TEXT NOT NULL,       -- DRE's note, verbatim
    PRIMARY KEY (provision_id, seq)
);

CREATE TABLE IF NOT EXISTS extraction_issue (
    instrument_id TEXT NOT NULL,
    provision_id  TEXT,
    code          TEXT NOT NULL,
    detail        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS catalog (
    tipo TEXT NOT NULL, key TEXT NOT NULL,
    acronimo TEXT, numero TEXT, ano INTEGER, designacao TEXT, titulo TEXT, eli TEXT,
    data_publicacao TEXT, link_sitemap TEXT, error TEXT,
    PRIMARY KEY (tipo, key)
);
CREATE INDEX IF NOT EXISTS catalog_number ON catalog(acronimo, numero, ano);

CREATE TABLE IF NOT EXISTS reference (
    id               INTEGER PRIMARY KEY,
    uid              TEXT NOT NULL UNIQUE, -- stable while the citing text and its reading do not change
    source_id        TEXT NOT NULL REFERENCES provision(id),  -- smallest unit containing the citation
    source_article_id TEXT NOT NULL,
    source_scope     TEXT NOT NULL,      -- principal | other_body (approving decree, other annexes)
    quote            TEXT NOT NULL,      -- exact source text of the whole citation
    start            INTEGER NOT NULL,   -- offsets within the source ARTICLE text
    end              INTEGER NOT NULL,
    ref_type         TEXT NOT NULL,      -- internal | external | eu | relative | annex
    is_range_end     INTEGER NOT NULL DEFAULT 0,
    target_instrument TEXT,              -- canonical instrument id, when identified
    target_instrument_text TEXT,         -- how the text names it
    target_body      INTEGER,
    target_article   TEXT,
    target_numero    TEXT,
    target_alinea    TEXT,
    target_sub       TEXT,               -- subalínea or item
    target_sub_kind  TEXT,
    target_id        TEXT,               -- provision id, when resolved
    method           TEXT NOT NULL,      -- how the target was determined
    status           TEXT NOT NULL,      -- see ptlaw/analysis/model.py
    confidence       TEXT NOT NULL,      -- high | medium | low
    note             TEXT
);
CREATE INDEX IF NOT EXISTS reference_source ON reference(source_article_id);
CREATE INDEX IF NOT EXISTS reference_target ON reference(target_id);
-- `analyze` counts, for each reference, the references read from the same words; without
-- this index that count scans the table once per reference.
CREATE INDEX IF NOT EXISTS reference_span ON reference(source_id, start, "end");

CREATE TABLE IF NOT EXISTS finding (
    id            TEXT PRIMARY KEY,      -- F-<reference uid>, or D-<hash> for a data anomaly
    kind          TEXT NOT NULL,         -- reference | data
    reference_id  INTEGER REFERENCES reference(id),
    provision_id  TEXT,                  -- where it was found
    classification TEXT NOT NULL,        -- see ptlaw/analysis/model.py
    rule          TEXT NOT NULL,
    rank          INTEGER,               -- 1 = most serious; NULL when not a defect candidate
    explanation   TEXT NOT NULL,
    evidence      TEXT NOT NULL,         -- JSON
    lean_theorem  TEXT,
    review        TEXT                   -- JSON: the manual cross-check, when there is one
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn
