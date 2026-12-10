"""Download consolidated diplomas from DRE into a local, content-addressed raw cache.

Layout (under ``data/raw/dre``, never committed):

    cons/<tipo>__<key>/<as-of>.header.json      the header action's answer
    cons/<tipo>__<key>/<as-of>.snapshot.json.gz every fragment in force on <as-of>
    cons/<tipo>__<key>/<as-of>.meta.json        provenance: URL, time, hashes
    catalog/headers.jsonl                       one header per consolidated diploma
    catalog/sitemap.xml                         DRE's list of consolidated diplomas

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

from ptlaw.corpus import CorpusEntry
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


def consolidated_sitemap(client: DreClient, raw_dir: Path, *, refresh: bool = False) -> list[tuple[str, str]]:
    """(tipo, key) of every diploma DRE lists as consolidated."""
    path = raw_dir / "catalog" / "sitemap.xml"
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(client.get_text(CONSOLIDATED_SITEMAP), "utf-8")
    return _SITEMAP_LOC.findall(path.read_text("utf-8"))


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
