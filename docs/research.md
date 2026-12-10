# Research: machine-readable Portuguese legislation

What exists, what was tested, and what this project uses. English throughout; quotations
from sources are in the original Portuguese.

- **Date tested:** 2026-12-10, unless a line says otherwise.
- **Clients:** `curl` and Python `urllib`, about one request per second per host, with a
  generic User-Agent and no personal details. GitHub through the `gh` CLI. A few pages
  through the Internet Archive, marked where used.
- **Rule:** every statement comes from a response fetched on the date above. Numbers taken
  from a project's own README are marked "README claim" and were not checked. What could
  not be fetched is listed at the end, under "Unverified".
- **Evidence:** the raw responses were kept outside the repository during the survey and
  are not part of it. The endpoints in Part 2 are exercised every time the pipeline runs.
- Excerpts are verbatim, cut to 300 characters or fewer.
- Part 3 is the survey as it was written on the test date by an AI research agent; "I" in it is that agent.

## Part 1. The projects named in the brief

| Project | Licence | What it is | What this project takes from it |
|---|---|---|---|
| [degrootruben/lean-dutch-law](https://github.com/degrootruben/lean-dutch-law) (commit `dd81558`, 2026-12-10) | MIT | Every Dutch national regeling in force, as Lean 4 data (structure and tagged cross-references). Lean proves, per regeling, the exact list of references that point at nothing. Toolchain `leanprover/lean4:v4.36.0`. README claims: 22,377 regelingen, 662,794 tagged cross-references, 1,079 dangling references | The idea of stating "these are exactly the exceptions" and having the kernel recompute the list. The same toolchain version. Not its code |
| [luistodobom/pt_lean](https://github.com/luistodobom/pt_lean) (commit `dfb2279`, 2026-12-10) | none stated | Every consolidated diploma at DRE with article structure, as Lean 4 data at article level, and one kernel-checked theorem per finding. `results/REPORT.md` claims: 4,904 diplomas, 185,174 articles, 135,342 resolved cross-references, 5,241 findings (citations of repealed or missing articles, obsolete terms, spent provisions, repeated words) | Three ideas, after comparing its findings with ours on the nine codes: DRE's amendment notes as a second sign of repeal, repeals published for a later date, and act names learned from the approving sentence. Not its code: it has no licence |
| [legalize-dev/legalize-pipeline](https://github.com/legalize-dev/legalize-pipeline) (commit `3a617dc`, 2026-12-10) | MIT | Pipeline that turns official legislation of several countries into Markdown in Git. Its `fetcher/pt/dre_api.py` documents the handshake with DRE's internal endpoints | The description of the handshake (CSRF token, module version, per-action `apiVersion`), re-tested and reimplemented in `ptlaw/ingestion/dre.py` |
| [legalize-dev/legalize-pt](https://github.com/legalize-dev/legalize-pt) | none declared (GitHub: `NOASSERTION`) | The pipeline's output for Portugal: one Markdown file per diploma, one commit per reform. README claim: Diário da República 1.ª série since 1960, following the consolidated version article by article where DRE consolidates. About 1.8 GB | Nothing. It stores text, not structure below the article, and declares no licence for it |
| [Ansvar-Systems/portuguese-law-mcp](https://github.com/Ansvar-Systems/portuguese-law-mcp) (commit `1a351a2`, 2026-07-22) | Apache-2.0 | MCP server over a Portuguese law corpus. Its `COVERAGE.md` (generated 2026-02-27) claims 1,130 laws and 81,012 provisions and links each law to pgdlisboa.pt, a site that reset every automated connection on the test date (section 4 below) | Nothing. It is a retrieval service; it does not check references |

None of the four analyses references in Portuguese legislation. The Dutch project can rely on
links that the official dataset already tags; DRE's consolidated text has no such tags inside
the article text, which is why this project needs a reference parser (docs/methodology.md).

## Part 2. What the pipeline uses

DRE (diariodarepublica.pt) has no documented API. The site is an OutSystems single-page
application whose JavaScript posts JSON to internal `/dr/screenservices/...` endpoints, and
the pipeline posts to the same ones. Everything in this table is called by
`ptlaw/ingestion/dre.py` and worked on 2026-12-10.

| Step | Request | What comes back |
|---|---|---|
| CSRF token | `GET https://diariodarepublica.pt/dr/scripts/OutSystems.js` | JavaScript containing the anonymous CSRF token, sent back as the `X-CSRFToken` header |
| Module version | `GET https://diariodarepublica.pt/dr/moduleservices/moduleversioninfo` | JSON with `versionToken` |
| Action table | `GET https://diariodarepublica.pt/dr/scripts/dr.LegislacaoConsolidada.LegCons_Detalhe.mvc.js` and `.../dr.Legislacao_Conteudos.Conteudo_Detalhe.mvc.js` | JavaScript whose `callDataAction("<name>", "screenservices/...", "<apiVersion hash>", ...)` calls give each action's path and version hash |
| Header of a consolidated diploma | `POST .../screenservices/dr/LegislacaoConsolidada/LegCons_Detalhe/DataActionGetDiplomaFragByIdAndApplicationSetting` | `ConsolidadaConteudoDetalhe` with `DiplomaFrag` (designation, ELI, consolidation id) and `DiplomaLegis` |
| Consolidated text on a date | `POST .../screenservices/dr/LegislacaoConsolidada/LegCons_Detalhe/DataActionGetData` | Every fragment (container or article) with its text, version id, state, dates and amendment notes, as in force on the date asked for |
| An act as published | `POST .../screenservices/dr/Legislacao_Conteudos/Conteudo_Detalhe/DataActionGetAllConteudoDetalheData` | `DetalheConteudo` with `Texto`, `TextoFormatado`, `Titulo`, `DataPublicacao`, `ELI`, `URL_PDF`, `ELIMetadataHTML` |
| List of consolidated diplomas | `GET https://files.diariodarepublica.pt/sitemap/legislacao-consolidada-sitemap-1.xml` | 6,120 `<loc>` entries of the form `/dr/legislacao-consolidada/<tipo>/<key>` |

Every POST carries `{"versionInfo": {"moduleVersion", "apiVersion"}, "viewName", "screenData": {"variables": {...}}}`.
The token and both versions change when DRE redeploys, so the client reads them at the start of
each session and again when an answer says they changed.

Things found by running it, which the code guards against:

- **An unknown key is answered with a fully populated default record**, not an error. A client
  that does not check for it ingests an empty law. The client raises instead.
- **A stale token or version hash is answered with an HTML page** and HTTP 200.
- **The consolidated text is article-granular.** Números and alíneas are not separate records;
  the article's text is one string. They are cut out by `ptlaw/parsers/structure.py`.
- **The text "as in force on D" includes wordings already published but not yet in force on D.**
  Nine articles of the Código de Processo Civil in the 2026-12-10 snapshot enter into force on
  2027-06-10.
- **State and text can disagree.** 31 articles are marked in force (`VersaoEstadoId` 6) while
  their whole text is "(Revogado.)".
- **The consolidated ELI of the Constitution is malformed** (`https://data.dre.pt/eli`, nothing
  after it).
- **References are plain words.** There are no links to target provisions inside article text
  (occasional `<a>` elements point at EU acts or whole diplomas).
- **Access terms.** DRE's legal notice has no licence and no rule on automated access (section 1
  below). The pipeline keeps to one request per second, caches everything it fetches, and never
  fetches the same snapshot twice.

Coverage of the first run: 9 instruments (the corpus in `ptlaw/corpus.py`) out of the 6,120
listed; headers fetched for 2,260 of the 6,120 before the catalog crawl was stopped to keep the
load on DRE low during the cross-check (`python -m ptlaw catalog` resumes it).

## Part 3. Landscape survey

### Headline findings

1. **DRE serves an official act-level relation graph as ELI RDFa**, but only inside its internal JSON (field `ELIMetadataHTML`), not in the HTML served at an ELI URL. For Lei n.º 35/2014 it holds 47 `eli:cites`, 663 `eli:cited_by`, 20 `eli:consolidated_by` and 1 `eli:amended_by` triples. Consolidated versions add `eli:consolidates` and `eli:changed_by` (the amending acts) (section 2.4).
2. **There is no open licence on DRE content.** The law says access is universal and free "em formatos eletrónicos de acesso aberto", and since 2023 it also lets INCM "celebrar acordos, com ou sem contrapartidas financeiras, para acesso automatizado" (section 1.2). The licence URI inside the ELI metadata is a dead link (section 2.5).
3. **Consolidated texts have no legal value**, stated in the decree-law, in DRE's legal notice and in the consolidation notice (section 1.3).
4. **ELI only covers 1.ª série acts from 2 January 1991.** ELI URLs for older originals (Código Civil 1966, Código Penal 1982) land on `/dr/error`. Consolidated ELIs work for them, but the date in the URL is dropped by the redirect (section 2.2).
5. **`curl -sIL` on any ELI URL fails**: the resolver answers HEAD with a redirect to `/dr/error` and then `405 Allow: GET`. GET works. A failed GET lookup is a soft error: HTTP 200 at `/dr/error`, so clients must check the final URL (section 2.1).
6. **PGDL is unreachable today** for automated clients (connection reset on every PHP page, from two networks). Archived copies from September 2026 confirm what it holds (section 4).
7. **dados.gov.pt has nothing useful** for legislation text (section 3).
8. **CELLAR works well and links to DRE**: 9,148 Portuguese national implementing measures, 555 of them with a `cdm:eli` pointing at `data.dre.pt` (section 5.2). The EUR-Lex website itself blocks plain `curl` with a WAF challenge.
9. **Several large open corpora appeared in October 2026** (lexifina/portugal-law, joaobarrosodev/leis-portugal, LawAgents/pt, LawCodex/pt). One claims 1.42 million extracted relations (section 7).
10. **No academic paper on reference extraction for Portuguese legislation was found**, and no evidence of Akoma Ntoso adoption by INCM or Parliament (section 8).

---

## 1. DRE terms of use, licensing, reuse conditions

### 1.1 How the legal-notice text was fetched

`https://diariodarepublica.pt/dr/geral/avisos-legais` is an SPA route (listed in `https://files.diariodarepublica.pt/sitemap/geral-sitemap-1.xml`, HTTP 200, `text/xml`, 144 URLs). The page body comes from one screen aggregate:

| Item | Value |
|---|---|
| URL | `POST https://diariodarepublica.pt/dr/screenservices/dr/PaginasEstaticas/VisualizarPaginaEstatica/ScreenDataSetGetPaginasEstaticasByListaPaginaId` |
| Body | `screenData.variables.FriendlyName = "avisos-legais"`, `apiVersion = "u5xu2a3q9oxMkHXk_ElMbg"`, `inputParameters = {StartIndex:0, MaxRecords:5}` |
| Status / type | 200, `application/json; charset=utf-8`, 9,025 bytes |
| Excerpt | `{"versionInfo":{"hasModuleVersionChanged":false,"hasApiVersionChanged":false},"data":{"List":{"List":[{"MenuEN":"","MenuFR":"","IsNewsletter":false,"ConteudoPaginasEstaticas":{"Id":"0","Conteudo":"<p><span style=\"font-size:16px\">O servi&ccedil;o p&uacute;blico de acesso universal e gratuito do&nbs` |

`FriendlyName` is the path after `/dr/geral/`. The same call works for `legislacao-consolidada/acerca-consolidacao-legislativa`, `ligacoes-interesse/identificador-europeu-legislacao-eli`, `notificacoes/rss`, `ajuda/versao-consolidada`, `ajuda/lia`, `ajuda/eli`. Script: `lp/bin/dre_static.py`.

### 1.2 What the legal notice and the governing law say

**DRE "Avisos legais"** (source: `https://diariodarepublica.pt/dr/geral/avisos-legais`, fetched as above). Verbatim passages:

> O serviço público de acesso universal e gratuito do Diário da República é regulado pelo Decreto-Lei n.º 83/2016, de 16 de dezembro, e pelo Despacho Normativo n.º 16/2022, de 30 de dezembro, que estabelecem que este serviço é assegurado pela Imprensa Nacional-Casa da Moeda, S. A. (INCM) [...]

> A edição eletrónica do Diário da República faz fé plena e a publicação destes atos vale para todos os efeitos legais, nos termos do n.º 5 do artigo 1.º da Lei n.º 74/98, de 11 de novembro.

> O acesso universal e gratuito compreende a possibilidade de impressão, arquivo, pesquisa e livre acesso ao conteúdo dos atos publicados nas 1.ª e 2.ª séries do Diário da República.

> A informação apresentada visa o cumprimento da missão de serviço público inerente à publicação do Diário da República e não constitui um parecer profissional ou jurídico.

> Quaisquer tentativas de alteração de informação, de carregamento de informação ou qualquer outra ação que possa causar dano e pôr em risco a integridade do sistema são estritamente proibidas e punidas de acordo com a legislação em vigor.

> A INCM não se responsabiliza por quaisquer prejuízos ou danos patrimoniais ou não patrimoniais que resultem do correto ou incorreto acesso ao sítio.

The notice contains **no licence, no copyright statement, no reuse clause and no rule on automated access or rate limits**. The only prohibition is on acts that may damage the system.

**Decreto-Lei n.º 83/2016, consolidated text** (source: `https://diariodarepublica.pt/dr/legislacao-consolidada/decreto-lei/2016-122826417`, reached from `https://data.dre.pt/eli/dec-lei/83/2016/p/cons/20261210/pt/html`; fetched via `POST .../screenservices/dr/LegislacaoConsolidada/LegCons_Detalhe/DataActionGetData`, 200, `application/json; charset=utf-8`, 39,170 bytes; `DataUltimaConsolidada = 2023-02-08`):

> Artigo 3.º (Acesso universal e gratuito)
> 1 - A edição do Diário da República é de acesso universal e gratuito.
> 2 - O acesso universal e gratuito compreende a possibilidade de impressão, arquivo, pesquisa e livre acesso ao conteúdo dos atos publicados nas 1.ª e 2.ª séries do Diário da República, em formatos eletrónicos de acesso aberto.
> 3 - O disposto nos números anteriores não prejudica a possibilidade de a INCM desenvolver plataformas eletrónicas com base nos atos publicados no Diário da República, bem como celebrar acordos, com ou sem contrapartidas financeiras, para acesso automatizado aos mesmos.

The snapshot records n.º 3 as: "Alterado pelo/a Artigo 149.º do/a Decreto-Lei n.º 10/2023 - Diário da República n.º 28/2023, Série I de 2023-02-08, em vigor a partir de 2023-02-09, produz efeitos a partir de 2023-01-01". The original 2016 text (fetched separately, 200, 48,134 bytes) has only n.º 1 and n.º 2.

**Despacho Normativo n.º 16/2022** (Regulamento de Publicação de Atos; `https://diariodarepublica.pt/dr/detalhe/despacho-normativo/16-2022-205457496`, fetched via `DataActionGetAllConteudoDetalheData`, 200, 61,153 bytes). A text search of its 22,883 characters found no occurrence of "reutiliza", "dados abertos", "direitos de autor" or "propriedade intelectual". It lists ELI among the site's contents ("h) Mecanismos de identificação de legislação de acordo com o sistema europeu de identificação de legislação («ELI - European Legislation Identifier»), quando aplicável") and says (Artigo 17.º): "Todos os atos publicados no Diário da República são assinados digitalmente pela INCM enquanto editora oficial, garantindo a autenticidade da edição eletrónica."

**Código do Direito de Autor e dos Direitos Conexos** (consolidated, `https://diariodarepublica.pt/dr/legislacao-consolidada/decreto-lei/1985-34475475`; `DataActionGetData` 200, 911,790 bytes; `DataUltimaConsolidada = 2023-06-19`):

> Artigo 3.º (Obras equiparadas a originais) 1 - São obras equiparadas a originais: [...] c) As compilações sistemáticas ou anotadas de textos de convenções, de leis, de regulamentos e de relatórios ou de decisões administrativas, judiciais ou de quaisquer órgãos ou autoridades do Estado ou da Administração.

> Artigo 7.º (Exclusão de protecção) 1 - Não constituem objecto de protecção: a) As notícias do dia e os relatos de acontecimentos diversos com carácter de simples informações de qualquer modo divulgados; b) Os requerimentos, alegações, queixas e outros textos apresentados por escrito ou oralmente perante autoridades ou serviços públicos; c) Os textos propostos e os discursos proferidos perante assembleias ou outros órgãos colegiais, políticos e administrativos, de âmbito nacional, regional ou local, ou em debates públicos sobre assuntos de interesse comum; d) Os discursos políticos.

