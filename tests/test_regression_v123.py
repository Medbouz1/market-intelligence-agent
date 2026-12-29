"""Snapshots 0.1, 0.2 and 0.3 are validated, analysed and rendered exactly as before schema 0.4.

Fingerprints of the JSON report, of the Markdown edition and of the PDF texts (Helvetica, so that they do
not depend on the fonts of the machine), taken on the code that preceded schema 0.4. A change here is a
change of behaviour for editions already produced: it must be wanted, documented and reviewed.
29/12/2026: TTF, aluminium, wheat and MOVE join the extended universe; the 0.3 editions list them as not collected.
"""
import copy
import hashlib
import json
import os
import unittest
from unittest import mock

from market_intelligence import config
from market_intelligence.config import reset_cache
from market_intelligence.engine import build_report, validate
from market_intelligence.fonts import register_fonts
from market_intelligence.markdown import render_markdown
from market_intelligence.pdf import build_story
from market_intelligence.view import build_view

from tests.helpers import DEMO, DEMO_V3, DEMO_V3_FULL, strip_v02
from tests.test_pdf import _drawn, _texts

_ENV = mock.patch.dict(os.environ)
CASES = {"0.1": strip_v02(DEMO), "0.2": DEMO, "0.3": DEMO_V3, "0.3 complete": DEMO_V3_FULL}
EXPECTED = {
    "0.1": {"warnings": "e3b0c44298fc1c14", "json": "1995ee5d709f16a9",
            "markdown": "f5db656c198305aa", "pdf": "dc8eb58dfbd4fd36"},
    "0.2": {"warnings": "e3b0c44298fc1c14", "json": "ea0ba1380cf635fe",
            "markdown": "6941e12b4db9a147", "pdf": "b3223a3be582e8dc"},
    "0.3": {"warnings": "e3b0c44298fc1c14", "json": "c4bd1fe0f8c7758a",
            "markdown": "6ab1eb68d5b1a014", "pdf": "1b3162effa8efb84"},
    "0.3 complete": {"warnings": "679bed2d47c9fc4f", "json": "16a3e0bfb1127da1",
                     "markdown": "be0dbbd1c76d8042", "pdf": "12e2eb8b24637a9b"},
}


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def fingerprint(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def outputs(snapshot):
    """Fingerprints of the warnings, the JSON report, the Markdown edition and the PDF texts of a snapshot."""
    report = build_report(copy.deepcopy(snapshot))
    report.update(generated_at="2026-12-01T08:27:10+01:00", code_version="0.1.0")
    story = build_story(build_view(report), register_fonts(candidates=[]))
    return {"warnings": fingerprint("\n".join(validate(copy.deepcopy(snapshot)))),
            "json": fingerprint(json.dumps(report, ensure_ascii=False, indent=2)),
            "markdown": fingerprint(render_markdown(report)),
            "pdf": fingerprint("\n".join(_texts(story) + _drawn(story)))}


class TestUnchanged(unittest.TestCase):
    def test_outputs_of_older_editions(self):
        for name, snapshot in CASES.items():
            with self.subTest(version=name):
                self.assertEqual(outputs(snapshot), EXPECTED[name])


if __name__ == "__main__":
    unittest.main()
