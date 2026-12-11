"""Download consolidated diplomas from DRE into a local, content-addressed raw cache.

Layout (under ``data/raw/dre``, never committed):

    cons/<tipo>__<key>/<as-of>.header.json      the header action's answer
    cons/<tipo>__<key>/<as-of>.snapshot.json.gz every fragment in force on <as-of>
    cons/<tipo>__<key>/<as-of>.meta.json        provenance: URL, time, hashes
    catalog/headers.jsonl                       one header per consolidated diploma
    catalog/fetch-errors-<as-of>.jsonl          diplomas `fetch --all` could not download
    catalog/sitemap.xml                         DRE's list of consolidated diplomas
    catalog/sitemap-<as-of>.xml                 the same list, as downloaded for that snapshot

Downloads are resumable (a finished snapshot is never fetched twice) and
incremental (a snapshot is re-downloaded only when the header says the
consolidation changed).
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import re
from pathlib import Path
from typing import Callable

from ptlaw.corpus import CORPUS, CorpusEntry
from ptlaw.ingestion.dre import CONSOLIDATED_SITEMAP, DreClient, DreError

Log = Callable[[str], None]


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj) -> bytes:
    """Stable serialisation, so equal content always hashes equally."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _write_gz(path: Path, data: bytes) -> None:
    # mtime=0 keeps the archive byte-identical across runs.
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        gz.write(data)


def entry_dir(raw_dir: Path, tipo: str, key: str) -> Path:
    return raw_dir / "cons" / f"{tipo}__{key}"


def header_fingerprint(header: dict) -> dict:
    """The header fields that change when DRE reconsolidates a diploma."""
    detail = header.get("ConsolidadaConteudoDetalhe") or {}
    return {
        "eli": (detail.get("DiplomaFrag") or {}).get("ELI", ""),
        "data_alteracao": (detail.get("DiplomaLegis") or {}).get("DataAlteracao", ""),
    }


def latest_meta(directory: Path) -> dict | None:
    metas = sorted(directory.glob("*.meta.json"))
    return json.loads(metas[-1].read_text("utf-8")) if metas else None


