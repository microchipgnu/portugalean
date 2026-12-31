"""The marked sample is the published draw, its quotes are in the text, and the pairing counts a miss as a miss."""

import gzip
import importlib.util
import json
import unittest

from ptlaw import paths
from ptlaw.cli import DEFAULT_AS_OF

_SPEC = importlib.util.spec_from_file_location("measure_recall", paths.ROOT / "scripts" / "measure_recall.py")
recall = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(recall)


def reference(start, end, article=None, numero=None, status="resolved"):
    return {"start": start, "end": end, "status": status, "target_article": article, "target_numero": numero,
            "target_alinea": None, "target_sub": None}


def marked(start, end, artigo="", numero=""):
    return {"start": start, "end": end, "artigo": artigo, "numero": numero, "alinea": "", "sub": ""}


class Recall(unittest.TestCase):
    def test_sample_is_the_draw_and_quotes_are_in_the_text(self):
        with gzip.open(paths.SNAPSHOTS_DIR / DEFAULT_AS_OF / "provision.jsonl.gz", "rt", encoding="utf-8") as lines:
            texts = {row["id"]: row["text"] for row in map(json.loads, lines) if row["kind"] == "artigo" and row["status"] == "in_force"}
        sample = recall.read_sample()
        self.assertEqual([row["article"] for row in sample], recall.draw(texts))
        for row in sample:
            for citation in row["citations"]:
                self.assertEqual(texts[row["article"]][citation["start"] : citation["end"]], citation["quote"], row["article"])

    def test_the_sample_of_the_other_acts_is_in_the_order_of_its_draw(self):
        # Its articles are not in the committed snapshot: the script checks draw and text against --db.
        sample = recall.read_sample(recall.OTHERS)
        articles = [row["article"] for row in sample]
        self.assertEqual((len(set(articles)), articles), (recall.SIZE, recall.draw(articles, recall.OTHERS)))
        for row in sample:
            for citation in row["citations"]:
                self.assertEqual(citation["end"] - citation["start"], len(citation["quote"]), row["article"])

    def test_the_same_label_in_the_wrong_act_is_another_target(self):
        citation = marked(0, 10, "7") | {"act": "Decreto Legislativo Regional n.º 44/2008/A"}
        citing = "pt/declegreg/28/2011/a"
        found = reference(0, 10, "7") | {"target_instrument": citing, "target_number": "28/2011/A", "target_name": "Parque Natural da Terceira"}
        cited = found | {"target_instrument": "pt/declegreg/44/2008/a", "target_number": "44/2008/A", "target_name": "Parque Natural do Corvo"}
        self.assertEqual(recall.outcome(citation, found, citing), "other target")
        self.assertEqual(recall.outcome(citation, cited, citing), "right target")
        self.assertEqual(recall.outcome(citation | {"act": ""}, found, citing), "right target")
        self.assertEqual(recall.outcome(citation | {"act": ""}, cited, citing), "other target")
        # Lei n.º 2/2020, art. 376.º: the regime is printed inside art. 228.º of Lei n.º 83-C/2013,
        # whose own art. 3.º is about something else.
        budget = found | {"target_instrument": "pt/lei/83-c/2013", "target_number": "83-C/2013", "target_name": "Orçamento do Estado para 2014"}
        self.assertEqual(recall.outcome(citation | {"act": "regime da contribuição extraordinária sobre o setor energético"}, budget, "pt/lei/2/2020"), "other target")
        self.assertEqual(recall.outcome(citation | {"act": "Lei n.º 83-C/2013"}, budget, "pt/lei/2/2020"), "right target")

    def test_each_reference_answers_for_one_citation(self):
        # "n.os 1 do artigo 9.º e 1 e 2 do artigo 10.º", read without the second list.
        citations = [marked(0, 45, "9", "1"), marked(0, 45, "10", "1"), marked(0, 45, "10", "2")]
        pairs = recall.pair(citations, [reference(34, 45, "10"), reference(0, 19, "9", "1")])
        self.assertEqual([recall.outcome(c, r) for c, r in zip(citations, pairs)], ["right target", "other target", "missed"])

    def test_an_unresolved_reference_is_found_but_not_right(self):
        citation = marked(0, 16, "9")
        self.assertEqual(recall.outcome(citation, reference(0, 16, status="ambiguous")), "left open")
        self.assertEqual(recall.outcome(citation, recall.pair([citation], [reference(20, 30, "9")])[0]), "missed")


if __name__ == "__main__":
    unittest.main()
