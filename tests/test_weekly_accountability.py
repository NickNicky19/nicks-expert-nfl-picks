"""Fictional controls for the diagnostic inventory. No statistical grades."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import weekly_accountability as wa


class WeeklyFields(unittest.TestCase):
    def setUp(self):
        self.player = dict(id="1", team="A", opp="B", pos="RB", game_id="g")
        self.week = dict(season=2025, week=16, players=[self.player], games=[
            dict(id="g", home="A", away="B", completed=True, kickoff="2025-12-24T12:00Z")])
        self.archive = deepcopy(self.week)
        self.stats = dict(rec_tgt=5, rec=0, rec_yd=0, rush_yd=-2, off_snp=5, tm_off_snp=50)
        self.row = dict(player_id="1", team="A", opponent="B", position="RB", stats=self.stats)
        self.clock = dict(adapter="sleeper-week-stats-v1", season=2025, week=16, observed_at_utc="2025-12-25T12:00Z")
        self.player["st"] = dict(**self.stats, _presence=dict(
            kind="actual", version="nfl-data-presence-strict-v3", original_row=self.row,
            source_context=self.clock))

    def entry(self):
        row, = wa.audit(self.archive, self.week)
        self.assertEqual(len(row["cells"]), 12)
        return row

    def test_opportunities(self):
        cells = self.entry()["cells"]
        self.assertEqual(cells["rec"], "zero_with_action")
        self.assertEqual(cells["rush_yd"], "negative_action_unknown")
        self.assertEqual(cells["rush_rec_yd"], "negative_action_unknown")
        self.assertEqual(cells["anytime_td"], "event_unknown")
        self.assertEqual(cells["fpts"], "chart_unsupported")
        self.assertEqual(wa.describe("rec_yd", dict(rec_tgt=0, rec_yd=19)), "positive_no_action")
        self.assertEqual(wa.describe("rush_rec_yd", dict(rush_yd=0)), "missing_component")
        self.assertEqual(wa.describe("rec", dict(rec_tgt=5, rec=False)), "missing_component")
        self.assertEqual(wa.describe("anytime_td", dict(rec_td=0, rush_td=0)), "event_no")

    def test_absent_is_unknown(self):
        self.week["players"].clear()
        self.assertEqual(self.entry()["state"], "missing_player")
        self.week["games"][0]["completed"] = False
        self.assertEqual(self.entry()["state"], "final_unverified")

    def test_identity_hold(self):
        self.row["team"] = "B"
        self.assertEqual(self.entry()["state"], "source_hold")
        self.week["players"].append(self.player)
        self.assertEqual(self.entry()["state"], "identity_hold")

    def test_clocks_and_values(self):
        self.player["st"]["rec"] = 3
        self.assertEqual(self.entry()["state"], "component_hold")
        self.clock["observed_at_utc"] = "2025-12-24T12:00Z"
        self.assertEqual(self.entry()["state"], "clock_hold")
        self.clock["week"] = 17
        self.assertEqual(self.entry()["state"], "source_hold")

    def test_sparse_and_missing_snaps(self):
        self.stats["off_snp"] = self.player["st"]["off_snp"] = 0
        self.assertEqual(self.entry()["state"], "offense_unverified")
        del self.player["st"]["_presence"]
        self.assertEqual(self.entry()["state"], "unbound_or_legacy")

    def test_duplicate_field(self):
        with self.assertRaises(ValueError):
            wa.unique([("a", 1), ("a", 2)])

    def test_conflicting_teams_clock_and_adapter(self):
        self.archive["players"][0].update(team="B", opp="A")
        self.assertEqual(self.entry()["state"], "identity_hold")
        self.archive["players"][0].update(team="A", opp="B")
        self.week["games"][0]["kickoff"] = "2025-12-24T12:01Z"
        self.assertEqual(self.entry()["state"], "clock_hold")
        self.clock["adapter"] = "unknown"
        self.assertEqual(self.entry()["state"], "source_hold")

    def test_opportunity_and_future_holds(self):
        self.stats["rec"] = self.player["st"]["rec"] = 6
        self.assertEqual(self.entry()["state"], "opportunity_hold")
        self.clock["observed_at_utc"] = "2099-12-24T13:00Z"
        self.assertEqual(self.entry()["state"], "clock_hold")
