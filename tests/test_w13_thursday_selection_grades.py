import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import w13_thursday_selection_grades as original


class ThursdayFrozenLists(unittest.TestCase):
    def setUp(self):
        self.game = dict(id="game", home="DEN", away="KC", state="pre", completed=False,
                         kickoff="2026-12-06T18:00Z")
        players = [dict(game_id="game", id=str(i), name=str(i), team="DEN", opp="KC", pos="WR") for i in range(12)]
        self.board = dict(season=2026, week=13, players=players, games=[self.game])
        self.latest = deepcopy(self.board)
        self.now = original.weekly.instant("2026-12-07T00:00Z")
        self.ranking = dict(season=2026, week=13, display_board_sha256=original.BOARD, picks={
            side: [dict(direction=side, line=2, line_from="dk", key="rec", game_id="game", player_id=p["id"])
                   for p in players] for side in ("over", "under")})

    def entry(self, pid, stats, **extra):
        metadata = dict(version=original.weekly.scoring.PRESENCE_VERSION, kind="actual",
                        source_context=dict(season=2026, week=13, adapter="sleeper-week-stats-v1",
                                            observed_at_utc="2026-12-06T23:55Z"),
                        original_row=dict(player_id=pid, team="DEN", opponent="KC", position="WR", stats=stats.copy()))
        return dict(team="DEN", opp="KC", pos="WR", stats=dict(stats, _presence=metadata), **extra)

    def evaluate(self, stats):
        return original.grade_lists(self.ranking, self.board, self.latest, stats, self.now)

    def test_game_must_be_final_before_clock_and_identity_must_match(self):
        stats = {"0": self.entry("0", dict(gp=1, rec=0))}
        self.assertEqual(self.evaluate(stats)["lists"]["under"][0]["result"], "pending_game")
        self.latest["games"][0].update(state="post", completed=True, kickoff="2026-12-08T00:00Z")
        self.assertEqual(self.evaluate(stats)["lists"]["under"][0]["result"], "pending_game")
        self.latest["games"][0].update(away="PHI")
        self.assertEqual(self.evaluate(stats)["lists"]["under"][0]["result"], "conflicting_game_identity")

    def test_original_prefix_keeps_zero_unknown_push_dnp_and_loss(self):
        self.latest["games"][0].update(completed=True, state="post")
        stats = {str(i): self.entry(str(i), values) for i, values in enumerate([
            dict(gp=1, rec=0), dict(gp=1), dict(gp=1, rec=2), dict(gp=1, rec=3)])}
        stats["4"] = self.entry("4", {}, participation_status="dnp", participation_source="test")
        stats["5"] = self.entry("other", dict(gp=1, rec=0))
        result = self.evaluate(stats)
        legs = result["first_six"]["legs"]
        self.assertEqual([r["result"] for r in legs], ["hit", "unresolved", "push", "miss", "dnp", "unresolved"])
        self.assertEqual([r["player_id"] for r in legs], [str(i) for i in range(6)])
        self.assertEqual(legs, result["lists"]["under"][:6])
        self.assertEqual(result["first_six"]["statistical_ticket"], "FAILED")
        self.assertTrue(all(r["venue_settlement"] == "UNVERIFIED" for r in legs))

    def test_wrong_role_adapter_or_observation_time_cannot_settle(self):
        self.latest["games"][0].update(completed=True, state="post")
        for mutate in (lambda e: e.update(pos="QB"),
                       lambda e: e["stats"]["_presence"]["source_context"].update(adapter="other"),
                       lambda e: e["stats"]["_presence"]["source_context"].update(observed_at_utc="2026-12-06T17:00Z")):
            entry = self.entry("0", dict(gp=1, rec=0))
            mutate(entry)
            self.assertEqual(self.evaluate({"0": entry})["lists"]["under"][0]["result"], "unresolved")

    def test_wrong_board_and_week_rejected(self):
        self.ranking["display_board_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "RANKING_BOARD"):
            self.evaluate({})
        self.ranking["week"] = 12
        with self.assertRaisesRegex(ValueError, "PERIOD"):
            self.evaluate({})