> Artigo 8.º (Compilações e anotações de textos oficiais) 1 - Os textos compilados ou anotados, a que se refere a alínea c) do n.º 1 do artigo 3.º, bem como as suas traduções oficiais, não beneficiam de protecção. 2 - Se os textos referidos no número anterior incorporarem obras protegidas, estas poderão ser introduzidas sem o consentimento do autor e sem que tal lhe confira qualquer direito no âmbito da actividade do serviço público de que se trate.

Reading note (mine, not legal advice): Artigo 8.º removes protection from the official texts themselves, while Artigo 3.º/1/c treats a "compilação sistemática ou anotada" of laws as a work. Whether INCM's consolidation and its notes count as such a compilation is not answered by anything I fetched.

### 1.3 Legal value of "Legislação Consolidada" (exact wording)

| Source | Verbatim text |
|---|---|
| DRE "Aviso legal" on consolidation, `https://diariodarepublica.pt/dr/geral/legislacao-consolidada/acerca-consolidacao-legislativa` (200, JSON, 2,752 bytes) | "A utilização desta base de dados jurídico-documental, não dispensa a consulta das versões autênticas constantes da publicação no Diário da República, não assumindo por isso qualquer valor legal." |
| Decreto-Lei n.º 83/2016, Artigo 2.º, n.º 2, alínea b) (consolidated, same source as 1.2) | "Uma ferramenta de consulta atualizada do texto consolidado, sem valor legal, da legislação relevante do ordenamento jurídico;" |
| DRE "Avisos legais" (same source as 1.2) | "A produção do texto consolidado dos atos publicados, ainda que sem valor legal, de modo a facilitar a consulta e a sistematização do ordenamento jurídico;" |
| DRE help, `https://diariodarepublica.pt/dr/geral/ajuda/versao-consolidada` (200, JSON, 18,093 bytes) | "Quem faz a consolidação? O Centro Jurídico do Diário da República." and "Que atos têm versão consolidada? Atos publicados na 1.ª série do Diário da República. A disponibilização de versões consolidadas é contínua e tem o objetivo de abranger todos os atos da 1.ª série." |

