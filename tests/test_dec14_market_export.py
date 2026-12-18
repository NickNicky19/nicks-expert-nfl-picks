"""Boundary, source and readback checks for the Website market exchange."""
from hashlib import sha256
import gzip
import json
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dec14_market_export as market


def board():
    return {
        "season": 2026, "week": 14, "generated_at": "2026-12-14T19:14:00-06:00",
        "games": [{"id": "1", "kickoff": "2026-12-15T01:15Z", "state": "pre",
                   "odds": {"ml_home": -105, "ml_away": 110, "spread": 0,
                            "total": 44.5, "spread_home_price": -112, "price_unit": "AMERICAN"}}],
        "players": [{"id": "2", "game_id": "1", "props": [
            {"key": "pass_int", "proj": 0, "adj": 0, "line": .5, "line_from": "dk",
             "dk_open": 1.5, "dk_quote": {"close": .5, "price_unit": "AMERICAN", "over": -110},
             "sleeper": {"line": 1.5, "over": 2.1, "under": 1.3}},
            {"key": "pass_cmp", "proj": None, "adj": 23, "line_from": "ours", "line": 22.5},
            {"key": "rec", "line": 0, "line_from": "sleeper"}]}],
        "picks": {"under": [{"id": "2", "line": .5}]},
    }


REV = dict(revision="a" * 40, lane="board", commit_utc="2026-12-15T01:14:59Z", git_blob="b"*40)


class ExchangeTests(unittest.TestCase):
    def test_distinct_thresholds_and_units(self):
        edition = market.extract(REV, market.encode(board()))
        props = edition["players"][0]["props"]
        self.assertEqual((props[0]["proj"], props[0]["adj"]), (0, 0))
        dk, sleeper = props[0]["offers"]
        self.assertEqual((dk["threshold"], dk["opening_threshold"], dk["over"], dk["price_unit"]),
                         (.5, 1.5, -110, "AMERICAN"))
        self.assertFalse(dk["under_price_present"])
        self.assertEqual((sleeper["threshold"], sleeper["over"], sleeper["price_unit"]),
                         (1.5, 2.1, "payout_multiplier"))
        self.assertEqual(props[1]["offers"], [])
        self.assertEqual((props[2]["offers"][0]["threshold"], props[2]["offers"][0]["over"]), (0, None))
        spread, total, ml = edition["games"][0]["offers"]
        self.assertEqual((spread["threshold"], spread["prices"]), (0, {"home": -112, "away": None}))
        self.assertEqual(total["price_present"], {"over": False, "under": False})
        self.assertIsNone(ml["threshold"])
        self.assertEqual(edition["picks"], board()["picks"])

    def test_lookahead_not_classified_as_pregame(self):
        self.assertTrue(market.extract(REV, market.encode(board()))["games"][0]["pre_by_board_clock"])
        for clock in ("2026-12-14T19:15-06:00", "2026-12-15T01:15:02Z", "2026-12-15T01:13:00Z"):
            rev = dict(REV, commit_utc=clock)
            self.assertFalse(market.extract(rev, market.encode(board()))["games"][0]["pre_by_board_clock"])
        doc = board()
        doc["games"][0]["state"] = "in"
        self.assertFalse(market.extract(REV, market.encode(doc))["games"][0]["pre_by_board_clock"])

    def test_absent_game_metadata_and_no_duplicate_rows(self):
        doc = board()
        del doc["games"]
        edition = market.extract(dict(REV, lane="archive"), market.encode(doc))
        self.assertEqual(market.tally(edition)["no_game_metadata"], 3)
        doc["players"].append(doc["players"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            market.extract(dict(REV, lane="archive"), market.encode(doc))

    def test_source_mismatch_is_not_a_price(self):
        doc = board()
        doc["players"][0]["props"][0]["dk_quote"]["close"] = 1.5
        with self.assertRaisesRegex(ValueError, "mismatch"):
            market.extract(REV, market.encode(doc))

    def test_new_prices_are_independent_from_issue(self):
        doc = board()
        fresh = {"dk_game": {"1": {"spread": 3.5}}, "dk_player": {}, "sleeper_player": {}}
        body = market.encode({"schema_version": "website-issued-edition-v1", "observations": fresh,
                              "market_readback_completed_at": "2026-12-15T01:15:30Z"})
        packed = gzip.compress(body, mtime=0)
        digest = sha256(packed).hexdigest()
        doc["issued_edition"] = {
            "path": "issued-editions-v1/2026/w14/" + digest + ".json.gz",
            "sha256": digest, "bytes": len(packed), "raw_sha256": sha256(body).hexdigest(), "raw_bytes": len(body)}
        with patch.object(market, "git", return_value=packed):
            edition = market.extract(REV, market.encode(doc))
        self.assertEqual(edition["refresh"]["observations"], fresh)
        self.assertEqual(edition["games"][0]["odds"]["spread"], 0)
        with patch.object(market, "git", return_value=packed + b"!"):
            with self.assertRaisesRegex(ValueError, "Wrong market"):
                market.extract(REV, market.encode(doc))

    def test_no_silent_index_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "revisions.ndjson").write_bytes(market.encode(REV))
            index = root / "index.csv"
            index.write_text("sha,commit_utc\n" + REV["revision"] + ",2026-12-14T19:14:59-06:00\n")
            self.assertEqual(market.check_revision_index(root, index)["original_index"], 1)
            with index.open("a") as stream:
                stream.write("another_sha,2026-12-15T01:14:59Z\n")
            with self.assertRaisesRegex(ValueError, "revision"):
                market.check_revision_index(root, index)

    def test_readback_and_immutable_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "published"
            with patch.object(market, "revisions", return_value=[REV]), \
                    patch.object(market, "read_blob", return_value=market.encode(board())), \
                    patch.object(market, "git", return_value=REV["revision"].encode()):
                market.export(out, "main")
                self.assertEqual(market.verify(out)["counts"]["board"]["player_observations"], 3)
                with self.assertRaises(FileExistsError):
                    market.export(out, "main")
            (out / "revisions.ndjson").write_text("[]")
            with self.assertRaisesRegex(ValueError, "digest"):
                market.verify(out)


if __name__ == "__main__":
    unittest.main()
