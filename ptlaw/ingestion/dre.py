"""Client for the Diário da República Eletrónico (diariodarepublica.pt).

DRE publishes no documented API. The site is an OutSystems single-page app whose
JavaScript posts to internal ``/dr/screenservices/...`` endpoints; this client posts
to the same endpoints. The contract (handshake, payload shape) was first written
down by the MIT-licensed legalize-pipeline project
(https://github.com/legalize-dev/legalize-pipeline, ``fetcher/pt/dre_api.py``) and
re-tested here on 2026-12-10; see docs/research.md.

Three things are required before an endpoint answers with JSON:

* ``X-CSRFToken``            from ``/dr/scripts/OutSystems.js``
* ``versionInfo.moduleVersion`` from ``/dr/moduleservices/moduleversioninfo``
* ``versionInfo.apiVersion``  a per-action hash declared in the screen's JS

All three rotate when DRE redeploys, so they are discovered at session start and
never hardcoded. Any deviation from the expected contract raises ``DreError``
instead of returning an empty result: DRE answers unknown inputs with a fully
populated *default* record, which would otherwise be ingested as an empty law.

Standard library only.
"""

from __future__ import annotations

import http.cookiejar
import json
import random
import re
import time
import urllib.error
import urllib.request
from typing import Any

BASE = "https://diariodarepublica.pt/dr"
SITEMAP_INDEX = "https://files.diariodarepublica.pt/sitemap/sitemap.xml"
CONSOLIDATED_SITEMAP = "https://files.diariodarepublica.pt/sitemap/legislacao-consolidada-sitemap-1.xml"

USER_AGENT = "lean-portuguese-law/0.1 (open-source research; static analysis of legislation)"

_VIEW_CONSOLIDATED = "LegislacaoConsolidada.LegCons_Detalhe"
_JS_CONSOLIDATED = "dr.LegislacaoConsolidada.LegCons_Detalhe.mvc.js"
_ACTION_HEADER = "DataActionGetDiplomaFragByIdAndApplicationSetting"
_ACTION_SNAPSHOT = "DataActionGetData"
# The page of one act as published in the Diário da República.
_VIEW_ACT = "Legislacao_Conteudos.Conteudo_Detalhe"
_JS_ACT = "dr.Legislacao_Conteudos.Conteudo_Detalhe.mvc.js"
_ACTION_ACT = "DataActionGetAllConteudoDetalheData"
_SCREENS = {_VIEW_CONSOLIDATED: _JS_CONSOLIDATED, _VIEW_ACT: _JS_ACT}

# callDataAction("Name", ["endpoint-uuid",] "screenservices/...", "apiVersionHash", ...)
_CALL_DATA_ACTION = re.compile(
    r'callDataAction\s*\(\s*"([^"]+)"\s*,\s*(?:"[0-9a-f-]{36}"\s*,\s*)?"([^"]+)"\s*,\s*"([^"]+)"'
)
_CSRF_PATTERNS = (
    r'AnonymousCSRFToken\s*=\s*"([^"]+)"',
    r'"X-CSRFToken","([^"]+)"',
    r'csrfTokenValue\s*=\s*"([^"]+)"',
)

_RETRYABLE_HTTP = {408, 425, 429, 500, 502, 503, 504}


class DreError(RuntimeError):
    """DRE did not honour the contract this client relies on."""