So consolidated texts are informational, and the electronic Diário da República as published "faz fé plena".

### 1.4 Other machine-readable DRE outputs found on the way

- **RSS of the daily index.** `https://files.diariodarepublica.pt/rss/serie1-html.xml`: 200, `text/xml`, 7,474 bytes, 13 items today. Excerpt: `<rss version="2.0"> <channel> <title>Diário do Dia - Série I</title> [...] <description>Diario do Dia - Série I - 2026-12-10</description> <language>pt_PT</language> <ttl>60</ttl>`. First item title: "Decreto-Lei n.º 226-A/2026 - Diário da República n.º 238/2026, Suplemento, Série I de 2026-12-10", link `https://diariodarepublica.pt/dr/detalhe/decreto-lei/226-a-2026-1203683810`. The help page `notificacoes/rss` lists feeds for Série I and for each part of Série II (`serie1.xml`, `serie2.xml`, `serie2&parte=a.xml`, ...).
- **Official inline links in act text.** `DetalheConteudo.TextoFormatado` carries `<a>` links to cited acts. Lei n.º 35/2014 has 95, in the form `/dr/detalhe/lei/7-2009-602073` with `title='Lei n.º 7/2009'`. Decreto-Lei n.º 1/2018 uses an older form: `/web/guest/pesquisa/-/search/105673279/details/normal?l=1`. Two link formats coexist.
- **LIA**, DRE's AI assistant (`ajuda/lia`, 200, 6,106 bytes): "As informações e respostas fornecidas pela LIA são baseadas apenas nos atos em vigor e que se encontram consolidados no portal do Diário da República" and "as respostas da LIA não têm valor legal". Registered users only.

---

## 2. ELI in Portugal

### 2.1 Redirect chains (two `curl -sIL` tests)

`curl -sIL -A "legal-research-probe/0.1" https://data.dre.pt/eli/lei/35/2014/06/20/p/dre/pt/html`

```
HTTP/2 301   server: CloudFront   x-cache: FunctionGeneratedResponse from cloudfront
  location: https://diariodarepublica.pt/redirect/LinkELI.aspx?search=lei/35/2014/06/20/p/dre/pt/html
HTTP/2 301   content-type: text/html; charset=utf-8
  location: https://diariodarepublica.pt/dr/error
HTTP/2 405   content-type: application/json; charset=utf-8   allow: GET   x-cache: Error from cloudfront
```

`curl -sIL ... https://data.dre.pt/eli/dec-lei/47344/1966/p/cons/20240101/pt/html` gives the same shape: 301 to `LinkELI.aspx?search=dec-lei/47344/1966/p/cons/20240101/pt/html`, 301 to `/dr/error`, then 405 `allow: GET`.

**HEAD is not supported.** With GET the same URLs resolve:

| ELI URL (GET) | Chain | Final URL |
|---|---|---|
| `https://data.dre.pt/eli/lei/35/2014/06/20/p/dre/pt/html` | 301, 301, 200 `text/html; charset=utf-8` | `https://diariodarepublica.pt/dr/detalhe/lei/35-2014-25676932` |
| `https://data.dre.pt/eli/dec-lei/47344/1966/p/cons/20240101/pt/html` | 301, 301, 200 | `https://diariodarepublica.pt/dr/legislacao-consolidada/decreto-lei/1966-34509075` |
| `https://data.dre.pt/eli/lei/35/2014/06/20/p/dre/pt/pdf` | 301, 301, 200 | `https://files.diariodarepublica.pt/1s/2014/06/11700/0322003304.pdf` |
| `https://data.dre.pt/eli/diario/1/124/2014/0/pt/html` | 301, 301, 200 | `https://diariodarepublica.pt/dr/detalhe/diario-republica/124-2014-25345105` |
| `https://data.dre.pt/eli/lei/35/2014/06/20/p/dre` (LegalResource, no language/format) | 301, 301, 200 | `https://diariodarepublica.pt/dr/detalhe/lei/35-2014-25676932` |
| `https://data.dre.pt/` | 301, 200 | `https://diariodarepublica.pt/dr/home` |

The final 200 body is the 2,346-byte OutSystems shell (excerpt: `<!DOCTYPE html> <html> <head> <meta http-equiv="X-UA-Compatible" content="IE=edge" /> [...] <script type='text/javascript'>window.OutSystemsApp = { basePath: '/dr/' };</script>`).

**Failures are soft errors.** An ELI that does not resolve also ends in HTTP 200 `text/html; charset=utf-8`, at `https://diariodarepublica.pt/dr/error` (same two redirects). A client has to compare the final URL, not the status code.

### 2.2 Coverage and behaviour found by testing

| Test | Result |
|---|---|
| `.../eli/dec-lei/47344/1966/11/25/p/dre/pt/html` (Código Civil, original) | lands on `https://diariodarepublica.pt/dr/error` |
| `.../eli/dec-lei/400/1982/09/23/p/dre/pt/html`, `.../dec-lei/262/1986/09/02/...`, `.../dec-lei/49408/1969/11/24/...`, `.../dec/10-a/1976/04/10/...` | all land on `/dr/error` |
| `.../eli/dec-lei/48/1995/03/15/p/dre/pt/html` | `https://diariodarepublica.pt/dr/detalhe/decreto-lei/48-1995-185720` |
| `.../eli/lei/74/1998/11/11/p/dre/pt/html` | `.../dr/detalhe/lei/74-1998-234316` |
| `.../eli/lei/7/2009/p/cons/20230501/pt/html` | `.../dr/legislacao-consolidada/lei/2009-34546475` |
| `.../eli/dec-lei/63/1985/p/cons/20240101/pt/html` (pre-1991 act, consolidated) | `.../dr/legislacao-consolidada/decreto-lei/1985-34475475` |
| Código Civil with three date variants: `.../eli/dec-lei/47344/1966/p/cons/20240101/pt/html`, `.../cons/19000101/pt/html`, `.../cons/pt/html` (no date) | all three end at `https://diariodarepublica.pt/dr/legislacao-consolidada/decreto-lei/1966-34509075`; **the date segment is not carried into the target URL**, so an ELI cannot select a past version through the redirect |
| `.../eli/lei/35/2014/06/20/p/dre/en/html` | `/dr/error` (Portuguese only) |
| `Accept: application/rdf+xml` or `Accept: application/ld+json` on an ELI URL | same chain, same `text/html` shell; **no content negotiation** |

The pre-1991 failures match the documentation (2.3): ELI applies from 2 January 1991.

### 2.3 Documented URI templates

**DRE's own ELI page**, `https://diariodarepublica.pt/dr/geral/ligacoes-interesse/identificador-europeu-legislacao-eli` (fetched as in 1.1; 200, JSON, 103,861 bytes; text saved as `lp/out/eli_page.txt`). Verbatim:

```
https://data.dre.pt/eli/diario/{série}/{número no ano}/{ano}/{suplemento}/{língua}/{formato do ficheiro}
https://data.dre.pt/eli/{tipo}/{número}/{ano}/{mês}/{dia}/{região}/dre/{língua}/{formato do ficheiro}
https://data.dre.pt/eli/{tipo}/{número/{ano}/{região}/cons/{data}/{língua}/{formato do ficheiro}
```

(The missing `}` after `{número` in the third template is in the source.) Also verbatim:

- "«região»: «p»: região não definida (Portugal). [...] «m»: Região Autónoma da Madeira. [...] «a»: Região Autónoma dos Açores."
- "«data»: ‘yyyy' é o ano, ‘mm' o mês e ‘dd' o dia da consolidação."
- "«língua»: língua do ato jurídico (apenas português)." and "«formato do ficheiro»: [...] (HTML e PDF)."
- "O ELI é aplicado a todos os tipos de atos jurídicos publicados no Diário da República, 1.ª série, a partir 2 de janeiro de 1991"
- "Portugal implementou os três pilares do ELI, ao nível do jornal oficial, do ato jurídico e da consolidação."
- "Em 29 de março de 2019 concluiu a implementação do Pilar III do ELI ao nivel do ato jurídico, através da disponibilização dos metadados, publicados em conformidade com a recomendação do W3C ‘RDFa in XHTML: Syntax and Processing' (RDFa)" and "E em 2021 concluiu a implementação dos Pilares II e III do ELI ao nível da consolidação."
- Examples of LegalResource / LegalExpression / LegalFormat: `https://data.dre.pt/eli/dec-lei/2/2018/01/09/p/dre`, `.../dre/pt`, `.../dre/pt/html`; consolidated: `https://data.dre.pt/eli/dec-lei/18/2008/p/cons/20210721/`, `.../pt`, `.../pt/pdf`.
- Type acronyms seen in the table and examples: `ac`, `acsta`, `acstj`, `actconst`, `actcont`, `anun`, `asst`, `av`, `avbdp`, `decl`, `declretif`, `dec`, `dec-lei`, `decminrep`, `decpresrep`, `declegreg`, `decregul`, `decregulreg`, `lei`, `port`.
- Pillar III relation properties listed: `amends`, `based_on`, `cites`, `is_about`, `related_to`, `transposes`, `corrects`.

