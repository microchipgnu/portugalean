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
