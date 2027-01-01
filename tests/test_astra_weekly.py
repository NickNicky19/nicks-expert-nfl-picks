"""No network or current results. Test append-only comparisons in scratch."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import astra_weekly as ledger
from astra_catalog import pack


class AstraHistory(unittest.TestCase):
    def test_unsupported_and_missing(self):
        self.assertEqual(ledger.group(["hit", "pending"]), "incomplete")
        self.assertEqual(ledger.group(["miss", "unknown"]), "known-miss-incomplete")
        self.assertEqual(ledger.group(["hit", "void"]), "void")
        with self.assertRaises(ValueError):
            pack(Path("unused"), [{"season": 2026, "week": 17}])

    def test_corrected_zero_and_tamper(self):
        origin = dict(season=2099, week=1)
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            d = root / "2099/w01"
            key = json.dumps(["g", "p", "rec", "dk", 0.5, "under"])
            raw = ledger.encode(dict(schema="astra-weekly-v1", origin=origin,
                lists=[{"all": [{"id": key}]}], requests=[], players=[],
                computed="fixture", cutoff="fixture", board_sha256="fixture"))
            ledger.save(d / "issue.json", raw)
            ledger.save(d / "issue.sha256", ledger.sha(raw).encode())
            with self.assertRaises(FileExistsError):
                ledger.save(d / "issue.json", raw)
            with self.assertRaises(ValueError):
                ledger.revise(d, {key: [None, "hit"]}, {})
            for value, status, expected in [(0, "hit", "appended"), (0, "hit", "unchanged"), (1, "miss", "appended")]:
                self.assertEqual(ledger.revise(d, {key: [value, status]}, {}), expected)
            versions = pack(root, [origin])["weeks"][0]["versions"]
            self.assertEqual([x["values"][key][0] for x in versions], [0, 1])
            (d / "000001-grade.json.sha256").write_text("incorrect")
            with self.assertRaises(ValueError):
                pack(root, [origin])