**EUR-Lex ELI register page for Portugal**, `https://eur-lex.europa.eu/eli-register/portugal.html`:

- Live today: 202, `text/html; charset=UTF-8`, 0 bytes, header `x-amzn-waf-action: challenge`. WebFetch also got an empty page.
- Archived copy `https://web.archive.org/web/20230524134505id_/https://eur-lex.europa.eu/eli-register/portugal.html`: 200, `text/html; charset=UTF-8`, 150,229 bytes. Verbatim templates there:

```
http://data.dre.pt/eli/diario/{series}/{number in the year}/{year}/{supplement}/{language}/{fileformat}
http://data.dre.pt/eli/{type}/{number}/{year}/{month}/{day}/{region}/dre/{language}/{fileformat}
http://data.dre.pt/eli/{type}/{number}/{year}/{region}/cons/{date}/{language}/{fileformat}
```

Also there: "Portugal has 3 types of URIs : the first for the official journal Diário da República , the second to identify the legal act and the third to the consolidated legislation." and "The ELI is applied to all types of legal acts published in the official journal Diário da República , 1st series, as of January 2, 1991". The archived copy is marked "Last update: 23/03/2020" and still said Portugal would "complete the implementation of the third pillar of the ELI during the year 2018", so the register page lags DRE's own page.

### 2.4 Is RDFa or JSON-LD actually served?

- **Not in the HTML at the ELI URL.** The shell has zero matches for `eli-act-document-metadata`, `typeof=`, `property="eli`, `ld+json`.
- **Yes, as an RDFa string inside the internal JSON.** `POST https://diariodarepublica.pt/dr/screenservices/dr/Legislacao_Conteudos/Conteudo_Detalhe/DataActionGetAllConteudoDetalheData` (`apiVersion "zArGTO0Cl4zl9FelceDBVQ"`, variables `Tipo`, `Key`; script `lp/bin/dre_detalhe.py`) returns `data.DetalheConteudo.ELIMetadataHTML` plus `ELI`, `URL_PDF`, `Texto`, `TextoFormatado`, `Sumario`, `Vigencia` and others.

| Act (`Tipo`, `Key`) | Status / size | `ELIMetadataHTML` | Relation triples |
|---|---|---|---|
| `decreto-lei`, `1-2018-114472723` | 200, `application/json; charset=utf-8`, 23,836 bytes | 8,000 chars | `eli:cites` 3, `eli:is_about` 7 |
| `lei`, `35-2014-25676932` | 200, 1,189,040 bytes | 129,218 chars | `eli:cites` 47, `eli:cited_by` 663, `eli:consolidated_by` 20, `eli:amended_by` 1, `eli:is_about` 63 |
| `decreto-lei`, `83-2016-105371771` | 200, 48,134 bytes | 13,830 chars | `eli:cites` 5, `eli:cited_by` 5, `eli:based_on` 2, `eli:consolidated_by` 2 |

Excerpt (first act): `<div data-container="" class="eli-act-document-metadata" prefix="eli: http://data.europa.eu/eli/ontology#"><div id="eli-legal-resource"><span about="http://data.dre.pt/eli/dec-lei/1/2018/01/08/p/dre" typeof="eli:LegalResource"></span>`

Sample targets from Lei n.º 35/2014: `eli:cites http://data.dre.pt/eli/lei/62/2007/09/10/p/dre`; `eli:cited_by http://data.dre.pt/eli/lei/75/2014/09/12/p/dre`; `eli:consolidated_by http://data.dre.pt/eli/lei/35/2014/p/cons/20240110`; `eli:amended_by http://data.dre.pt/eli/declretif/37-A/2014/8/19/p/dr/pt/html` (note the irregular form of that last URI: upper-case number, unpadded month, `dr`, and a format suffix).

All relations are act to act. I saw no article-level subject or object in these three responses.

**Consolidated versions have their own RDFa**, from a separate server action: `POST https://diariodarepublica.pt/dr/screenservices/dr/LegislacaoConsolidada/LegCons_Detalhe/ActionGetEliGeneralInfoConsolidacao` (`apiVersion "jARdAKCRKmvGyAUAmRNRwA"`; `inputParameters`: `DiplomaLegisId`, `DiplomaFragId`, `FragmentoVersaoId`, `ConsolidadaConteudoDetalhe` (the record returned by `DataActionGetDiplomaFragByIdAndApplicationSetting`), `FragmentoTitle`, `DataConsolidada`; script `lp/bin/dre_cons_eli.py`). Tested once, on Decreto-Lei n.º 83/2016: 200, `application/json; charset=utf-8`, 14,810 bytes, `ELIMetadataHTML` 14,148 chars. It adds:

- `eli:consolidates http://data.dre.pt/eli/dec-lei/83/2016/12/16/p/dre` (the original act);
- `eli:changed_by http://data.dre.pt/eli/dec-lei/10/2023/02/08/p/dre` and `.../dec-lei/84/2019/06/28/p/dre` (the two amending acts, matching the consolidation dates 20230208 and 20190628);
- `eli:is_member_of http://data.dre.pt/eli/dec-lei/83/2016/p/cons`, `eli:date_document 2023-02-08`, `eli:in_force ...#InForce-inForce`, plus 5 `eli:cites`, 5 `eli:cited_by`, 2 `eli:based_on`.

Excerpt: `<span about="http://data.dre.pt/eli/dec-lei/83/2016/p/cons/20230208" property="eli:changed_by" resource="http://data.dre.pt/eli/dec-lei/10/2023/02/08/p/dre">`

The header call for a consolidated act also returns its canonical ELI with the last consolidation date, e.g. `"ELI": "https://data.dre.pt/eli/dec-lei/83/2016/p/cons/20230208/pt/html"`.

- **No JSON-LD found anywhere.**
- **SKOS vocabularies are served as static files** (all 200, `application/octet-stream`): `https://files.dre.pt/eli/dre-incm-pt-region.rdf` (2,175 bytes), `.../dre-incm-pt-resource-type.rdf` (95,538 bytes), `.../dre-incm-pt-legal-agent.rdf`, `.../dre-incm-pt-legal-subject.rdf` (18,963,641 bytes). Excerpt (region): `<?xml version="1.0" encoding="utf-8"?> <rdf:RDF xmlns:owl="http://www.w3.org/2002/07/owl#" xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" [...] xmlns:skos="http://www.w3.org/2004/02/skos/core#"`.
- `https://data.dre.pt/eli/authority/resource-type/dec-lei` does not dereference to data; it ends at `https://diariodarepublica.pt/dr/pesquisa`.

### 2.5 Discrepancies between the ELI documentation and what is served

| Property | Documentation page says | RDFa actually served |
|---|---|---|
| Legal value, original acts | `legal_value`: `https://data.europa.eu/eli/ontology#LegalValue-unofficial` (listed among the constant properties) | HTML format: `LegalValue-official`; PDF format: `LegalValue-definitive` |
| Legal value, consolidated version (DL 83/2016) | same constant | HTML and PDF formats both `LegalValue-official`, although the law and the site say consolidated text is "sem valor legal" (1.3). Do not rely on this property |
| Licence | `license`: `https://data.dre.pt/eli/dec-lei/83/2016/p/dre/pt/html` | `eli:licence` with `http://data.dre.pt/eli/dec-lei/83/2016/p/dr/pt/html` |
| Subject URIs | `https://data.dre.pt/...` | `http://data.dre.pt/...` |

Both licence URIs resolve to `https://diariodarepublica.pt/dr/error` when fetched (they lack month/day; the second also says `dr` instead of `dre`). The intended target is clearly Decreto-Lei n.º 83/2016, which is the statutory regime in 1.2, not a licence. The old documentation address `https://dre.pt/identificador-europeu-legislacao` also ends at `/dr/error`.

---

## 3. dados.gov.pt

API: `https://dados.gov.pt/api/1/datasets/?q=<query>&page_size=100` and `https://dados.gov.pt/api/1/organizations/?q=<query>&page_size=20`. All calls: 200, `application/json`. Listing saved in `lp/out/dados_recheck.txt`.

Excerpt for `https://dados.gov.pt/api/1/datasets/?q=Di%C3%A1rio%20da%20Rep%C3%BAblica&page_size=20` (tail of the response): `"next_page": "https://dados.gov.pt/api/1/datasets/?q=Di%C3%A1rio+da+Rep%C3%BAblica&page_size=20&page=2", "page": 1, "page_size": 20, "previous_page": null, "total": 109}`

| Query | `total` | What the results are |
|---|---|---|
| `Diário da República` | 109 | Geodata and plans that mention the DR: e.g. "Zonas Adjacentes publicadas em Diário da República" (Agência Portuguesa do Ambiente, `notspecified`, wfs/wms/zip, 2019-07-19), "SRUP - Reserva Ecológica Nacional" (Direção-Geral do Território, `cc-by`, wfs/wms, 2026-06-22), municipal PDM layers (Câmara Municipal de Águeda, `cc-zero`) |
| `legislação` / `legislacao` | 62 | Environment guides and health datasets: e.g. "Guia do promotor - 'Legislação e regulação para a Economia do Hidrogénio'" (APA, `notspecified`, pdf, 2021-12-18) |
| `decreto-lei` | 87 | e.g. "Decreto-Lei n.º 232/2007" (Câmara Municipal da Calheta, `notspecified`, pdf, 2026-03-04, a single PDF); "Contratos 2020 - Decreto-Lei n.º 10-A/2020, de 13.03" (IMPIC, `cc-by`, xlsx, 2022-12-09) |
| `Assembleia da República` | 39 | INE election statistics (`cc-by`, json) and "meuParlamento.pt Open Data" (user-owned, `cc-by`, json, 2021-09-02; a mobile app simulating plenary votes) |
| `justiça` | 88 | Court statistics from INE and Direção-Geral da Política de Justiça (`cc-by`, csv/json) |
| `leis` | 8 | no title about legislation text |
| `diplomas` | 5 | no title about legislation text |
| `DRE`, `INCM`, `legislação consolidada`, `jurisprudência`, `acórdãos`, `atos legislativos` | 0 each | nothing |

