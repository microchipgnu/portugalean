"""Turn raw DRE snapshots into normalized provisions.

DRE delivers a flat, ordered list of *fragments* (diploma, annex, book, chapter,
..., article), each with a parent pointer, a status and dates. This module:

* assigns every article to a numbering **body** (see ``assign_bodies``);
* gives every provision a canonical id that does not depend on DRE row ids;
* splits each article's text into números, alíneas, subalíneas and items
  (``ptlaw.parsers.structure``), marking those as derived;
* keeps DRE's amendment notes as structured rows;
* records everything it could not interpret in ``extraction_issue``.

The original text is stored unmodified.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import Counter

from ptlaw import paths
from ptlaw.corpus import CorpusEntry
from ptlaw.db import connect
from ptlaw.ingestion.fetch import _SITEMAP_LOC, canonical_json, load_snapshot, sha256_hex
from ptlaw.parsers.structure import parse_article

# DRE's TipoFragmentoId, as observed across the corpus (docs/research.md).
FRAGMENT_KINDS = {
    1: "capitulo", 3: "subseccao", 4: "parte", 5: "subtitulo", 6: "subdivisao",
    7: "assinatura", 8: "seccao", 9: "divisao", 11: "artigo", 12: "livro",
    13: "titulo", 14: "anexo", 15: "diploma",
}  # fmt: skip
# DRE's VersaoEstadoId. 2 was seen only on provisions "Suspenso pelo/a ...".
STATUS = {6: "in_force", 4: "revoked", 2: "suspended"}
_ONLY_REVOKED = re.compile(r"\(?\s*Revogad[oa]s?\s*\.?\s*\)?\.?", re.IGNORECASE)

_NO_DATE = "1900-01-01"
_ELI_CONS = re.compile(r"/eli/([^/]+)/([^/]+)/(\d{4})/[a-z]+/cons/")
_ARTICLE_NAME = re.compile(
    r"Artigo\s+(\d+)\s*\.?\s*[ºo°]?\s*(?:-\s*([A-Z]{1,3}))?\s*\.?", re.IGNORECASE
)
_AMENDMENT = re.compile(
    r"^\s*(?P<action>\w+)\s+pel[oa]/a\s+(?:(?P<article>[^\[]*?)\s*d[oa]/a\s*)?\[L\]\s*"
    r"(?:<a\b[^>]*?href=\"(?P<url>[^\"]+)\"[^>]*>)?(?P<title>.*?)(?:</a>)?\s*\[/L\]"
    r"(?:.*?em vigor a partir de\s+(?P<date>\d{4}-\d{2}-\d{2}))?",
    re.DOTALL,
)
_ACTIONS = {
    "alterado": "alterado", "revogado": "revogado", "aditado": "aditado",
    "rectificado": "retificado", "retificado": "retificado", "suspenso": "suspenso",
}  # fmt: skip


def _date(value: str | None) -> str | None:
    day = (value or "")[:10]
    return day if day and day != _NO_DATE else None


def _hash(*parts) -> str:
    return hashlib.sha256(canonical_json(parts)).hexdigest()


def instrument_id(header: dict, entry: CorpusEntry) -> str:
    """Canonical id from the consolidated ELI; from the DRE key when DRE gives none."""
    eli = header["ConsolidadaConteudoDetalhe"]["DiplomaFrag"].get("ELI", "")
    match = _ELI_CONS.search(eli)
    if match:
        return f"pt/{match.group(1)}/{match.group(2).lower()}/{match.group(3)}"
    return f"pt/{entry.tipo}/{entry.key}"


def article_designation(name: str) -> str | None:
    """"Artigo 1422.º-B" -> "1422-B"; "Artigo único" -> "unico"; None if unreadable."""
    name = name.strip()
    match = _ARTICLE_NAME.fullmatch(name)
    if match:
        return match.group(1) + (f"-{match.group(2).upper()}" if match.group(2) else "")
    if re.fullmatch(r"Artigo\s+[úu]nico\.?", name, re.IGNORECASE):
        return "unico"
    return None


def assign_bodies(fragments: list[dict]) -> tuple[dict[str, int], list[dict]]:
    """Group articles into numbering scopes ("bodies").

    A diploma often carries several article sequences that each start at 1: the
    approving decree's own articles, and one or more annexes (the Código Civil is
    an annex of Decreto-Lei n.º 47344). "Artigo 2.º" is therefore not unique
    within a diploma; (body, designation) is.

    Articles are grouped by their top-level container. Groups are taken in
    document order and each joins the first body whose designations it does not
    collide with; otherwise it opens a new body. This keeps the Constitution
    (Princípios fundamentais, Partes I-IV: one sequence 1-296) in a single body
    and separates a decree from the code it approves.

    Returns ({row id of article: body}, [body descriptions]).
    """
    by_id = {f["frag"]["Id"]: f for f in fragments}

    def top_level(fragment: dict) -> dict | None:
        while fragment["level"] > 1:
            fragment = by_id[fragment["frag"]["PaiId"]]
        return fragment

    groups: dict[str, dict] = {}
    for fragment in fragments:
        if fragment["kind"] != "artigo" or fragment["level"] == 0:
            continue
        top = top_level(fragment)
        is_root_article = top is fragment
        key = "root" if is_root_article else top["frag"]["Id"]
        group = groups.setdefault(
            key, {"label": "Diploma" if is_root_article else top["frag"]["Name"].strip(), "articles": []}
        )
        group["articles"].append(fragment)

    bodies: list[dict] = []
    assignment: dict[str, int] = {}
    for group in groups.values():
        designations = {a["designation"] for a in group["articles"] if a["designation"]}
        for index, body in enumerate(bodies):
            if not (designations & body["designations"]):
                break
        else:
            index = len(bodies)
            bodies.append({"designations": set(), "labels": [], "articles": 0})
        body = bodies[index]
        body["designations"] |= designations
        body["labels"].append(group["label"])
        body["articles"] += len(group["articles"])
        for article in group["articles"]:
            assignment[article["frag"]["Id"]] = index

    described = [
        {
            "body": index,
            # Several containers sharing one sequence are the diploma's own text.
            "label": body["labels"][0] if len(body["labels"]) == 1 else "Diploma",
            "containers": body["labels"],
            "articles": body["articles"],
        }
        for index, body in enumerate(bodies)
    ]
    return assignment, described


def parse_amendment(raw: str) -> dict:
    match = _AMENDMENT.match(raw)
    if not match:
        return {"action": "other", "raw": raw}
    title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", match.group("title"))).strip()
    url = match.group("url")
    return {
        "action": _ACTIONS.get(match.group("action").lower(), "other"),
        "amending_title": title or None,
        "amending_url": f"https://diariodarepublica.pt{url}" if url and url.startswith("/") else url,
        "amending_article": (match.group("article") or "").strip() or None,
        "effective_date": match.group("date"),
        "raw": raw,
    }


def normalize_instrument(conn: sqlite3.Connection, entry: CorpusEntry, as_of: str) -> dict:
    header, snapshot, meta = load_snapshot(paths.RAW_DIR, entry, as_of)
    detail = header["ConsolidadaConteudoDetalhe"]
    inst_id = instrument_id(header, entry)
    issues: list[tuple[str | None, str, str]] = []

    fragments = []
    for item in snapshot["LegConsBase"]["List"]:
        frag, version = item["ConsolidacaoFragmento"], item["FragmentoVersao"]
        kind = FRAGMENT_KINDS.get(version["TipoFragmentoId"])
        if kind is None:
            kind = "outro"
            issues.append((None, "unknown_fragment_type", f"TipoFragmentoId {version['TipoFragmentoId']} on {frag['FullName']!r}"))
        fragments.append({
            "frag": frag, "version": version, "item": item, "kind": kind, "level": item["Nivel"],
            "designation": article_designation(frag["Name"]) if kind == "artigo" else None,
        })  # fmt: skip

    body_of, bodies = assign_bodies(fragments)
    principal = _principal_body(entry, bodies)

    rows: list[dict] = []
    amendments: list[tuple] = []
    id_of_row: dict[str, str] = {}
    seen_ids: set[str] = set()
    ord_counter = 0

    for fragment in fragments:
        frag, version, kind = fragment["frag"], fragment["version"], fragment["kind"]
        status = STATUS.get(version["VersaoEstadoId"])
        if status is None:
            status = "in_force"
            issues.append((None, "unknown_status", f"VersaoEstadoId {version['VersaoEstadoId']} on {frag['FullName']!r}"))
        body = body_of.get(frag["Id"])
        prov_id = f"{inst_id}#frag-{version['FragmentoId']}"
        if kind == "artigo":
            if fragment["designation"] is None:
                issues.append((prov_id, "unreadable_article_label", f"cannot read an article number from {frag['Name']!r}"))
            else:
                candidate = f"{inst_id}#b{body}/art-{fragment['designation']}"
                if candidate in seen_ids:
                    issues.append((prov_id, "duplicate_article", f"{frag['Name']!r} occurs twice in body {body}; second kept under its fragment id"))
                else:
                    prov_id = candidate
            _check_identificacao(issues, prov_id, frag["Name"], version.get("Identificacao", ""), fragment["designation"])
        seen_ids.add(prov_id)
        id_of_row[frag["Id"]] = prov_id

        text = version.get("Texto") or ""
        version_date, valid_from = _date(version.get("DataVersao")), _date(version.get("DataEntradaVigor"))
        if kind == "artigo" and status == "in_force" and _ONLY_REVOKED.fullmatch(re.sub(r"<[^>]+>", "", text).strip()):
            # DRE's state field says "in force", its text says "(Revogado.)". The text
            # is what a reader of the law sees; the state is kept in dre_estado.
            status = "revoked"
            issues.append((prov_id, "status_text_conflict", "DRE marks the article in force (VersaoEstadoId 6) but its whole text is '(Revogado.)'; treated as repealed"))
        if kind == "artigo" and valid_from and valid_from > as_of:
            issues.append((prov_id, "not_yet_in_force", f"wording of {version_date} enters into force on {valid_from}, after the snapshot date {as_of}; DRE serves it already"))
        if kind == "artigo" and valid_from and version_date and valid_from < version_date:
            issues.append((prov_id, "entry_into_force_before_version", f"entry into force {valid_from} precedes the date of the version, {version_date}"))
        row = {
            "id": prov_id, "instrument_id": inst_id,
            "parent_id": id_of_row.get(frag.get("PaiId") or ""),
            "article_id": prov_id if kind == "artigo" else None,
            "kind": kind, "body": body, "label": frag["Name"].strip(),
            "designation": fragment["designation"],
            "epigrafe": (version.get("Epigrafe") or frag.get("Epigrafe") or "").strip() or None,
            "text": text, "path": frag["FullName"], "ord": ord_counter, "level": fragment["level"],
            "text_start": None, "text_end": None, "status": status,
            "version_date": version_date, "valid_from": valid_from,
            "effects_date": _date(version.get("DataProducaoEfeitos")),
            "suspended_date": _date(version.get("DataSuspensao")),
            "repealed_on": (valid_from or version_date) if status == "revoked" else None,
            "dre_fragment_id": version["FragmentoId"], "dre_version_id": version["Id"],
            "dre_identificacao": version.get("Identificacao") or None,
            "dre_tipo_fragmento": version["TipoFragmentoId"], "dre_estado": version["VersaoEstadoId"],
            "provenance": "dre:fragment", "structure_ok": 1,
        }  # fmt: skip
        rows.append(row)
        ord_counter += 1

        for seq, raw in enumerate(fragment["item"]["AlteracoesList"]["List"]):
            parsed = parse_amendment(raw)
            if parsed["action"] == "other":
                issues.append((prov_id, "unparsed_amendment_note", raw[:200]))
            amendments.append((
                prov_id, seq, parsed["action"], parsed.get("amending_title"), parsed.get("amending_url"),
                parsed.get("amending_article"), parsed.get("effective_date"), raw,
            ))  # fmt: skip

        if kind == "artigo" and prov_id.rpartition("#")[2].startswith("b"):
            structure = parse_article(text)
            if structure.anomalies:
                row["structure_ok"] = 0
                issues.append((prov_id, "structure_anomaly", "; ".join(structure.anomalies)[:300]))
            unit_ids: dict[int, str] = {}
            for unit, ancestors in structure.walk():
                parent = unit_ids[id(ancestors[-1])] if ancestors else prov_id
                unit_id = f"{parent}/{_UNIT_PREFIX[unit.kind]}-{unit.designation}"
                if unit_id in seen_ids:
                    # Same marker twice under one parent: keep both, flag the article.
                    row["structure_ok"] = 0
                    unit_id = f"{unit_id}~{unit.start}"
                    issues.append((prov_id, "duplicate_unit", f"{unit.kind} {unit.designation} repeats in {frag['Name']!r}"))
                seen_ids.add(unit_id)
                unit_ids[id(unit)] = unit_id
                revoked = status == "revoked" or unit.revoked or any(a.revoked for a in ancestors)
                rows.append({
                    **row, "id": unit_id, "parent_id": parent, "article_id": prov_id, "kind": unit.kind,
                    "label": _unit_label(unit), "designation": unit.designation, "epigrafe": None,
                    "text": text[unit.start:unit.end],
                    "path": row["path"] + "".join(f" > {_unit_label(u)}" for u in (*ancestors, unit)),
                    "ord": ord_counter, "level": row["level"] + len(ancestors) + 1,
                    "text_start": unit.start, "text_end": unit.end,
                    "status": "revoked" if revoked else status,
                    # A unit's own repeal date is not recorded by DRE below article level.
                    "repealed_on": row["repealed_on"],
                    "dre_fragment_id": None, "dre_version_id": None, "dre_identificacao": None,
                    "dre_tipo_fragmento": None, "dre_estado": None, "provenance": "derived:text",
                })  # fmt: skip
                ord_counter += 1

    for row in rows:
        row["content_hash"] = _hash(
            row["kind"], row["label"], row["designation"], row["epigrafe"], row["text"],
            row["status"], row["version_date"], row["valid_from"],
        )
    content_hash = _hash([(row["id"], row["content_hash"]) for row in rows])

    legis, frag_detail = detail.get("DiplomaLegis") or {}, detail["DiplomaFrag"]
    eli = frag_detail.get("ELI", "")
    if not _ELI_CONS.search(eli):
        issues.append((None, "malformed_eli", f"DRE reports the consolidated ELI as {eli!r}"))
    link = legis.get("LinkSitemap") or ""
    year = int(entry.key.split("-")[0])
    instrument = {
        "id": inst_id, "slug": entry.slug, "name": (frag_detail.get("Designacao") or entry.name).strip(),
        "tipo_diploma": (detail.get("TipoDiploma") or {}).get("Tipo"),
        "acronimo": (detail.get("TipoDiploma") or {}).get("Acronimo"),
        "numero": (legis.get("Numero") or "").strip() or None, "ano": year,
        "sumario": (legis.get("Sumario") or "").strip() or None,
        "emissor": (legis.get("Emissor") or "").strip() or None,
        "publication_date": _date(legis.get("DataPublicacao")),
        "eli_consolidated": eli or None, "dre_tipo": entry.tipo, "dre_key": entry.key,
        "diploma_legis_id": frag_detail.get("DiplomaLegisId"), "source_url": entry.url,
        "original_url": f"https://diariodarepublica.pt{link}" if link else None,
        "as_of": as_of, "last_consolidated": snapshot.get("DataUltimaConsolidada") or None,
        "consolidation_id": snapshot.get("CurrentConsolidacaoId") or None,
        "retrieved_at": meta["retrieved_at"], "raw_sha256": meta["snapshot_sha256"],
        "content_hash": content_hash, "principal_body": principal,
        "bodies": json.dumps(bodies, ensure_ascii=False),
    }  # fmt: skip

    _replace_instrument(conn, instrument, rows, amendments, issues)
    kinds = Counter(row["kind"] for row in rows)
    return {
        "id": inst_id, "slug": entry.slug, "name": instrument["name"], "source_url": entry.url,
        "eli_consolidated": instrument["eli_consolidated"], "as_of": as_of,
        "last_consolidated": instrument["last_consolidated"], "consolidation_id": instrument["consolidation_id"],
        "publication_date": instrument["publication_date"], "retrieved_at": meta["retrieved_at"],
        "raw_sha256": meta["snapshot_sha256"], "content_hash": content_hash,
        "fragments": len(fragments), "provisions": len(rows), "articles": kinds["artigo"],
        "derived_units": sum(kinds[k] for k in _UNIT_PREFIX),
        "bodies": bodies, "principal_body": principal,
        "extraction_issues": dict(Counter(code for _, code, _ in issues)),
    }  # fmt: skip


_UNIT_PREFIX = {"numero": "n", "alinea": "al", "subalinea": "sub", "item": "item"}


def _unit_label(unit) -> str:
    return {
        "numero": f"n.º {unit.designation}", "alinea": f"alínea {unit.designation})",
        "subalinea": f"subalínea {unit.designation})", "item": f"{unit.designation})",
    }[unit.kind]  # fmt: skip


def _principal_body(entry: CorpusEntry, bodies: list[dict]) -> int:
    """The body the instrument's short name refers to: the one with most articles.

    For every corpus entry this is checked against what inspection showed on
    2026-12-10 (the code is the largest sequence); a future layout change that
    made a different body the largest would show up as a manifest diff.
    """
    if not bodies:
        raise ValueError(f"{entry.slug}: no articles found")
    return max(bodies, key=lambda body: body["articles"])["body"]


def _check_identificacao(issues, prov_id, name, identificacao, designation) -> None:
    """DRE keeps the article number twice (label and Identificacao); they should agree."""
    if not identificacao or designation is None:
        return
    normalized = re.sub(r"[.\sºo°]", "", identificacao).upper()
    if normalized != designation.upper():
        issues.append((prov_id, "identifier_mismatch", f"label {name!r} but Identificacao {identificacao!r}"))
    elif identificacao != designation:
        issues.append((prov_id, "identifier_format", f"Identificacao {identificacao!r} for label {name!r}"))


def _replace_instrument(conn, instrument, rows, amendments, issues) -> None:
    inst_id = instrument["id"]
    with conn:
        for table in ("amendment",):
            conn.execute(f"DELETE FROM {table} WHERE provision_id IN (SELECT id FROM provision WHERE instrument_id = ?)", (inst_id,))
        conn.execute("DELETE FROM provision WHERE instrument_id = ?", (inst_id,))
        conn.execute("DELETE FROM extraction_issue WHERE instrument_id = ?", (inst_id,))
        conn.execute("DELETE FROM instrument WHERE id = ? OR slug = ?", (inst_id, instrument["slug"]))
        conn.execute(
            f"INSERT INTO instrument ({', '.join(instrument)}) VALUES ({', '.join('?' * len(instrument))})",
            list(instrument.values()),
        )
        columns = list(rows[0])
        conn.executemany(
            f"INSERT INTO provision ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
            [[row[c] for c in columns] for row in rows],
        )
        conn.executemany("INSERT INTO amendment VALUES (?, ?, ?, ?, ?, ?, ?, ?)", amendments)
        conn.executemany(
            "INSERT INTO extraction_issue VALUES (?, ?, ?, ?)",
            [(inst_id, prov_id, code, detail) for prov_id, code, detail in issues],
        )


def load_catalog(conn: sqlite3.Connection) -> int:
    """Load the consolidated-diploma catalog (if it was fetched) into the database."""
    path = paths.RAW_DIR / "catalog" / "headers.jsonl"
    if not path.exists():
        return 0
    records = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            records[(record["tipo"], record["key"])] = record
    with conn:
        conn.execute("DELETE FROM catalog")
        conn.executemany(
            "INSERT INTO catalog VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    r["tipo"], r["key"], r.get("acronimo"), (r.get("numero") or "").lower() or None,
                    int(r["key"].split("-")[0]), r.get("designacao"), r.get("titulo"), r.get("eli"),
                    r.get("data_publicacao"), r.get("link_sitemap"), r.get("error"),
                )
                for r in records.values()
            ],
        )  # fmt: skip
    return len(records)


def normalize_corpus(entries: list[CorpusEntry], as_of: str, *, log=print) -> dict:
    conn = connect(paths.DB_PATH)
    instruments = []
    for entry in entries:
        summary = normalize_instrument(conn, entry, as_of)
        instruments.append(summary)
        log(
            f"  {entry.slug}: {summary['articles']} articles, {summary['derived_units']} derived units, "
            f"bodies {[(b['label'], b['articles']) for b in summary['bodies']]}, issues {summary['extraction_issues']}"
        )
    catalog = load_catalog(conn)
    sitemap = paths.RAW_DIR / "catalog" / "sitemap.xml"
    manifest = {
        "schema": "ptlaw-manifest/1",
        "as_of": as_of,
        "source": "Diário da República Eletrónico (diariodarepublica.pt), Legislação Consolidada",
        "instruments": instruments,
        # The known universe: what DRE lists as consolidated, and how much of that list
        # has had its header fetched. The instruments above are the ingested subset.
        "catalog_listed": len(_SITEMAP_LOC.findall(sitemap.read_text("utf-8"))) if sitemap.exists() else None,
        "catalog_entries": catalog,
    }
    paths.MANIFESTS_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = paths.MANIFESTS_DIR / f"{as_of}.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", "utf-8")
    log(f"normalize: {len(instruments)} instruments -> {paths.DB_PATH}; manifest {manifest_path}")
    conn.close()
    return manifest


__all__ = ["normalize_corpus", "normalize_instrument", "assign_bodies", "article_designation", "parse_amendment", "sha256_hex"]
