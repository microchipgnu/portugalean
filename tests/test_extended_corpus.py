"""Tests for the source-backed coverage overlay, without the release archive."""

import tempfile
import unittest
from pathlib import Path

from scripts.check_extended_corpus import select_rows, verify_archive


class ExtendedCorpusTests(unittest.TestCase):
    def test_selects_exact_ids_and_preserves_original_rows(self):
        target = '{"instrument_id": "pt/lei/150/1999", "text": "n.º 2, alínea a)"}\n'.encode()
        other = b'{"instrument_id":"pt/lei/150/19990","text":"wrong document"}\n'
        self.assertEqual(list(select_rows([other, target], "instrument_id", frozenset({"pt/lei/150/1999"}))), [target])

    def test_amendment_membership_uses_the_provision_owner(self):
        selected = frozenset({"pt/dec-lei/18/2008"})
        target = b'{"provision_id":"pt/dec-lei/18/2008#b1/art-1","amending_title":"another act"}\n'
        other = b'{"provision_id":"pt/dec-lei/4/2015#b1/art-1","amending_title":"Decreto-Lei 18/2008"}\n'
        self.assertEqual(list(select_rows([target, other], "provision_id", selected)), [target])

    def test_rejects_an_archive_without_the_pinned_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "snapshot.tar"
            archive.write_bytes(b"not the published archive")
            with self.assertRaisesRegex(ValueError, "archive checksum"):
                verify_archive(archive)
