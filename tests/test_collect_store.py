"""collect.store: append-only raw documents under their SHA-256. Temporary folders only."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from market_intelligence.collect.store import RawStore

META = {"url": "https://data.example.org/a.csv", "content_type": "text/csv", "collector": "demo"}
XML_LATIN = '<?xml version="1.0" encoding="ISO-8859-1"?><a>é</a>'


class RawStoreTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "raw"
        self.store = RawStore(self.root)

    def test_layout_body_and_metadata(self):
        sha = self.store.put(b"a,1\n", META, "csv")
        self.assertEqual(sha, hashlib.sha256(b"a,1\n").hexdigest())
        self.assertEqual((self.root / sha[:2] / (sha + ".csv")).read_bytes(), b"a,1\n")
        meta = json.loads((self.root / sha[:2] / (sha + ".meta.json")).read_text(encoding="utf-8"))
        self.assertEqual(meta["url"], META["url"])
        self.assertEqual((meta["size"], meta["sha256"]), (4, sha))
        self.assertEqual(self.store.get(sha), b"a,1\n")
        self.assertEqual(self.store.text(sha), "a,1\n")
        self.assertEqual(self.store.meta(sha)["collector"], "demo")
        self.assertTrue(self.store.has(sha))
        self.assertFalse(self.store.has("0" * 64))

    def test_a_json_document_does_not_collide_with_its_metadata(self):
        sha = self.store.put(b'{"a": 1}', META, "json")
        self.assertEqual(self.store.get(sha), b'{"a": 1}')
        self.assertEqual(self.store.meta(sha)["url"], META["url"])

    def test_append_only(self):
        sha = self.store.put(b"a", META, "csv")
        self.assertEqual(self.store.put(b"a", dict(META, url="https://data.example.org/b"), "txt"), sha)
        self.assertEqual(self.store.meta(sha)["url"], META["url"])
        self.assertEqual(len([p for p in self.root.rglob("*") if p.is_file()]), 2)

    def test_a_document_left_without_metadata_is_completed(self):
        sha = self.store.put(b"a", META, "csv")
        (self.root / sha[:2] / (sha + ".meta.json")).unlink()
        self.assertFalse(self.store.has(sha))
        self.assertEqual(self.store.put(b"a", META, "csv"), sha)
        self.assertTrue(self.store.has(sha))

    def test_altered_document_is_refused(self):
        sha = self.store.put(b"a", META, "csv")
        (self.root / sha[:2] / (sha + ".csv")).write_bytes(b"b")
        with self.assertRaisesRegex(ValueError, "altéré"):
            self.store.get(sha)

    def test_unknown_or_invalid_digest(self):
        for sha in ("0" * 64, "../../etc/passwd", "", None, "A" * 64):
            with self.subTest(sha), self.assertRaises(ValueError):
                self.store.get(sha)
            self.assertFalse(self.store.has(sha))

    def test_invalid_extension(self):
        for ext in ("", "../x", "a.b", "TOOLONGEXT"):
            with self.subTest(ext), self.assertRaises(ValueError):
                self.store.put(b"a", META, ext)

    def test_text_encodings(self):
        cases = (("﻿é,1".encode("utf-8"), "text/csv", "é,1"),
                 ("é".encode("latin-1"), "text/csv; charset=ISO-8859-1", "é"),
                 (XML_LATIN.encode("latin-1"), "application/xml", XML_LATIN),
                 (b"a\r\nb", "text/csv", "a\r\nb"),
                 (b"1\x81\xa6", "text/csv; charset=inconnu", "1��"))
        for body, kind, expected in cases:
            with self.subTest(body):
                sha = self.store.put(body, dict(META, content_type=kind), "txt")
                self.assertEqual(self.store.text(sha), expected)


if __name__ == "__main__":
    unittest.main()