Organisations search (`/api/1/organizations/?q=`): `Imprensa Nacional` returns 0. `Procuradoria` returns "Procuradoria Geral da República" (7 datasets). `Justiça` returns 9 organisations including "Direção-Geral da Política de Justiça" (75 datasets) and "Dados Abertos da Justiça" (16).

**Conclusion: nothing useful.** INCM is not a publisher there, and no dataset carries DR acts, consolidated legislation or case-law text.

---

## 4. PGDL (Procuradoria-Geral Distrital de Lisboa)

### 4.1 Reachability today

| URL | Result |
|---|---|
| `https://www.pgdlisboa.pt/leis/lei_main.php` | `curl: (56) Recv failure: Connection reset by peer` after a successful TLS handshake and after the request was sent. Same with the default curl UA, with `legal-research-probe`, with `Mozilla/5.0 (compatible; legal-research-probe/0.1)`, and with `--http1.1` |
| `https://www.pgdlisboa.pt/leis/lei_mostra_articulado.php?nid=775&tabela=leis` | connection reset |
| `https://www.pgdlisboa.pt/robots.txt`, `/home.php` | connection reset |
| `https://www.pgdlisboa.pt/` | `HTTP/1.0 302 Moved Temporarily`, `Location: https://www.pgdlisboa.pt/home.php`, `Server: xxx`, then reset |
| `http://www.pgdlisboa.pt/leis/lei_main.php` | `HTTP/1.0 302`, `Location: https://www.pgdlisboa.pt/leis/lei_main.php` |
| WebFetch tool (different network) on both `/leis/` URLs | `read ECONNRESET` |

So a front device answers redirects, but every PHP page resets. I cannot tell whether this is an outage or a block on non-browser clients.

### 4.2 Content, from Internet Archive copies

| Archived URL | Status / type | Original server headers |
|---|---|---|
| `https://web.archive.org/web/20260929223246id_/https://www.pgdlisboa.pt/leis/lei_main.php` | 200, `text/html; charset=ISO-8859-1`, 342,700 bytes | `x-archive-orig-server: Apache`, date 29 Sep 2026 |
| `https://web.archive.org/web/20260904174933id_/https://www.pgdlisboa.pt/leis/lei_mostra_articulado.php?nid=775&tabela=leis` | 200, `text/html; charset=ISO-8859-1`, 513,327 bytes | `Apache`, date 04 Sep 2026 |

- **`nid=775` is the Código Civil.** Excerpt: `DL n.º 47344/66, de 25 de Novembro CÓDIGO CIVIL (versão actualizada) Contém as seguintes alterações: [...] - Lei n.º 29/2026, de 23/06 - Lei n.º 39/2025, de 01/04 - DL n.º 48/2024, de 25/07`.
- **Encoding:** ISO-8859-1 (HTTP header and `<META http-equiv="Content-Type" content="text/html; charset=ISO-8859-1">`).
- **Article-level HTML:** yes. Each article is a `<table class="artigo">` block with the heading in a cell (`Artigo 2.º<br> (Assentos)`) and the text in `<td ... class=txt_base_n_l>`. A `<select name="artigo_id">` lists stable ids such as `775A0001`, `775A0002`.
- **Pagination:** 100 articles per page (100 `<table class="artigo">` blocks on the first page; "Páginas: 1 2 3 4 [...] 20 ... Seguinte >"), with links such as `lei_mostra_articulado.php?ficha=101&artigo_id=&nid=775&pagina=2&tabela=leis&nversao=&so_miolo=`.
- **Old versions:** links such as `lei_mostra_articulado.php?nid=775&tabela=lei_velhas&nversao=1&so_miolo=` (89 on that page), labelled like "- 1ª versão (DL n.º 47344/66, de 25/11)".
- **Coverage:** the index shows "Pág. 1 /21" (last-page link `lei_main.php?ficha=2001&codarea=&pagina=21&so_miolo=`, which implies 100 entries per page), a subject list of 82 areas, 32 diploma types, and a `buscacodigo` dropdown with 1,535 entries. My estimate from the paging is roughly 2,000 to 2,100 diplomas, a curated selection.
- **Terms:** the only notice on either page is the footer `© Copyright 2026. Todos os direitos reservados Desenvolvido por Javali`. Neither page contains a reuse statement, a licence, or the phrases "valor legal" or "não dispensa" (the only hits for "licen" and "reutiliza" are diploma titles).

---

## 5. EUR-Lex / CELLAR / N-Lex

### 5.1 SPARQL endpoint test

Endpoint `https://publications.europa.eu/webapi/rdf/sparql` (GET, `Accept: application/sparql-results+json`): 200, `application/sparql-results+json`, 670 bytes.

```sparql
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT ?work ?title WHERE {
  ?work cdm:resource_legal_id_celex "32016R0679"^^<http://www.w3.org/2001/XMLSchema#string> .
  ?expr cdm:expression_belongs_to_work ?work ;
        cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/POR> ;
        cdm:expression_title ?title .
} LIMIT 5
```

Response (one binding): `"work": {"type": "uri", "value": "http://publications.europa.eu/resource/cellar/3e485e15-11bd-11e6-ba9a-01aa75ed71a1"}, "title": {"type": "literal", "value": "Regulamento (UE) 2016/679 do Parlamento Europeu e do Conselho, de 27 de abril de 2016, relativo à proteção das pessoas singulares [...]`

### 5.2 Portuguese national implementing measures (NIMs)

All queries 200, `text/csv; charset=UTF-8`.

- `SELECT (COUNT(DISTINCT ?nim) AS ?n) WHERE { ?nim cdm:measure_national_implementing_implemented_by_country <http://publications.europa.eu/resource/authority/country/PRT> }` returns **9,148**.
- Predicate counts on those records: `cdm:work_title` 9,148; `cdm:measure_national_implementing_type_act` 9,008; `cdm:resource_legal_id_local` 8,877; `cdm:measure_national_implementing_implements_resource_legal` 8,837; `..._date_official_journal` 8,808; `..._number_official_journal` 8,794; `..._page_official_journal` 3,187; **`cdm:eli` 555**.
- Example record `72016L0680PRT_259947`: `type_act = Lei`, `resource_legal_id_local = 34/2009`, `date_official_journal = 2009-07-14`, `name_official_journal = Diaro da Republica I` (sic), `number_official_journal = 134/2009`, `page_official_journal = 04467-04481`, `work_title = Lei n.º 34/2009 de 14 de Julho - Estabelece o regime jurídico aplicável ao tratamento de dados referentes ao sistema judicial [...]`.
- Records with ELI (most recent first): `"72026L0325PRT_202603332","https://data.dre.pt/eli/port/236/2026/05/28/p/dre/pt/html","Portaria n.º 236/2026/1, de 28 de maio, Diário da República n.º 103/2026, Série I de 2026-05-28, [...]","32026L0325"`.

So older NIMs must be matched to DRE by type, number and date; recent ones carry the DRE ELI directly.

### 5.3 Reuse policy

Commission Decision 2011/833/EU, fetched from CELLAR by content negotiation: `http://publications.europa.eu/resource/celex/32011D0833` with `Accept: text/html, application/xhtml+xml`, `Accept-Language: eng` gives 303 to `http://publications.europa.eu/resource/cellar/cb76d4a0-c886-40bd-99d7-8db018a723d0.0010.03/DOC_1`, then 200, `application/xhtml+xml;charset=UTF-8`, 48,730 bytes. Verbatim:

> COMMISSION DECISION of 12 December 2011 on the reuse of Commission documents (2011/833/EU)

> Article 4 General principle. All documents shall be available for reuse: (a) for commercial or non-commercial purposes under the conditions laid down in Article 6; (b) without charge, subject to the provisions laid down in Article 9; and (c) without the need to make an individual application, unless otherwise provided in Article 7.

> Article 6 Conditions for reuse of documents. 1. Documents shall be made available for reuse without application unless otherwise specified and without restrictions or, where appropriate, an open licence or disclaimer setting out conditions explaining the rights of reusers. 2. Those conditions [...] may include the following: (a) the obligation for the reuser to acknowledge the source of the documents; (b) the obligation not to distort the original meaning or message of the documents; (c) the non-liability of the Commission for any consequence stemming from the reuse.

Article 2 limits the scope to "public documents produced by the Commission or by public and private entities on its behalf".

### 5.4 EUR-Lex website and N-Lex