class DreClient:
    """Rate-limited, retrying session against the DRE screenservices endpoints."""

    def __init__(
        self,
        *,
        min_interval: float = 1.0,
        max_retries: int = 5,
        timeout: float = 120.0,
        user_agent: str = USER_AGENT,
    ) -> None:
        self.min_interval = min_interval
        self.max_retries = max_retries
        self.timeout = timeout
        self.user_agent = user_agent
        self.requests_made = 0
        self._last_request = 0.0
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self._csrf = ""
        self.module_version = ""
        self._actions: dict[str, dict[str, tuple[str, str]]] = {}  # view -> action -> (path, apiVersion)

    # ------------------------------------------------------------- transport

    def _throttle(self) -> None:
        wait = self._last_request + self.min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _request(self, url: str, body: bytes | None = None, headers: dict | None = None) -> bytes:
        """GET or POST with rate limiting and exponential backoff on transient errors."""
        hdrs = {"User-Agent": self.user_agent, **(headers or {})}
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle()
            self.requests_made += 1
            try:
                req = urllib.request.Request(url, data=body, headers=hdrs)
                with self._opener.open(req, timeout=self.timeout) as resp:
                    return resp.read()
            except urllib.error.HTTPError as exc:
                if exc.code not in _RETRYABLE_HTTP:
                    raise DreError(f"HTTP {exc.code} for {url}") from exc
                last_error = exc
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                last_error = exc
            if attempt < self.max_retries:
                # 2, 4, 8, ... seconds, capped, with jitter so parallel runs do not align.
                time.sleep(min(60.0, 2.0 ** (attempt + 1)) * (0.5 + random.random() / 2))
        raise DreError(f"Giving up on {url} after {self.max_retries + 1} attempts: {last_error}")

    def get_text(self, url: str) -> str:
        return self._request(url).decode("utf-8", "replace")

    # ------------------------------------------------------------- handshake

    def handshake(self) -> None:
        js = self.get_text(f"{BASE}/scripts/OutSystems.js")
        for pattern in _CSRF_PATTERNS:
            found = re.search(pattern, js)
            if found:
                self._csrf = found.group(1)
                break
        else:
            raise DreError("No CSRF token in OutSystems.js: DRE changed the token format")

        version = json.loads(self.get_text(f"{BASE}/moduleservices/moduleversioninfo"))
        self.module_version = (version or {}).get("versionToken", "")
        if not self.module_version:
            raise DreError(f"No versionToken in moduleversioninfo: {version!r:.200}")

        # The session cookies (osVisit, osVisitor) are set by any page load.
        self.get_text(f"{BASE}/home")

        self._actions = {}

    def _screen(self, view: str) -> dict[str, tuple[str, str]]:
        """The data actions a screen declares, read from its JavaScript once per session."""
        if not self._csrf:
            self.handshake()
        if view not in self._actions:
            script = _SCREENS[view]
            screen_js = self.get_text(f"{BASE}/scripts/{script}")
            self._actions[view] = {m.group(1): (m.group(2), m.group(3)) for m in _CALL_DATA_ACTION.finditer(screen_js)}
        return self._actions[view]

    def _call(self, action: str, variables: dict[str, Any], *, view: str = _VIEW_CONSOLIDATED, _retried: bool = False) -> dict:
        actions = self._screen(view)
        if action not in actions:
            raise DreError(f"{action} is not declared in {_SCREENS[view]}; declared actions: {sorted(actions)}. DRE renamed the action.")
        path, api_version = actions[action]
        payload = {
            "versionInfo": {"moduleVersion": self.module_version, "apiVersion": api_version},
            "viewName": view,
            "screenData": {"variables": variables},
            "clientVariables": {},
        }
        raw = self._request(
            f"{BASE}/{path.lstrip('/')}",
            json.dumps(payload).encode("utf-8"),
            {
                "Content-Type": "application/json; charset=UTF-8",
                "Accept": "application/json",
                "X-CSRFToken": self._csrf,
            },
        )
        try:
            answer = json.loads(raw)
        except ValueError as exc:
            # A stale token or apiVersion is answered with an HTML error page.
            if not _retried:
                self.handshake()
                return self._call(action, variables, view=view, _retried=True)
            raise DreError(f"{action} answered non-JSON ({raw[:120]!r})") from exc
        info = answer.get("versionInfo") or {}
        if (info.get("hasModuleVersionChanged") or info.get("hasApiVersionChanged")) and not _retried:
            self.handshake()
            return self._call(action, variables, view=view, _retried=True)
        if answer.get("exception"):
            exc_info = answer["exception"]
            raise DreError(f"{action} raised {exc_info.get('name')}: {exc_info.get('message')}")
        data = answer.get("data")
        if not isinstance(data, dict):
            raise DreError(f"{action} returned no data object")
        return data

    # ---------------------------------------------------- consolidated texts

    def consolidated_header(self, tipo: str, key: str) -> dict:
        """Header of a consolidated diploma: title, ELI, DiplomaLegisId, publication.

        ``tipo``/``key`` are the two path segments of
        ``/dr/legislacao-consolidada/<tipo>/<key>``, e.g. ``decreto-lei``,
        ``1966-34509075`` for the Código Civil.
        """
        ano, frag_id = _split_key(key)
        data = self._call(_ACTION_HEADER, _cons_vars(tipo, key, ano, "0", frag_id, "2100-01-01"))
        detail = data.get("ConsolidadaConteudoDetalhe") or {}
        legis_id = (detail.get("DiplomaFrag") or {}).get("DiplomaLegisId", "0")
        if not data.get("IsPublished") or legis_id in ("", "0"):
            # DRE answers an unknown key with a default record, not an error.
            raise DreError(f"No consolidated diploma at {tipo}/{key} (empty default record)")
        return data

    def consolidated_snapshot(self, tipo: str, key: str, as_of: str, header: dict) -> dict:
        """Every fragment of a consolidated diploma as in force on ``as_of`` (ISO date)."""
        ano, frag_id = _split_key(key)
        legis_id = header["ConsolidadaConteudoDetalhe"]["DiplomaFrag"]["DiplomaLegisId"]
        data = self._call(
            _ACTION_SNAPSHOT, _cons_vars(tipo, key, ano, legis_id, frag_id, as_of, header)
        )
        fragments = (data.get("LegConsBase") or {}).get("List")
        if not fragments:
            raise DreError(f"Snapshot of {tipo}/{key} at {as_of} has no fragments")
        return data


    # ------------------------------------------------------ acts as published

    def act_detail(self, tipo: str, key: str) -> dict:
        """One act as published in the Diário da República: text, ELI, summary.

        ``tipo``/``key`` are the path segments of ``/dr/detalhe/<tipo>/<key>``, e.g.
        ``lei``, ``13-2023-211340863``. This is the text with legal value's online
        rendering; the consolidated text is INCM's editorial work on top of it.
        """
        data = self._call(_ACTION_ACT, _act_vars(tipo, key), view=_VIEW_ACT)
        detail = data.get("DetalheConteudo") or {}
        if not (detail.get("Texto") or detail.get("TextoFormatado")):
            raise DreError(f"No act at detalhe/{tipo}/{key} (empty default record)")
        return detail


