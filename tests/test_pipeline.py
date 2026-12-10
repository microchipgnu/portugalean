"""The pipeline end to end, on the fixture snapshot (real articles, no network)."""

import gzip
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from ptlaw import paths, schema
from ptlaw.analysis import graph
from ptlaw.analysis import model as M
from ptlaw.analysis.findings import analyze
from ptlaw.analysis.pipeline import _AMENDING_HEADING, _OPERATIVE, _approved_names, _name_key, extract_and_resolve, reference_uid
from ptlaw.ingestion.dre import DreError
from ptlaw.ingestion.export import export_snapshot, import_snapshot
from ptlaw.ingestion.fetch import fetch_all
from ptlaw.reports.build import build_reports
from ptlaw.verification.leangen import generate
from tests.support import AS_OF, FIXTURE, Workspace, quiet

CC, CT, CPC = "pt/dec-lei/47344/1966", "pt/lei/7/2009", "pt/lei/41/2013"


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = Workspace().__enter__()
        cls.addClassCleanup(cls.ws.__exit__)
        extract_and_resolve(log=quiet)
        generate(log=quiet)

    # ---- resolution ------------------------------------------------------------------
    def test_relative_citation_resolves(self):
        ref = self.ws.reference("b1/art-463/n-2", "alínea e) do número anterior")
        self.assertEqual((ref["status"], ref["target_id"]), (M.RESOLVED, f"{CT}#b1/art-463/n-1/al-e"))

    def test_alinea_that_does_not_exist(self):
        # N.º 3 says the same words as n.º 2, but its "número anterior" has no alíneas.
        ref = self.ws.reference("b1/art-463/n-3", "alínea e) do número anterior")
        self.assertEqual((ref["status"], ref["confidence"], ref["target_numero"], ref["target_alinea"]), (M.TARGET_MISSING, "high", "2", "e"))

    def test_alinea_cited_in_the_wrong_numero(self):
        ref = self.ws.reference("b1/art-285/n-14", "alínea m) do n.º 1 do artigo 3.º")
        self.assertEqual((ref["status"], ref["target_id"]), (M.TARGET_MISSING, f"{CT}#b1/art-3"))
        conn = self.ws.db()
        self.assertIsNotNone(conn.execute("SELECT 1 FROM provision WHERE id = ?", (f"{CT}#b1/art-3/n-3/al-m",)).fetchone())
        conn.close()

    def test_repealed_target_and_its_updated_sibling(self):
        stale = self.ws.reference("b1/art-1937/al-d", "n.º 3 do artigo 2192.º")
        self.assertEqual((stale["status"], stale["target_id"]), (M.RESOLVED_REVOKED, f"{CC}#b1/art-2192/n-3"))
        updated = self.ws.reference("b1/art-2195/al-b", "n.º 2 do artigo 2192.º")
        self.assertEqual((updated["status"], updated["target_id"]), (M.RESOLVED, f"{CC}#b1/art-2192/n-2"))

    def test_renumbering_left_a_relative_citation_on_a_repealed_numero(self):
        ref = self.ws.reference("b1/art-249/n-7", "número anterior")
        self.assertEqual((ref["status"], ref["target_id"]), (M.RESOLVED_REVOKED, f"{CPC}#b1/art-249/n-6"))

    def test_target_repealed_by_a_note_that_the_state_field_missed(self):
        # "Ao pagamento das prestações anuais é aplicável o disposto nos artigos 1505.º e 1506.º"
        conn = self.ws.db()
        rows = conn.execute("SELECT status, target_article FROM reference WHERE source_id = ? ORDER BY target_article", (f"{CC}#b1/art-1531/n-1",)).fetchall()
        issues = conn.execute("SELECT count(*) FROM extraction_issue WHERE code = 'status_note_conflict' AND provision_id IN (?, ?)", (f"{CC}#b1/art-1505", f"{CC}#b1/art-1506")).fetchone()[0]
        conn.close()
        self.assertEqual([tuple(row) for row in rows], [(M.RESOLVED_REVOKED, "1505"), (M.RESOLVED_REVOKED, "1506")])
        self.assertEqual(issues, 2)

    def test_shared_head_missing_under_both_readings(self):
        ref = self.ws.reference("b1/art-1102/n-1/al-c", "alínea e) do n.º 2")
        self.assertEqual((ref["status"], ref["method"], ref["confidence"], ref["target_article"]), (M.TARGET_MISSING, "shared_head", "high", "1097"))

    def test_nothing_is_broken_merely_for_not_being_ingested(self):
        conn = self.ws.db()
        instruments = {row[0] for row in conn.execute("SELECT id FROM instrument")}
        for ref in conn.execute("SELECT * FROM reference WHERE status IN (?, ?, ?)", (M.TARGET_MISSING, M.RESOLVED_REVOKED, M.RESOLVED_SUSPENDED)):
            self.assertIn(ref["target_instrument"], instruments, ref["quote"])
        # Acts outside the corpus: identified, and left alone.
        outside = {
            (row["source_id"].split("#")[1], row["quote"]): (row["status"], row["target_id"])
            for row in conn.execute("SELECT * FROM reference WHERE status IN (?, ?, ?)", (M.NOT_INGESTED, M.EXTERNAL_NAMED, M.EU))
        }
        conn.close()
        self.assertEqual(outside[("b1/art-1775/n-1/al-a", "artigos 272.º-A a 272.º-C do Decreto-Lei n.º 324/2007, de 28 de Setembro")], (M.NOT_INGESTED, None))
        self.assertEqual(outside[("b1/art-730", "n.os 1 e 2 do artigo 48.º da Lei da Arbitragem Voluntária")], (M.EXTERNAL_NAMED, None))
        self.assertEqual(outside[("b1/art-334", "artigos 481.º e seguintes do Código das Sociedades Comerciais")], (M.EXTERNAL_NAMED, None))

    def test_quotes_are_exact_and_uids_stable(self):
        conn = self.ws.db()
        rows = conn.execute("SELECT r.*, a.text AS article_text FROM reference r JOIN provision a ON a.id = r.source_article_id WHERE r.status != ?", (M.PARSER_ERROR,)).fetchall()
        conn.close()
        self.assertGreater(len(rows), 50)
        for row in rows:
            self.assertEqual(row["article_text"][row["start"] : row["end"]], row["quote"])
        self.assertEqual(len({row["uid"] for row in rows}), len(rows))
        # The same citation has the same uid in the full corpus (see reports/).
        self.assertEqual(self.ws.reference("b1/art-463/n-3", "alínea e) do número anterior")["uid"], "9ed284142f")
        self.assertEqual(reference_uid("x#b1/art-1", 3, 9, 0, ("x", 1, "2", None, None, None)), reference_uid("x#b1/art-1", 3, 9, 0, ("x", 1, "2", None, None, None)))

    def test_run_is_deterministic(self):
        conn = self.ws.db()
        before = conn.execute("SELECT uid, status, target_id FROM reference ORDER BY uid").fetchall()
        conn.close()
        extract_and_resolve(log=quiet)
        conn = self.ws.db()
        after = conn.execute("SELECT uid, status, target_id FROM reference ORDER BY uid").fetchall()
        conn.close()
        self.assertEqual([tuple(row) for row in before], [tuple(row) for row in after])

    # ---- graph -----------------------------------------------------------------------
    def test_incoming_and_outgoing(self):
        conn = self.ws.db()
        incoming = {row["source_id"].split("#")[1] for row in graph.incoming(conn, f"{CC}#b1/art-2192")}
        outgoing = {row["target_id"] for row in graph.outgoing(conn, f"{CC}#b1/art-2195")}
        conn.close()
        self.assertLessEqual({"b1/art-1937/al-d", "b1/art-2195/al-b"}, incoming)
        self.assertIn(f"{CC}#b1/art-2194", outgoing)

    def test_strongly_connected_components(self):
        edges = {"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}, "e": {"f"}, "f": {"e"}}
        components = sorted(sorted(component) for component in graph.strongly_connected(edges))
        self.assertEqual(components, [["a", "b", "c"], ["e", "f"]])

    # ---- classification --------------------------------------------------------------
    def _classes(self) -> dict:
        conn = self.ws.db()
        out = {row["id"]: row["classification"] for row in conn.execute("SELECT id, classification FROM finding WHERE rank IS NOT NULL")}
        conn.close()
        return out

    def _pretend_lean_passed(self) -> None:
        manifest = (paths.LEAN_DIR.parent / "manifest.json").read_bytes()
        paths.BUILD_DIR.mkdir(exist_ok=True)
        (paths.BUILD_DIR / "lean_check.json").write_text(json.dumps({"ok": True, "manifest_sha256": hashlib.sha256(manifest).hexdigest()}))

    def _review(self, verdict: str) -> None:
        path = paths.DATASETS_DIR / "reviews" / f"{AS_OF}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"finding": "F-9ed284142f", "verdict": verdict, "note": "test", "reviewer": "test", "date": AS_OF,
                 "checked_against": ["https://diariodarepublica.pt/dr/detalhe/lei/7-2009-602073"], "citing_words_found_in_an_act": True}  # fmt: skip
        path.write_text(json.dumps({"snapshot": AS_OF, "reviews": {"9ed284142f": entry}}))

    def test_a_defect_is_verified_only_with_proof_and_review(self):
        for name in ("lean_check.json",):
            (paths.BUILD_DIR / name).unlink(missing_ok=True)
        shutil.rmtree(paths.DATASETS_DIR / "reviews", ignore_errors=True)

        analyze(log=quiet)  # neither proof nor review
        self.assertEqual(set(self._classes().values()), {M.POTENTIAL_DEFECT})

        self._review("confirmed")
        analyze(log=quiet)  # review, but the Lean build has not been checked
        self.assertEqual(self._classes()["F-9ed284142f"], M.POTENTIAL_DEFECT)

        self._pretend_lean_passed()
        analyze(log=quiet)  # both
        classes = self._classes()
        self.assertEqual(classes["F-9ed284142f"], M.VERIFIED_DEFECT)
        self.assertEqual(classes["F-77c758b3d2"], M.POTENTIAL_DEFECT)  # proved, not reviewed

        (paths.LEAN_DIR.parent / "manifest.json").write_text((paths.LEAN_DIR.parent / "manifest.json").read_text() + "\n")
        analyze(log=quiet)  # the proofs that were checked are not the ones on disk
        self.assertEqual(self._classes()["F-9ed284142f"], M.POTENTIAL_DEFECT)
        generate(log=quiet)

        self._pretend_lean_passed()
        self._review("rejected")
        analyze(log=quiet)
        self.assertEqual(self._classes()["F-9ed284142f"], M.REJECTED)

    # ---- files -----------------------------------------------------------------------
    def test_export_import_round_trip_and_tamper_detection(self):
        out = self.ws.root / "roundtrip"
        export_snapshot(AS_OF, out_dir=out, log=quiet)
        for name in ("provision.jsonl.gz", "instrument.jsonl.gz", "amendment.jsonl.gz"):
            self.assertEqual(gzip.decompress((out / name).read_bytes()), gzip.decompress((FIXTURE / name).read_bytes()), name)
        self.assertEqual(json.loads((out / "MANIFEST.json").read_text()), json.loads((FIXTURE / "MANIFEST.json").read_text()))

        rows = [json.loads(line) for line in gzip.open(out / "provision.jsonl.gz", "rt", encoding="utf-8")]
        for row in rows:
            self.assertEqual(schema.errors(row, schema.load("provision")), [])
        self.assertTrue(any("text" not in row for row in rows))  # derived units carry offsets, not text

        victim = next(row for row in rows if row["kind"] == "artigo")
        victim["text"] = victim["text"].replace("a", "e", 1)
        data = gzip.compress("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows).encode(), mtime=0)
        (out / "provision.jsonl.gz").write_bytes(data)
        with self.assertRaises(SystemExit) as raised:
            import_snapshot(AS_OF, in_dir=out, db_path=self.ws.root / "other.sqlite", log=quiet)
        self.assertIn("does not match the hash", str(raised.exception))

    def test_report_is_built_and_valid(self):
        self._review("confirmed")
        self._pretend_lean_passed()
        analyze(log=quiet)
        out = build_reports(log=quiet)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(schema.errors(report, schema.load("report")), [])
        self.assertEqual(report["counts"]["instruments"], 3)
        self.assertEqual(report["counts"]["references"], sum(report["counts"]["by_status"].values()))
        top = report["defects"][0]
        self.assertEqual((top["rank"], top["id"], top["classification"]), (1, "F-9ed284142f", M.VERIFIED_DEFECT))
        self.assertIn("⟦alínea e) do número anterior⟧", top["context"])
        self.assertIn("F-9ed284142f", (out / "report.md").read_text(encoding="utf-8"))
        findings = [json.loads(line) for line in gzip.open(out / "findings.jsonl.gz", "rt", encoding="utf-8")]
        self.assertEqual([e for row in findings for e in schema.errors(row, schema.load("finding"))], [])


class Names(unittest.TestCase):
    def test_name_under_which_an_act_approves_its_code(self):
        # Sumário of Decreto-Lei n.º 433/99; DRE lists it as "Código de Procedimento e Processo Tributário - CPPT".
        self.assertEqual(_approved_names("Aprova o Código de Procedimento e de Processo Tributário"), ["Código de Procedimento e de Processo Tributário"])
        # Lei n.º 15/2001, artigo 1.º
        self.assertEqual(
            _approved_names("1 - É aprovado o Regime Geral das Infracções Tributárias anexo à presente lei e que dela faz parte integrante."),
            ["Regime Geral das Infracções Tributárias"],
        )
        # Sumário of Decreto-Lei n.º 287/2003: two codes approved, a third only amended.
        self.assertEqual(
            _approved_names(
                "No uso da autorização legislativa concedida pela Lei n.º 26/2003, de 30 de Julho, aprova o Código do Imposto Municipal sobre Imóveis e o "
                "Código do Imposto Municipal sobre as Transmissões Onerosas de Imóveis, altera o Código do Imposto do Selo, altera o Estatuto dos Benefícios Fiscais"
            ),
            ["Código do Imposto Municipal sobre Imóveis", "Código do Imposto Municipal sobre as Transmissões Onerosas de Imóveis"],
        )

    def test_an_act_that_speaks_of_another_acts_code_names_nothing(self):
        self.assertEqual(_approved_names("Altera o Decreto-Lei n.º 433/99, de 26 de outubro, que aprova o Código de Procedimento e de Processo Tributário"), [])
        self.assertEqual(_approved_names("É aprovado o Estatuto, anexo ao presente diploma"), [])

    def test_names_are_compared_across_the_spelling_agreement(self):
        self.assertEqual(_name_key("Regime Geral das Infracções Tributárias"), _name_key("Regime Geral das Infrações Tributárias"))
        self.assertNotEqual(_name_key("Código de Processo Civil"), _name_key("Código de Processo Penal"))

    def test_clauses_that_amend_or_repeal_what_they_cite(self):
        # Decreto Legislativo Regional n.º 37/2008/A, artigo 82.º; Decreto-Lei n.º 185/93, artigo 2.º
        self.assertTrue(_OPERATIVE.search("1 - São revogados o n.º 5 do artigo 4.º, os artigos 14.º a 18.º-A, 32.º, 33.º e 33.º-A do Decreto Legislativo Regional n.º 5/2003/A, de 11 de Março."))
        self.assertTrue(_OPERATIVE.search("Os artigos 162.º, 163.º, 164.º, 166.º, 167.º, 169.º, 170.º, 172.º e 173.º do Decreto-Lei n.º 314/78, de 27 de Outubro, passam a ter a seguinte redacção:"))
        self.assertTrue(_AMENDING_HEADING.search("Norma revogatória"))
        self.assertTrue(_AMENDING_HEADING.search("Alteração ao Decreto-Lei n.º 12/2004, de 9 de Janeiro"))
        # Decreto-Lei n.º 92/2017, artigo 12.º, n.º 3; Lei n.º 35/2012, artigo 6.º: ordinary references.
        self.assertFalse(_OPERATIVE.search("é aplicável o disposto no n.º 5 do artigo 106.º da Lei das Comunicações Eletrónicas, aprovada pela Lei n.º 5/2004, de 10 de fevereiro."))
        self.assertFalse(_OPERATIVE.search("a que se refere o n.º 3 do artigo 99.º da Lei n.º 5/2004, de 10 de fevereiro, alterada e republicada pela Lei n.º 51/2011, de 13 de setembro"))
        self.assertFalse(_AMENDING_HEADING.search("Custos líquidos do serviço universal"))


class Schema(unittest.TestCase):
    def test_checker_reports_what_is_wrong(self):
        spec = {"type": "object", "required": ["id"], "additionalProperties": False,
                "properties": {"id": {"type": "string", "pattern": "^F-"}, "rank": {"type": ["integer", "null"], "minimum": 1}, "kind": {"enum": ["a", "b"]}}}  # fmt: skip
        self.assertEqual(schema.errors({"id": "F-1", "rank": None, "kind": "a"}, spec), [])
        found = schema.errors({"id": "X", "rank": 0, "kind": "c", "extra": 1}, spec)
        self.assertEqual(len(found), 4, found)
        self.assertEqual(schema.errors({"rank": True}, spec), ["$: missing 'id'", "$.rank: expected integer or null, got bool"])



class _FakeDre:
    """Stands in for DRE: three listed diplomas, one of which does not exist."""

    module_version = "test"
    sitemap = "".join(f"<loc>https://diariodarepublica.pt/dr/legislacao-consolidada/lei/{key}</loc>" for key in ("2001-1", "2002-2", "2003-3"))

    def __init__(self, broken=()):
        self.requests_made = 0
        self.broken = set(broken)

    def get_text(self, _url):
        return self.sitemap

    def consolidated_header(self, tipo, key):
        self.requests_made += 1
        if key in self.broken:
            raise DreError("Giving up on https://diariodarepublica.pt after 6 attempts: timed out")
        if key == "2002-2":
            raise DreError(f"No consolidated diploma at {tipo}/{key} (empty default record)")
        return {"ConsolidadaConteudoDetalhe": {"DiplomaFrag": {"DiplomaLegisId": "7", "Designacao": f"Lei {key}"}}}

    def consolidated_snapshot(self, _tipo, key, _as_of, _header):
        self.requests_made += 1
        return {"LegConsBase": {"List": [{"Id": key}]}}


class FetchAll(unittest.TestCase):
    def setUp(self):
        self.raw = Path(tempfile.mkdtemp(prefix="ptlaw-fetch-"))
        self.addCleanup(shutil.rmtree, self.raw, True)

    def test_a_second_run_asks_dre_for_nothing(self):
        first = _FakeDre()
        result = fetch_all(first, self.raw, AS_OF, log=quiet)
        self.assertEqual((result["downloaded"], result["failed"], result["left"]), (2, 1, 0))
        self.assertEqual(first.requests_made, 5)  # two diplomas at two requests, one at one
        headers = [json.loads(line) for line in (self.raw / "catalog" / "headers.jsonl").read_text("utf-8").splitlines()]
        self.assertEqual([h["key"] for h in headers], ["2001-1", "2003-3"])

        second = _FakeDre()
        fetch_all(second, self.raw, AS_OF, log=quiet)
        self.assertEqual(second.requests_made, 0)

    def test_failures_in_a_row_stop_the_run_and_are_retried_later(self):
        with self.assertRaisesRegex(DreError, "stopped after 2 failures in a row"):
            fetch_all(_FakeDre(broken={"2001-1", "2002-2"}), self.raw, AS_OF, max_streak=2, log=quiet)
        healthy = _FakeDre()
        self.assertEqual(fetch_all(healthy, self.raw, AS_OF, log=quiet)["downloaded"], 2)


if __name__ == "__main__":
    unittest.main()