| URL | Status / type | Note |
|---|---|---|
| `https://eur-lex.europa.eu/content/legal-notice/legal-notice.html` | 202, `text/html; charset=UTF-8`, 0 bytes | `x-amzn-waf-action: challenge`; plain HTTP clients get no content |
| `https://eur-lex.europa.eu/eli-register/portugal.html` | 202, 0 bytes | same |
| `https://n-lex.europa.eu/n-lex/legis_po/digesto_form` | 200, `text/html;charset=UTF-8`, 79,314 bytes | the Portugal search form. Excerpt: `Diário da República/Digesto / Legislation Portugal About the national database Search Legislation Direct links Diário da República National law in EUR-Lex National transposition National case-law`. Form posts to `/n-lex/legis_po/digesto_result` |
| `https://n-lex.europa.eu/n-lex/info/info-po/index` | 200, 40,034 bytes | description of the Portuguese database |
| `https://n-lex.europa.eu/n-lex/legis_pt/dre_form` (my first guess) | 200 but body says "We're sorry, the page you requested is not available for the moment." | the country code in N-Lex paths is `po`, not `pt` |

N-Lex description, verbatim: "The electronic edition of the Diário da República is legally binding (since 1 July 2006)"; "the legal acts published in the 1st series of the Diário da República are available since 1910, the legal acts published in the 2nd series [...] since 1980"; "An updated consultation tool of the consolidated text, without legal value, of the relevant legislation of the legal order (1030 legal regimes have already been consolidated )". That page is undated and still points to `https://dre.pt/`; the 1030 figure is far below the 6,120 entries in the sitemap.

---

## 6. Parliament open data

`https://www.parlamento.pt/Cidadania/Paginas/DadosAbertos.aspx`: 200, `text/html; charset=utf-8`, 377,813 bytes. Verbatim:

> A Assembleia da República (AR) disponibiliza dados abertos relativos à atividade parlamentar em formatos XML e JSON . Os dados podem ser livremente reutilizados por qualquer instituição ou pessoa para a criação de novos conteúdos, devendo apenas ser mencionada a fonte (Assembleia da República).

> Os dados estão organizados por áreas temáticas e dentro destas por legislaturas. A atualização dos dados abertos anteriores à legislatura atual é realizada com periodicidade mensal.

**Datasets offered** (page name, stated coverage "... - legislatura atual"): Agenda Parlamentar (current and future events); Atividades (II legislatura); Atividade dos Deputados (Constituinte); Composição de Órgãos (Constituinte); Cooperação Parlamentar (VI); Delegações Eventuais and Delegações Permanentes (IX); Diário da Assembleia da República (XI; "desde a XI Legislatura (2009)"); **Diplomas Aprovados** (II); Grupos Parlamentares de Amizade (V); Informação base (Constituinte); **Iniciativas** (II); Intervenções (II); Orçamento do Estado (X); Petições (VI); Perguntas e Requerimentos (VI); Registo Biográfico (Constituinte); Reuniões / Visitas (IX).

The page describes Diplomas Aprovados as: "Constam da lista de textos aprovados os Decretos Constitucionais, Decretos da Assembleia, Deliberações, Leis, Leis Constitucionais, Leis Orgânicas, Retificações, Regimentos, Regimentos da AR, Resoluções e Resoluções da AR."

**Files, per legislature** (example, XVII):

| URL | Status / type | Size |
|---|---|---|
| `https://app.parlamento.pt/webutils/docs/doc.txt?path=d8be5624-99b0-428f-82cb-0803f7e5566e&fich=DiplomasXVII_json.txt&Inline=true` | 200, `application/json` | 2,182,766 bytes |
| `https://app.parlamento.pt/webutils/docs/doc.xml?path=db611f3f-0fda-4d69-a65e-046830c0d7fe&fich=DiplomasXVII.xml&Inline=true` | listed, not downloaded | |
| `https://app.parlamento.pt/webutils/docs/doc.txt?path=0f6fdff8-1cd9-44c8-86d6-a7c5ce48cff5&fich=IniciativasXVII_json.txt&Inline=true` and `.../doc.xml?path=3411b9a6-5e3a-4458-8394-60a6182d89a5&fich=IniciativasXVII.xml&Inline=true` | listed, not downloaded | |

Excerpt (Diplomas JSON): `[{"Actividades":null,"Anexos":null,"AnoCivil":"2026","Id":"135972","Iniciativas":[{"DataFimleg":null,"DataInicioleg":null,"IniAnexos":null,"IniAutorDeputados":null,`

**Does it contain enacted law text? No.** `DiplomasXVII_json.txt` has 1,040 records (Resolução 391, Resolução da Assembleia da República 379, Decreto da Assembleia da República 123, Lei 111, Deliberação 33, Lei Orgânica 3). The longest string in the whole file is 668 characters. Each record has `Tipo`, `Numero`, `Titulo`, `LinkTexto` (a link to a file on `app.parlamento.pt`: 489 PDF, 377 DOCX, 22 DOC, 152 empty), linked `Iniciativas` (with `IniLinkTexto` links to bill texts: 995 DOCX, 95 DOC, 52 PDF) and `Publicacao`. Useful detail: `Publicacao[].URLDiario` is the ELI of the DR issue (present on 995 publication entries), e.g. `http://data.dre.pt/eli/diario/1/227/2026/0/pt/html` for a Lei numbered 70 ("Altera o Regime Jurídico das Autarquias Locais, em matéria de publicidade das deliberações", `pubdt` 2026-11-23). It points to the journal issue, not to the act. Note that `Numero` alone is not unique within a legislature file (two records are `Lei` / `70`, from different sessions).

---

## 7. Other existing projects

Found with `gh search repos` (38 queries, 221 unique repositories) and two `gh api search/code` queries. Metadata from `gh api repos/<name>` today. "README claim" means the project's own statement, not checked by me.

### 7.1 Corpora and pipelines

| Repository | Stars | Last push | Licence (GitHub field) | What it contains | Maintained? |
|---|---|---|---|---|---|
| https://github.com/lexifina/portugal-law | 68 | 2026-12-10 | NOASSERTION (LICENSE file: own work CC0 1.0; texts "stay under whatever terms their publishers give them") | README claim: one file per article, one commit per version on its entry-into-force date; Constitution with seven revisions; 34 codes; DR 1.ª série since 1976 and Diário do Governo since 1910 "com 18 650 das 23 350 leis e decretos-leis em vigor"; over 330,000 court decisions; Parliament records. 5.6 GB. Created 2026-10-28. Sister repos `portugal-azores-law`, `portugal-madeira-law` | Yes, pushed today |
| https://github.com/joaobarrosodev/leis-portugal | 3 | 2026-12-09 | MIT (code only; README says texts follow each source's conditions) | README claim: DR 1.ª série since 1833; about 54 thousand EU acts linked to transposing laws; 29 thousand Tribunal Constitucional rulings; "1,42 milhões de relações (alterações, revogações, retificações, transposições)"; version history for about 10 thousand diplomas; daily updates by GitHub Actions; exports as JSONL, SQLite, Parquet; MCP server. 2.7 GB. Created 2026-10-21 | Yes |
| https://github.com/LawAgents/pt | 0 | 2026-11-01 | NOASSERTION (README: scripts MIT, "the legal texts carry no licence of their own") | README claim: "4.987 diplomas em vigor, em 11.245 ficheiros", Markdown from DRE consolidated texts, counts as of 2026-10-22. Companion plugin https://github.com/LawAgents/legislacao-pt-plugin (MIT) | Recent |
| https://github.com/LawCodex/pt | 0 | 2026-10-11 | none | "Portuguese legislation as plain Markdown, one file per diploma, generated from the consolidated texts" of DRE. 57 MB | Single burst |
| https://github.com/TBI-AI-Incubator/codify | 15 | 2026-12-10 | Apache-2.0 | "Turn a statute book into Akoma Ntoso". Not Portugal-specific, but code search shows a DRE adapter at `codify/acquisition/adapters/pt/dre.py` that reads `ELIMetadataHTML` | Yes |
| https://github.com/andre15silva/pt-legal-git | 0 | 2026-10-31 | none | "A design and a plan for a visual, verifiable version history of Portuguese law", from DR and Parliament open data | Early |
| https://github.com/a2u/portuguese-laws-md-tools | 0 | 2026-05-04 | none | Exports the Código da Estrada to Markdown using Playwright against DRE. Companion `a2u/portuguese-laws-markdown` is empty (size 0) | One-off |
| https://github.com/abaiao-r/lex-populi | 0 | 2026-04-12 | MIT | Markdown legislation; README says texts come from `legalize-dev/legalize-pt` | One-off |
| https://github.com/gammadev-y/agora_crawl | 1 | 2025-10-08 | none | Description: crawler for "all historical laws from the Diário da República". No README | Stale |

### 7.2 Reference extraction and graph projects (closest to this project)