def _act_vars(tipo: str, key: str) -> dict:
    return {
        "ParteIdAux": "0", "Pesquisa": "", "Comes": "", "ShowResumoPT": False, "ShowResumoEN": False,
        "HasJurisprudenciaAssociadaVar": False, "IsPageTracked": False, "ShowDiplomaFragmentacaoIndice": False,
        "ShowDiplomaFragmentacaoTextoCompleto": False, "ShowDiplomaFragmentacaoMenuCabecalho": False,
        "ShowDiplomaAtoOriginalTexto": True, "ELI_HTML": "", "IsShowConteudoRelacionado": True,
        "IsRefinarPesquisa": True, "TextoFormatadoAux": "", "FragmentoVersaoIdAux": "0", "IsPrint": False,
        "IsLoadingPDFAtoOriginal": False, "IsCopyTextLoading": False, "ShowScrollButtons": True, "KeyAux": "",
        "EmissorDesignacao": "", "CanShowAllData": False, "IndexPT": 0, "Tipo": tipo, "_tipoInDataFetchStatus": 1,
        "Key": key, "_keyInDataFetchStatus": 1, "ParteId": "", "_parteIdInDataFetchStatus": 1,
    }  # fmt: skip


def _split_key(key: str) -> tuple[int, str]:
    ano, _, frag_id = key.partition("-")
    if not (ano.isdigit() and frag_id.isdigit()):
        raise DreError(f"Bad consolidated key {key!r}; expected '<year>-<fragment id>'")
    return int(ano), frag_id


