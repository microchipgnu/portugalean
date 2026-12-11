"""The Lean generator: keys, and (when `lake` is installed) the kernel itself."""

import re
import shutil
import subprocess
import unittest

from ptlaw import paths
from ptlaw.analysis.pipeline import extract_and_resolve
from ptlaw.verification.leangen import BOUND, decode, encode, generate, namespace, provision_key
from tests.support import Workspace, quiet


def code(key: tuple[int, ...]) -> int:
    """The same radix code as `PtLaw.Key.code` in Basic.lean."""
    total = 0
    for part in key:
        total = total * BOUND + part
    return total


class Keys(unittest.TestCase):
    def test_encode(self):
        self.assertEqual(encode(1, "1691", "1", "e"), (1, 1691, 0, 1, 5, 0, 0))
        self.assertEqual(encode(1, "10-A", "6"), (1, 10, 1, 6, 0, 0, 0))
        self.assertEqual(encode(1, "68-A", "1", "b", "iii", "subalinea"), (1, 68, 1, 1, 2, 3, 0))
        self.assertEqual(encode(1, "9", None, "a", "27", "item")[5], 1027)
        # Decreto-Lei n.º 377/80, "Artigo único", n.º 2
        self.assertEqual(encode(0, "unico", "2"), (0, 0, 0, 2, 0, 0, 0))
        self.assertEqual(decode(encode(0, "unico", "2")), "b0/art-unico/n-2")
        with self.assertRaises(ValueError):
            encode(1, "único")

    def test_ids_round_trip_and_keys_are_unique(self):
        with Workspace() as ws:
            conn = ws.db()
            ids = [row[0] for row in conn.execute("SELECT id FROM provision WHERE provenance = 'derived:text' OR kind = 'artigo'")]
            conn.close()
        keys = {}
        for provision_id in ids:
            key = provision_key(provision_id)
            self.assertIsNotNone(key, provision_id)
            self.assertEqual(decode(key), provision_id.split("#", 1)[1])
            keys.setdefault((provision_id.split("#")[0], code(key)), []).append(provision_id)
        self.assertEqual([group for group in keys.values() if len(group) > 1], [])
        self.assertGreater(len(ids), 100)

    def test_module_names(self):
        self.assertEqual(namespace("cc", "pt/dec-lei/47344/1966"), "Cc")  # the committed data keeps its names
        self.assertEqual(namespace("decreto-lei/2018-115645918", "pt/dec-lei/32/2018"), "Dec_lei_32_2018")
        self.assertEqual(namespace("lei/2008-34455475", "pt/lei/12-a/2008"), "Lei_12_a_2008")
        self.assertEqual(namespace("decreto-legislativo-regional/2020-1", "pt/declegreg/1-a/2020/m"), "Declegreg_1_a_2020_m")

    def test_containers_have_no_key(self):
        self.assertIsNone(provision_key("pt/lei/7/2009#frag-123"))

    def test_code_orders_units_under_their_article(self):
        article, numero, alinea, following = encode(1, "5"), encode(1, "5", "1"), encode(1, "5", "1", "a"), encode(1, "5-A")
        self.assertLess(code(article), code(numero))
        self.assertLess(code(numero), code(alinea))
        self.assertLess(code(alinea), code(following))


@unittest.skipUnless(shutil.which("lake"), "Lean (lake) is not installed")
class Kernel(unittest.TestCase):
    """Builds the fixture's Lean project: about ten seconds."""

    @classmethod
    def setUpClass(cls):
        cls.ws = Workspace().__enter__()
        cls.addClassCleanup(cls.ws.__exit__)
        extract_and_resolve(log=quiet)
        cls.manifest = generate(log=quiet)

    def build(self) -> subprocess.CompletedProcess:
        return subprocess.run(["lake", "build"], cwd=self.ws.root, capture_output=True, text=True)

    def test_generated_theorems_are_accepted_and_false_ones_rejected(self):
        source = (paths.LEAN_DIR / "Data" / "Cc.lean").read_text(encoding="utf-8")
        self.assertIn("theorem repealed_179b0e8a3d", source)
        self.assertNotIn("sorry", source)
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout[-2000:] + result.stderr[-2000:])

        # Claim that the citation of the repealed n.º 3 of artigo 2192.º is fine.
        tampered, count = re.subn(r"\(0x179b0e8a3d, some \.revoked\),?\n", "", source)
        self.assertEqual(count, 1)
        (paths.LEAN_DIR / "Data" / "Cc.lean").write_text(tampered, encoding="utf-8")
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stdout + result.stderr, r"(?s)exceptions tree refs = expected\s+is false")

        # Claim that the repealed número is in force.
        tampered = source.replace("⟨⟨1, 2192, 0, 3, 0, 0, 0⟩, .revoked", "⟨⟨1, 2192, 0, 3, 0, 0, 0⟩, .live", 1)
        self.assertNotEqual(tampered, source)
        (paths.LEAN_DIR / "Data" / "Cc.lean").write_text(tampered, encoding="utf-8")
        self.assertNotEqual(self.build().returncode, 0)


if __name__ == "__main__":
    unittest.main()
