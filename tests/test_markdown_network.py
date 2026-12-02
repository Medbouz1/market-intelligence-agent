"""Titles that come from the network stay text in the delivered Markdown."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from market_intelligence.config import load_config
from market_intelligence.engine import build_report
from market_intelligence.markdown import render_markdown

EXAMPLES = Path(__file__).parent.parent / "examples"
HOSTILE = "![x](https://a.example/p.png) <b>gras</b> [lien](https://b.example) **fort** `code` \\[double](https://c.example)"
ACTIVE = ("![x](", "<b>", "</b>", "[lien](", "**fort**", "`code`", "[double](")


class NetworkTitleTest(unittest.TestCase):
    def rendered(self, name, change):
        with mock.patch.dict(os.environ):
            os.environ.pop("MI_CONFIG", None)
            cfg = load_config()
        snapshot = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
        change(snapshot)
        return render_markdown(build_report(snapshot, cfg), cfg)

    def assert_inert(self, md):
        self.assertIn("\\[lien\\](https://b.example)", md)
        for mark in ACTIVE:
            self.assertNotIn(mark, md)

    def test_the_title_of_a_headline_is_escaped(self):
        self.assert_inert(self.rendered("demo_snapshot_v6.json", lambda s: s["headlines"][0].update(title=HOSTILE)))

    def test_the_title_of_a_page_is_escaped(self):
        self.assert_inert(self.rendered("demo_snapshot_v5.json", lambda s: s["sources"][0].update(
            title=s["sources"][0]["title"].partition(" - ")[0] + " - " + HOSTILE)))


if __name__ == "__main__":
    unittest.main()