def fetch_snapshot(
    client: DreClient, raw_dir: Path, entry: CorpusEntry, as_of: str, *, force: bool = False, log: Log = print
) -> dict:
    """Ensure the raw snapshot of ``entry`` as in force on ``as_of`` is cached.

    Returns the provenance record. ``status`` is one of ``cached`` (already there),
    ``unchanged`` (header identical to the previous snapshot, which is reused) or
    ``downloaded``.
    """
    directory = entry_dir(raw_dir, entry.tipo, entry.key)
    directory.mkdir(parents=True, exist_ok=True)
    meta_path = directory / f"{as_of}.meta.json"
    if meta_path.exists() and not force:
        meta = json.loads(meta_path.read_text("utf-8"))
        log(f"  {entry.slug}: cached ({meta['fragments']} fragments)")
        return {**meta, "status": "cached"}

    header = client.consolidated_header(entry.tipo, entry.key)
    fingerprint = header_fingerprint(header)
    previous = latest_meta(directory)
    if previous and not force and previous.get("fingerprint") == fingerprint:
        # Nothing was reconsolidated since the previous snapshot: reuse its bytes.
        # (A version enacted earlier but entering into force between the two dates
        # would be missed; `--force` re-downloads regardless.)
        meta = {**previous, "as_of": as_of, "reused_from": previous["as_of"], "checked_at": _now()}
        (directory / f"{as_of}.header.json").write_bytes(canonical_json(header))
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", "utf-8")
        log(f"  {entry.slug}: unchanged since {previous['as_of']}")
        return {**meta, "status": "unchanged"}

    snapshot = client.consolidated_snapshot(entry.tipo, entry.key, as_of, header)
    body = canonical_json(snapshot)
    snapshot_file = f"{as_of}.snapshot.json.gz"
    _write_gz(directory / snapshot_file, body)
    (directory / f"{as_of}.header.json").write_bytes(canonical_json(header))
    meta = {
        "slug": entry.slug,
        "tipo": entry.tipo,
        "key": entry.key,
        "as_of": as_of,
        "source_url": entry.url,
        "source": "diariodarepublica.pt screenservices LegislacaoConsolidada/LegCons_Detalhe",
        "retrieved_at": _now(),
        "module_version": client.module_version,
        "fingerprint": fingerprint,
        "snapshot_file": snapshot_file,
        "snapshot_sha256": sha256_hex(body),
        "snapshot_bytes": len(body),
        "fragments": len(snapshot["LegConsBase"]["List"]),
        "last_consolidated": snapshot.get("DataUltimaConsolidada", ""),
        "consolidation_id": snapshot.get("CurrentConsolidacaoId", ""),
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", "utf-8")
    log(f"  {entry.slug}: downloaded {meta['fragments']} fragments, {len(body):,} bytes")
    return {**meta, "status": "downloaded"}


def load_snapshot(raw_dir: Path, entry: CorpusEntry, as_of: str) -> tuple[dict, dict, dict]:
    """Return (header, snapshot, meta) from the cache, verifying the stored hash."""
    directory = entry_dir(raw_dir, entry.tipo, entry.key)
    meta = json.loads((directory / f"{as_of}.meta.json").read_text("utf-8"))
    header_as_of = as_of
    body = gzip.decompress((directory / meta["snapshot_file"]).read_bytes())
    if sha256_hex(body) != meta["snapshot_sha256"]:
        raise DreError(f"Cached snapshot of {entry.slug} is corrupt: hash mismatch")
    header = json.loads((directory / f"{header_as_of}.header.json").read_text("utf-8"))
    return header, json.loads(body), meta


# ------------------------------------------------------------------ catalog

_SITEMAP_LOC = re.compile(r"<loc>\s*https://diariodarepublica\.pt/dr/legislacao-consolidada/([^/<\s]+)/([^/<\s]+)\s*</loc>")


def consolidated_sitemap(client: DreClient, raw_dir: Path, *, refresh: bool = False, as_of: str | None = None) -> list[tuple[str, str]]:
    """(tipo, key) of every diploma DRE lists as consolidated.

    A download for snapshot ``as_of`` is also kept under that date: the list grows, and
    a snapshot's manifest says how many diplomas were listed on its own day."""
    path = raw_dir / "catalog" / "sitemap.xml"
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(client.get_text(CONSOLIDATED_SITEMAP), "utf-8")
        if as_of:
            path.with_name(f"sitemap-{as_of}.xml").write_text(path.read_text("utf-8"), "utf-8")
    return _SITEMAP_LOC.findall(path.read_text("utf-8"))


def sitemap_listed(raw_dir: Path, as_of: str) -> int | None:
    """How many consolidated diplomas DRE listed on ``as_of``, if the list is cached."""
    dated = raw_dir / "catalog" / f"sitemap-{as_of}.xml"
    path = dated if dated.exists() else raw_dir / "catalog" / "sitemap.xml"
    return len(_SITEMAP_LOC.findall(path.read_text("utf-8"))) if path.exists() else None


def slim_header(tipo: str, key: str, header: dict) -> dict:
    """The catalog record: just what identifies a diploma."""
    detail = header.get("ConsolidadaConteudoDetalhe") or {}
    frag, legis = detail.get("DiplomaFrag") or {}, detail.get("DiplomaLegis") or {}
    return {
        "tipo": tipo,
        "key": key,
        "designacao": (frag.get("Designacao") or "").strip(),
        "titulo": (frag.get("ConteudoTitle") or "").strip(),
        "eli": frag.get("ELI", ""),
        "tipo_diploma": (detail.get("TipoDiploma") or {}).get("Tipo", ""),
        "acronimo": (detail.get("TipoDiploma") or {}).get("Acronimo", ""),
        "numero": (legis.get("Numero") or "").strip(),
        "data_publicacao": (legis.get("DataPublicacao") or "")[:10],
        "emissor": (legis.get("Emissor") or "").strip(),
        "sumario": (legis.get("Sumario") or "").strip(),
        "vigencia": (legis.get("Vigencia") or "").strip(),
        "link_sitemap": legis.get("LinkSitemap", ""),
        "diploma_legis_id": frag.get("DiplomaLegisId", ""),
        "estado_id": frag.get("DiplomaConsolidacaoEstadoId", ""),
        "data_alteracao": legis.get("DataAlteracao", ""),
    }


def fetch_catalog(client: DreClient, raw_dir: Path, *, limit: int | None = None, log: Log = print) -> dict:
    """Fetch the header of every consolidated diploma. Append-only, so resumable."""
    refs = consolidated_sitemap(client, raw_dir)
    path = raw_dir / "catalog" / "headers.jsonl"
    done: set[tuple[str, str]] = set()
    if path.exists():
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                record = json.loads(line)
                done.add((record["tipo"], record["key"]))
    todo = [ref for ref in refs if ref not in done]
    if limit is not None:
        todo = todo[:limit]
    log(f"catalog: {len(refs)} in sitemap, {len(done)} cached, fetching {len(todo)}")
    fetched = missing = 0
    with open(path, "a", encoding="utf-8") as handle:
        for index, (tipo, key) in enumerate(todo, 1):
            try:
                record = slim_header(tipo, key, client.consolidated_header(tipo, key))
            except DreError as exc:
                # Listed in the sitemap but not resolvable: keep the fact, not a guess.
                record = {"tipo": tipo, "key": key, "error": str(exc)}
                missing += 1
            record["retrieved_at"] = _now()
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            fetched += 1
            if index % 200 == 0:
                log(f"  catalog: {index}/{len(todo)}")
    return {"sitemap": len(refs), "already_cached": len(done), "fetched": fetched, "unresolved": missing}


def cached_entries(raw_dir: Path, as_of: str) -> list[CorpusEntry]:
    """Every diploma with a snapshot for ``as_of`` in the raw cache: the corpus entries
    first, then the others in the order of their DRE keys."""
    known = {(entry.tipo, entry.key): entry for entry in CORPUS}
    entries = []
    for meta_path in sorted((raw_dir / "cons").glob(f"*/{as_of}.meta.json")):
        tipo, key = meta_path.parent.name.split("__")
        entries.append(known.get((tipo, key)) or CorpusEntry(f"{tipo}/{key}", tipo, key, "", ()))
    return sorted(entries, key=lambda entry: (entry not in CORPUS, entry.tipo, entry.key))


def _permanent(message: str) -> bool:
    """DRE's deterministic answers: asking again returns the same thing."""
    return message.startswith("No consolidated diploma") or "has no fragments" in message


def fetch_all(
    client: DreClient, raw_dir: Path, as_of: str, *, limit: int | None = None, max_streak: int = 5, log: Log = print
) -> dict:
    """Cache the snapshot of every consolidated diploma in DRE's sitemap, one after the other.

    Resumable: a diploma with a snapshot, or with a deterministic error on record, is
    skipped. A diploma that fails is recorded and the run goes on; ``max_streak``
    failures in a row that are not deterministic stop it, because that is what a
    block or a changed contract looks like, and repeating the requests would not help.
    """
    refs = consolidated_sitemap(client, raw_dir, as_of=as_of)
    known = {(entry.tipo, entry.key): entry for entry in CORPUS}
    headers_path = raw_dir / "catalog" / "headers.jsonl"
    errors_path = raw_dir / "catalog" / f"fetch-errors-{as_of}.jsonl"

    def recorded(path: Path) -> dict[tuple[str, str], dict]:
        if not path.exists():
            return {}
        with open(path, encoding="utf-8") as handle:
            return {(r["tipo"], r["key"]): r for r in map(json.loads, handle)}

    in_catalog = {ref for ref, record in recorded(headers_path).items() if "error" not in record}
    gave_up = {ref for ref, record in recorded(errors_path).items() if _permanent(record["error"])}
    todo = [ref for ref in refs if ref not in gave_up and not (entry_dir(raw_dir, *ref) / f"{as_of}.meta.json").exists()]
    done = len(refs) - len(todo)
    if limit is not None:
        todo = todo[:limit]
    log(f"fetch --all: {len(refs)} in sitemap, {done} done, fetching {len(todo)} as in force on {as_of}")

    downloaded = failed = streak = 0
    with open(headers_path, "a", encoding="utf-8") as headers, open(errors_path, "a", encoding="utf-8") as errors:
        for index, (tipo, key) in enumerate(todo, 1):
            entry = known.get((tipo, key)) or CorpusEntry(f"{tipo}/{key}", tipo, key, "", ())
            try:
                fetch_snapshot(client, raw_dir, entry, as_of, log=lambda _line: None)
            except DreError as exc:
                errors.write(json.dumps({"tipo": tipo, "key": key, "error": str(exc), "retrieved_at": _now()}, ensure_ascii=False, sort_keys=True) + "\n")
                errors.flush()
                failed += 1
                streak = 0 if _permanent(str(exc)) else streak + 1
                if streak >= max_streak:
                    raise DreError(f"fetch --all stopped after {streak} failures in a row; the last one: {exc}") from exc
            else:
                downloaded += 1
                streak = 0
                if (tipo, key) not in in_catalog:
                    # The header was fetched for the snapshot anyway: the catalog costs no request.
                    header = json.loads((entry_dir(raw_dir, tipo, key) / f"{as_of}.header.json").read_text("utf-8"))
                    headers.write(json.dumps({**slim_header(tipo, key, header), "retrieved_at": _now()}, ensure_ascii=False, sort_keys=True) + "\n")
                    headers.flush()
            if index % 100 == 0:
                log(f"  fetch --all: {index}/{len(todo)}, {failed} failed, {client.requests_made} requests")
    gave_up = {ref for ref, record in recorded(errors_path).items() if _permanent(record["error"])}
    left = sum(ref not in gave_up and not (entry_dir(raw_dir, *ref) / f"{as_of}.meta.json").exists() for ref in refs)
    return {"sitemap": len(refs), "downloaded": downloaded, "failed": failed, "no_text_at_dre": len(gave_up), "left": left}


def fetch_act(client: DreClient, raw_dir: Path, tipo: str, key: str, *, log: Log = print) -> dict:
    """An act as published, cached for good (published acts do not change).

    Used to cross-check findings: the consolidated text is editorial work, the act
    as published is the text with legal value.
    """
    path = raw_dir / "acts" / f"{tipo}__{key}.json.gz"
    if path.exists():
        return json.loads(gzip.decompress(path.read_bytes()))
    detail = client.act_detail(tipo, key)
    record = {key_: value for key_, value in detail.items() if isinstance(value, (str, int, float, bool)) and key_ != "ELIMetadataHTML"}
    record.update(tipo=tipo, key=key, url=f"https://diariodarepublica.pt/dr/detalhe/{tipo}/{key}", retrieved_at=_now())
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_gz(path, canonical_json(record))
    log(f"act: {tipo}/{key} downloaded ({len(record.get('Texto') or record.get('TextoFormatado') or '')} chars)")
    return record
