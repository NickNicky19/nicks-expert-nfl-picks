"""Dated audit invariants using entirely local, synthetic source records."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dec14_archive_review as audit


class HistoricalEditions(unittest.TestCase):
    def test_minute_clock_and_later_issue(self):
        self.assertLess(audit.instant("2026-10-19T00:20Z"), audit.instant("2026-10-19T00:20:02Z"))
        with self.assertRaises(ValueError):
            audit.instant("2026-10-19T00:20")

    def test_spread_retains_its_original_contract(self):
        event = dict(id="g", home="MIA", away="CIN", ours=dict(home_win=.252, lean_spread="CIN"),
                     odds=dict(spread=7, ml_home=275, ml_away=-345))
        final = dict(id="g", home="MIA", away="CIN", home_score=24, away_score=31)
        earlier = audit.game_terms(event, final)
        later = audit.game_terms(dict(event, odds=dict(event["odds"], spread=7.5)), final)
        self.assertEqual((earlier["spread"], later["spread"]), ("push", "miss"))
        self.assertEqual(earlier["game"]["odds"]["spread"], 7)
        with self.assertRaises(ValueError):
            audit.game_terms(event, dict(final, id="other"))

    def test_missing_player_and_abstention_are_distinct(self):
        key = ("g", "p", "rec")
        entry = dict(line=2.5, adj=3.3, lean="over", line_from="dk", grade="loss")
        deleted, = audit.line_changes({key:entry}, {})
        self.assertEqual(deleted["changes"], ["absent_later"])
        self.assertTrue(deleted["grade_changed"])
        passed = dict(entry, adj=2.5, lean=None, grade="none")
        change, = audit.line_changes({key:entry}, {key:passed})
        self.assertTrue(change["grade_changed"])
        self.assertEqual(change["retained"]["grade"], "none")
        lossless, = audit.line_changes({key:passed}, {})
        self.assertFalse(lossless["grade_changed"])

    def test_statistical_zero_and_unknown_preserve_identity(self):
        event = dict(id="g", home="DAL", away="GB")
        player = dict(id="p", name="Q", team="GB", game_id="g", pos="QB", opp="DAL", late=False,
                      props=[dict(key="pass_int", line=.5, lean="under", line_from="dk")])
        archive = dict(season=2026, week=6, players=[player], games=[event], saved_at="2026-10-19T00:00Z")
        def measure(entry):
            rows = audit.prop_rows(archive, "g", {"p":entry}, {}, "revision")
            return rows["g", "p", "pass_int"]["grade"]
        self.assertEqual(measure(dict(team="GB", stats=dict(gp=1, pass_int=0))), "win")
        self.assertEqual(measure(dict(team="GB", stats=dict(gp=1))), "unknown")
        self.assertEqual(measure(dict(team="DAL", stats=dict(gp=1, pass_int=0))), "unknown")

    def test_change_ledger_reconciles_every_original_state(self):
        item = {"grade": "loss", "game_id": "a"}
        bundle = dict(rows={audit.START:[item], audit.RETAINED:[]}, changes=[], games=[], source_locks={},
                      revisions=[dict(commit=audit.CROSSED)])
        with self.assertRaisesRegex(ValueError, "conserve"):
            audit.correction(bundle)
        bundle["changes"].append(dict(identity=("a","q","pass_td"), earlier=item, retained=None))
        report = audit.correction(bundle)
        self.assertEqual(report["restored_by_deltas"], {"loss": 1})
        self.assertEqual(report["venue_settlement"], "UNKNOWN")
        self.assertEqual(bundle["rows"][audit.RETAINED], [])