_EMPTY_LIST = {"List": [], "EmptyListItem": ""}
_EMPTY_SEARCH: dict[str, Any] = {
    "tipoConteudo": _EMPTY_LIST, "serie": _EMPTY_LIST, "numero": "", "ano": "0", "suplemento": "0",
    "dataPublicacao": "", "dataPublicacaoDe": "1900-01-01", "dataPublicacaoAte": "1900-01-01",
    "parte": "", "apendice": "", "fasciculo": "", "tipo": _EMPTY_LIST, "emissor": _EMPTY_LIST,
    "texto": "", "sumario": "", "entidadeProponente": _EMPTY_LIST, "numeroDR": "",
    "paginaInicial": "0", "paginaFinal": "0", "dataAssinatura": "", "dataDistribuicao": "",
    "entidadePrincipal": _EMPTY_LIST, "entidadeEmitente": _EMPTY_LIST, "docType": "",
    "proferido": "", "processo": "", "assunto": "", "recorrente": "", "recorrido": "", "relator": "",
    "empresa": "", "concelho": "", "nif": "", "anuncio": "", "numeroDoc": "",
    "DataAssinaturaDe": "1900-01-01", "DataAssinaturaAte": "1900-01-01",
    "DataDistribuicaoDe": "1900-01-01", "DataDistribuicaoAte": "1900-01-01", "semestre": "",
    "IsLegConsolidadaSelected": False, "IsFromData": False, "DescritorList": _EMPTY_LIST,
}  # fmt: skip

_CONTENT_FLAGS = (
    "AcordaosSTA", "Atos1", "Atos2", "AtosSocietarios", "DGAP", "DGODOUT",
    "DiarioRepublica", "Jurisprudencia", "Legacor", "REGTRAB",
)  # fmt: skip


def _cons_vars(
    tipo: str, key: str, ano: int, legis_id: str, frag_id: str, when: str, header: dict | None = None
) -> dict:
    """The LegCons_Detalhe screen state, trimmed to what the server reads.

    The site's own request echoes the whole index back (megabytes); an empty
    ``IndiceList`` is accepted. ``ShowRevogados``/``WithConteudoRevogado`` keep
    repealed fragments in the answer, which the temporal analysis depends on.
    """
    return {
        "HasJurisprudenciaAssociadaVar": True, "DiplomaLegisId": legis_id, "IsRended": True,
        "ShowFragAlteracoes": False, "ShowFragDiferencas": False, "DiplomaFragId": frag_id,
        "DataSelecionada": when, "FragmentoVersaoId": "0", "ELI_HTML": "", "hasFragIdLink": False,
        "Ano": ano, "DataAux": when, "Mensagem": {"Texto": "", "IsActive": False, "AlertId": ""},
        "TituloComFragmento": "", "Description": "", "ShowRevogados": True, "LoadFiltro": False,
        "FragVersaoIndice": "0", "ShowZoom": False, "CurrentZoom": "1", "IsPageTracked": True,
        "FragmentoVersaoIdAux": "0", "IndexLinhaToScrollId": "", "IsShowConteudoRelacionado": True,
        "ShowZoomButtons": True, "TituloAux": "",
        "TipoConteudosBools": {flag: False for flag in _CONTENT_FLAGS},
        "EmissorVar": "", "PesquisaAvancada_Struct": _EMPTY_SEARCH, "IsPrint": False,
        "IsLoadingPDFConsolidacao": False, "Comes": "", "WithConteudoRevogado": True,
        "ModificanteFragId": "0", "IndiceList": {"List": [], "EmptyListItem": {}},
        "IsFiltrar": False, "WithAlteracoes": True, "SumarioAux": "",
        "Tipo": tipo, "_tipoInDataFetchStatus": 1, "Key": key, "_keyInDataFetchStatus": 1,
        # DataActionGetData reads the header action's own output back off the screen state.
        "GetDiplomaFragByIdAndApplicationSetting": header or {},
    }  # fmt: skip
