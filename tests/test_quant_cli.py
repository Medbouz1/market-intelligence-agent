"""``python -m market_intelligence.quant``: the block of an archived edition, for inspection. Fictitious data."""
import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from market_intelligence import config, quant
from market_intelligence.quant import __main__ as cli

from tests.test_quant_block import FEW, full_world


class Stores:
    """Stands in for ``collect.store``: remembers the folder it was opened on."""

    def __init__(self):
        self.module, self.roots = types.ModuleType("market_intelligence.collect.store"), []
        self.module.RawStore = lambda root: self.roots.append(Path(root)) or object()


class TestCli(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.world, self.stores = full_world(FEW), Stores()
        self.paths = {}
        for name, data in (("bundle", self.world.bundle()), ("snapshot", self.world.snapshot())):
            self.paths[name] = Path(self.folder.name) / (name + ".json")
            self.paths[name].write_text(json.dumps(data), encoding="utf-8")

    def run_cli(self, *extra, store=True, **replaced):
        paths = self.paths | replaced
        series = types.ModuleType("market_intelligence.series")
        series.load_ohlcv, series.load_panel = self.world.load_ohlcv, self.world.load_panel
        modules = {"market_intelligence.series": series,
                   "market_intelligence.collect": types.ModuleType("market_intelligence.collect") if store else None,
                   "market_intelligence.collect.store": self.stores.module if store else None}
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(sys.modules, modules), mock.patch.dict(os.environ), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            os.environ.pop(config.ENV_VAR, None)
            code = cli.main(["--bundle", str(paths["bundle"]), "--snapshot", str(paths["snapshot"]),
                             "--raw", str(Path(self.folder.name) / "raw"), *extra])
        return code, out.getvalue(), err.getvalue()

    def test_prints_the_block_as_json(self):
        code, out, err = self.run_cli()
        self.assertEqual((code, err), (0, ""))
        expected, _sources = quant.compute(self.world.bundle(), self.world.snapshot(), self.world.cfg,
                                           **(self.world.options() | {"members": None}))
        self.assertEqual(json.loads(out), expected)
        self.assertEqual(self.stores.roots, [Path(self.folder.name) / "raw"])

    def test_the_files_are_not_modified(self):
        before = {name: path.read_bytes() for name, path in self.paths.items()}
        self.run_cli()
        self.assertEqual({name: path.read_bytes() for name, path in self.paths.items()}, before)

    def test_one_sub_block(self):
        out = json.loads(self.run_cli("--only", "volatility")[1])
        self.assertEqual(set(out), {"volatility", "meta"})

    def test_the_local_history_is_read_when_given(self):
        folder = Path(self.folder.name) / "history"
        folder.mkdir()
        (folder / "UST_2Y.csv").write_text("date,close,unit,data_type\n2028-12-29,9.99,%,yield_curve\n", encoding="utf-8")
        out = json.loads(self.run_cli("--history-dir", str(folder))[1])
        row = next(r for r in out["horizons"] if r["instrument"] == "UST 2Y")
        self.assertEqual(row["refs"].get("1y"), None)
        self.assertNotEqual(out["horizons"], json.loads(self.run_cli()[1])["horizons"])

    def test_errors_are_french_and_exit_1(self):
        missing = Path(self.folder.name) / "absent.json"
        broken = Path(self.folder.name) / "broken.json"
        broken.write_text("{", encoding="utf-8")
        for path, word in ((missing, "introuvable"), (broken, "illisible")):
            code, out, err = self.run_cli(bundle=path)
            self.assertEqual((code, out), (1, ""))
            self.assertIn(word, err)

    def test_without_the_raw_store(self):
        code, _out, err = self.run_cli(store=False)
        self.assertEqual(code, 1)
        self.assertIn("magasin brut", err)

    def test_a_console_that_cannot_encode_still_prints(self):
        self.assertEqual(cli.printable({"a": "−1 é"}, "ascii"), json.dumps({"a": "−1 é"}, indent=1))
        self.assertIn("−1 é", cli.printable({"a": "−1 é"}, "utf-8"))


if __name__ == "__main__":
    unittest.main()