| Repository | Stars | Last push | Licence | What it contains | Maintained? |
|---|---|---|---|---|---|
| https://github.com/publicos-pt/pt_law_parser | 6 | 2015-12-15 | MIT | README: "structures the text according to the structure of the law, identifies references to other documents and to European law" | No (2015) |
| https://github.com/publicos-pt/pt_law_downloader | 3 | 2015-05-06 | MIT | "download the official texts of the Portuguese law"; authors named in README: Jorge C. Leitão and Helder Guerreiro | No |
| https://github.com/jorgecarleitao/pt_law_parser | 8 | 2015-01-08 | MIT | Parses the official PDFs to HTML | No |
| https://github.com/legistuga/dre-metadata-extractor | 0 | 2019-08-03 | GPL-3.0 | "A tool to extract references to laws within the Portuguese law. It reads files containing Portuguese legal documents (in plantext), finds references to other laws and adds links to them" | No (2019) |
| https://github.com/SquareWhite/pt-law-mcp | 0 | 2026-08-15 | none | "Navigates Portuguese tax law as a graph. EPUBs are parsed into articles and cross-references, stored in Neo4j"; 14 tax codes | Recent, small |
| https://github.com/telmomaciel9/RPCW2024-Projeto | 0 | 2026-10-25 | none | University of Minho course project: DR documents as an OWL ontology in GraphDB with SPARQL; "The source dataset was supplied by the course" | Coursework |
| https://github.com/Goncaloefm11/Projeto-RPCW2026 | 0 | 2026-09-24 | MIT | Same course, 2026: "Ingestão de um dataset público do DRE (JSON `.bz2`) para SQLite, modelado segundo uma ontologia OWL" | Coursework |

### 7.3 MCP servers, CLIs, assistants

| Repository | Stars | Last push | Licence | What it does |
|---|---|---|---|---|
| https://github.com/nikuscs/lauyer | 6 | 2026-09-20 | NOASSERTION | CLI for DGSI case law and DR legislation, "optimized for LLM consumption"; code search shows it calls the DRE screenservices |
| https://github.com/pipeworx-io/mcp-pt-law | 0 | 2026-12-04 | MIT | MCP: `pt_dre_get_act(type, number, year, publication_date?)` plus higher-court decisions |
| https://github.com/alissonthmaldaner-afk/mcp-advogados-pt | 0 | 2026-11-17 | none | MCP for lawyers: PGD Lisboa, DR, EU law, DGSI, Tribunal Constitucional, Citius |
| https://github.com/rafaelob/iajus-plugin-public-pt | 0 | 2026-11-30 | Apache-2.0 | Plugin catalogue for case law via DGSI |
| https://github.com/naps62/arcada | 6 | 2026-12-02 | AGPL-3.0 | Daily plain-language summaries of Série I with article-level citations; live site named in README |
| https://github.com/joaomelorodrigues/estadodalei | 0 | 2026-12-03 | AGPL-3.0 | Tracks Parliament bills and DR laws |
| https://github.com/timimata/lex | 0 | 2026-12-07 | MIT | "An open benchmark for question answering over Portuguese legislation (PT-PT)"; each question has an `as_of` date; corpus is the Código do Trabalho (Lei n.º 7/2009) by article version, plus tenancy law; dataset `timimata/lex` on Hugging Face (`cc-by-4.0`) |
| https://github.com/DamiaoCode/DRE-RSS | 3 | 2026-12-09 | none | RSS for Série II Parte L procurement notices |
| https://github.com/EduardoPamplona/portuguese-PT_legal_NER | 0 | 2025-09-26 | MIT | Training framework for legal NER |
| https://github.com/m-urculu/elina | 0 | 2026-08-17 | none | Showcase only; README says the source is private |

Code search for `"screenservices/dr/Legislacao"` returns 20 hits across `GoCarbonTracker/global-esg-law`, `Mais-Democracia/Estado-Aberto`, `Ribeiro-20/Helpdesk-Publico`, `andre15silva/pt-legal-git`, `naps62/arcada`, `nikuscs/lauyer`. Search for `"ELIMetadataHTML"` returns 22 hits including `legalize-dev/legalize-pipeline`, `TBI-AI-Incubator/codify`, `andre15silva/pt-legal-git`. Several projects therefore depend on the same undocumented DRE endpoints.

### 7.4 dre.tretas.org

| URL | Status / type | Excerpt |
|---|---|---|
| `https://dre.tretas.org/` (live) | 403, `text/html; charset=UTF-8`, `server: cloudflare`, `cf-mitigated: challenge` | `<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>` |
| `https://web.archive.org/web/20260303125626id_/https://dre.tretas.org/` | 200, `text/html; charset=utf-8`, 6,850 bytes, `x-archive-orig-server: gunicorn/20.0.4`, `memento-datetime: Tue, 03 Mar 2026 12:56:26 GMT` | `Diários da República - Procura de Documentos [...] Diários da República Procurar Por data Top FAQ Acerca Ajuda RSS Registar Entrar dre.tretas.org [...] Procura em texto livre no Diário da República` |

So the site was serving on 2026-03-03 and today answers only a Cloudflare bot challenge (WebFetch also got 403). On its source code: the archived page's `og:site_name` is "Diários da República - Versão do cidadão", and https://github.com/mpmendespt/dre (0 stars, last push 2015-12-28, GPL-3.0, Django 1.5 + Xapian) is described as "Diário da República Electrónico - Versão do Cidadão". Its README says `git clone https://github.com/heldergg/dre.git`, but `gh api repos/heldergg/dre` returns 404 and the user `heldergg` now has 0 public repositories. That this old copy is the code behind dre.tretas.org is my inference from the matching name, not something either page states.

### 7.5 Hugging Face datasets for Portuguese (PT) law

From `https://huggingface.co/api/datasets?search=...` and each card (all 200):

| Dataset | Licence field | Last modified | Card says |
|---|---|---|---|
| `joaobarrosodev/leis-portugal-indice` | other | 2026-12-07 | SQLite index, one chunk per article and per wording, "cerca de 1,5 milhões de pedaços", FTS5 |
| `endomorphosis/ipfs_portugal_laws` | other | 2026-11-06 | "Research snapshot of official national legislation from Diário da República (dre.pt / files.dre.pt) official gazette PDFs"; snapshot 2026-09-17; 9,942 laws, 110,217 articles; "Coverage: shard leftover OCR incomplete" |
| `BeatrizCanaverde/LegalBench.PT` | none | 2026-11-06 | benchmark, see 8.1 |
| `timimata/lex` | cc-by-4.0 | 2026-10-16 | questions on labour and tenancy law with `as_of` date and required articles |
| `ffantini/jurisprudencia_stj_pt` | cc-by-4.0 | 2025-10-07 | 5% random sample of 2025 Supremo Tribunal de Justiça rulings with summaries |
| `ChatNoirAI/jurisprudencia-portuguesa` | apache-2.0 | 2026-11-17 | Portuguese case law as JSON files in a ZIP |
| `hugosousa/dgsi` | none | 2024-01-16 | no description; metadata shows 493,316 rows with fields `url` and `text` |
| `teex-pt/amalia-cita-legal` | cc0-1.0 | 2026-07-14 | access-restricted ("You must have access to it and be authenticated"); content not seen |
| `stjiris/portuguese-legal-sentences-v0`, `stjiris/IRIS_sts` | apache-2.0, mit | 2024-04-17 | see 8.1 |

---

## 8. Academic research

### 8.1 European Portuguese (PT-PT)

| Work | Verified at | Notes from the fetched record |
|---|---|---|
| Rodrigues, Gomes, Silva, Branco, Santos, Lopes Cardoso, Osório, "Advancing Neural Encoding of Portuguese with Transformer Albertina PT-*" (2023) | arXiv API `https://export.arxiv.org/api/query?id_list=2305.06721` (200, `application/atom+xml`); model card `https://huggingface.co/PORTULAN/albertina-900m-portuguese-ptpt-encoder` (licence `mit`) | General-purpose encoder with PT-PT and PT-BR variants. **No legal Albertina variant exists in the PORTULAN listing**: `api/models?author=PORTULAN&search=albertina` returns 9 models, none legal |
| ParlamentoPT dataset | `https://huggingface.co/datasets/PORTULAN/parlamento-pt` (licence `other`) | "transcriptions of debates in the Portuguese Parliament [...] collected from the Portuguese Parliament portal in accordance with its open data policy"; built to train Albertina |
| Melo, Santos, Dias, "A Semantic Search System for the Supremo Tribunal de Justiça", EPIA 2023, LNCS, pp. 142-154 | Crossref `https://api.crossref.org/works/10.1007/978-3-031-49011-8_12` (200) | The IRIS line of work (INESC-ID with the Supremo Tribunal de Justiça) |
| Legal-BERTimbau models | `https://huggingface.co/api/models?search=Legal-BERTimbau` (31 models, e.g. `rufimelo/Legal-BERTimbau-base`, `-large`, `-sts-base`); `author=stjiris` (26 models, e.g. `stjiris/bert-large-portuguese-cased-legal-mlm`, licence `mit`) | rufimelo card: "a fine-tuned BERT model based on BERTimbau Large"; stjiris cards: "Work developed as part of Project IRIS" with thesis link `https://rufimelo99.github.io/SemanticSearchSystemForSTJ/`. Note the base model is Brazilian (the card quotes "BERTimbau Base is a pretrained BERT model for Brazilian Portuguese") |
| `stjiris/portuguese-legal-sentences-v0` (apache-2.0), `stjiris/IRIS_sts` (mit) | dataset cards (200) | "Collection of Legal Sentences from the Portuguese Supreme Court of Justice"; sentence pairs for semantic textual similarity |
| Zanatti, Melo, Won, Ribeiro, Pinto, "Exploring embeddings and document structure recognition for extractive summarization of Portuguese Supreme Court judgments", Intelligent Systems with Applications, 2026-09 | Crossref search result, doi:10.1016/j.iswa.2026.200688 | metadata only |
| Cordeiro, Dias, Santos, "LeSSE—A Semantic Search Engine Applied to Portuguese Consumer Law", EPIA 2023, LNCS, pp. 118-130 | Crossref `https://api.crossref.org/works/10.1007/978-3-031-49011-8_10` (200) | metadata only |
| Duarte, Santos, Dias, Baptista, "Semantic Norm Recognition and its application to Portuguese Law" (2022) | arXiv 2203.05425 | Abstract: SNR system "trained on a domain-specific (legal) text corpus taken from Portuguese Consumer Law", uses BERTimbau, "81.44% F1-score". The closest academic work to structured extraction from Portuguese legislation |
| Canaverde, Pires, Ribeiro, Martins, "LegalBench.PT: A Benchmark for Portuguese Law" | arXiv 2502.16357; `https://aclanthology.org/2026.nllp-1.30/` (200, title matches); dataset `BeatrizCanaverde/LegalBench.PT` | Abstract: "the first comprehensive legal benchmark covering key areas of Portuguese law", built from real law exams converted with GPT-4o |
| Almeida, Amorim, "A Legal Framework for Natural Language Processing Model Training in Portugal" | arXiv 2405.00536; comment field: "LEGAL2024 Legal and Ethical Issues in Human Language Technologies, LREC 2024" | On copyright and data-protection constraints for training in Portugal; relevant to section 1 |
| Saias, Quaresma (Universidade de Évora), "A Methodology to Create Legal Ontologies in a Logic Programming Based Web Information Retrieval System", Artificial Intelligence and Law, 2004-12 | Crossref doi:10.1007/s10506-005-4162-1; book-chapter version doi:10.1007/978-3-540-32253-5_12 (Law and the Semantic Web, LNCS, 2005) | metadata only |

### 8.2 Brazilian Portuguese (kept separate on purpose)

| Work | Verified at |
|---|---|
| "RoBERTaLexPT: A Legal RoBERTa Model pretrained with deduplication for Portuguese" (cited on the LegalPT card as `garcia-etal-2024-robertalexpt`) | `https://aclanthology.org/2024.propor-1.38/` (200) |
| LegalPT corpus, `eduagarcia/LegalPT_dedup` | dataset card: "Language(s) (NLP): Portuguese (pt-BR and pt-PT)". The card's table lists Ulysses-Tesemõ (2,216,656 documents; "a legal corpus in Brazilian Portuguese"), MultiLegalPile (PT) subsets CJPG (14,068,634), BRCAD-5 (3,128,292), EUR-Lex Caselaw (104,312), EUR-Lex Contracts (11,581), EUR-Lex Legislation (232,556), Legal MC4 (191,174), then ParlamentoPT (2,670,846), Iudicium Textum (198,387; Supreme Federal Court of Brazil), Acordãos TCU (634,711; Brazilian Federal Court of Accounts), DataSTF (737,769). Total 24,194,918, or 11,946,015 after deduplication. The parts I can tie to Portugal or the EU are ParlamentoPT and the EUR-Lex subsets, about 12% of the documents |
| "LeNER-Br: A Dataset for Named Entity Recognition in Brazilian Legal Text" (PROPOR 2018) | Crossref doi:10.1007/978-3-319-99722-3_32 |
| "RulingBR: A Summarization Dataset for Legal Texts" (PROPOR 2018) | Crossref doi:10.1007/978-3-319-99722-3_26 |
| "UlyssesLegalNER-Br: from Legislative to Legal, a comprehensive corpus of Brazilian legal documents for Named Entity Recognition" | `https://aclanthology.org/2026.propor-1.33/` (200) |
| "LegalBert-pt: A Pretrained Language Model for the Brazilian Portuguese Legal Domain" | Crossref doi:10.1007/978-3-031-45392-2_18 |
| "CDJUR-BR -- A Golden Collection of Legal Document from Brazilian Justice with Fine-Grained Named Entities" | arXiv 2305.18315 |
| "Datasets for Portuguese Legal Semantic Textual Similarity" | arXiv 2306.00007 |
| "Linguistic Legal Concept Extraction in Portuguese" | arXiv 1810.09379; Crossref doi:10.3233/978-1-61499-935-5-181 |
| `eduagarcia/PortuLex_benchmark` | Hugging Face API (200) |

### 8.3 Gaps found

- **Citation or reference extraction on Portuguese legislation:** no paper found. arXiv API (`https://export.arxiv.org/api/query`, all 200): `abs:"Portuguese legislation"` returns 1 (the Almeida and Amorim paper above); `all:"Diário da República"` returns 0; `all:"Portuguese" AND all:"legal" AND all:"citation"` returns 0; `all:"Portuguese" AND all:"legislation" AND all:"references"` returns 2 (CDJUR-BR and an unrelated physics paper). Crossref bibliographic searches returned nothing relevant; one web search returned only EU and non-Portuguese work. What exists is code (7.2) and the official ELI relation metadata (2.4).
- **Akoma Ntoso / LegalDocML in Portugal:** one web search found no source for adoption by INCM or the Assembleia da República. What I observed directly: DRE publishes ELI with RDFa, and Parliament publishes its own XML/JSON structures. The only Akoma Ntoso link is the third-party `TBI-AI-Incubator/codify` adapter.
- **Formalisation / computational law for Portuguese statutes:** nothing verified.
- **Universidade do Minho, Porto, NOVA:** no legal-NLP paper verified. Minho appears only through the two course projects in 7.2.

---

## Unverified / could not confirm

- **EUR-Lex live pages** (`eli-register/portugal.html`, legal notice): blocked by an AWS WAF challenge (202, empty). The ELI register content above is from a 2023-05-24 archive copy, so its current wording is unknown. I did not fetch any EUR-Lex copyright notice; only Decision 2011/833/EU itself, via CELLAR. Whether later decisions amend or replace it was not checked.
- **PGDL live site:** every PHP page reset the connection. All content statements are from archive copies dated 2026-09-04 and 2026-09-29. The size estimate (about 2,000 to 2,100 diplomas) is inferred from "Pág. 1 /21". I found no terms page; one may exist elsewhere on the site.
- **dre.tretas.org:** live content not retrievable (Cloudflare challenge). Whether it is still updated, and where its source now lives, is unknown.
- **What "acordos [...] para acesso automatizado" means in practice:** I found the statutory wording only. I found no INCM page describing such agreements, prices, an API, or a rate-limit policy. Whether unlicensed automated access to the internal endpoints is tolerated is not stated anywhere I fetched.
- **Lei n.º 74/98, artigo 1.º, n.º 5:** quoted only as cited by DRE's legal notice; I did not fetch the article.
- **Copyright status of INCM's consolidated text and notes:** the CDADC articles are quoted, but no source I fetched applies them to DRE consolidations.
- **All "README claim" figures in section 7** (corpus sizes, 1.42 million relations, coverage percentages): self-reported, not checked against the repositories' contents.
- **`eli:cites` versus inline links:** for Lei n.º 35/2014 the RDFa has 47 `eli:cites` and the text has 95 inline links. I did not check how the two sets relate, nor whether either is complete.
- **RDFa for consolidated versions:** tested on one act only (Decreto-Lei n.º 83/2016). Whether `eli:changed_by` is complete for heavily amended codes, and whether any article-level relation exists, was not checked.
- **RDFa coverage across acts:** only three original acts were inspected (DL 1/2018, Lei 35/2014, DL 83/2016). I did not test acts before 1991 or 2.ª série acts.
- **N-Lex figure "1030 legal regimes"** is undated and conflicts with the sitemap count; treat as stale.
- **INESC-ID IRIS project page** `https://www.inesc-id.pt/projects/PR07005/`: returns 200 with a generic page titled "INESC-ID" and no project text. Project facts come from the Hugging Face cards only.
- **dblp records** (`https://dblp.org/rec/conf/epia/CordeiroDS23.bib`, `.../MeloSD23.bib`): 202 with an Anubis bot challenge; the two EPIA papers were verified through Crossref instead.
- **Seen only in web-search snippets, not fetched:** Dias and Ribeiro, "Contributions to Legal Document Summarization: Judgments from the Portuguese Supreme Court of Justice" (SLATE 2024; `https://repositorio.iscte-iul.pt/bitstream/10071/34597/1/conferenceObject_106890.pdf`); the claim that Saias and Quaresma's system was applied to the Procuradoria-Geral da República's documents; that LeSSE was funded by or built with INCM; two e-Pública articles on formalisation and "rules as code" (`https://revistas.rcaap.pt/epublica/...`).
- **Hugging Face:** `adrianodias8/portuguese-law-cpt` returned 401 from the datasets API (the GitHub repo of that name holds a dataset card); `teex-pt/amalia-cita-legal` is access-restricted, so its content is unknown.
- **dados.gov.pt organisation listings:** the organisations "Procuradoria Geral da República" (7 datasets) and "Dados Abertos da Justiça" (16) exist, but my per-organisation dataset query returned no rows, so I did not see their dataset titles. Keyword searches still found nothing on legislation or case-law text.
- **Brazilian paper authors and years** are left out of 8.2 where I had only the title and identifier on record.
- **Absence claims** (no PT citation-extraction paper, no Akoma Ntoso adoption, no legal Albertina) rest on a limited number of searches and are not proof that nothing exists.
