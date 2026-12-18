"""No network, current dates, hidden source bodies or workflow needed."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dec14_frozen as frozen


class FrozenCases(unittest.TestCase):
    def test_count_conservation_and_unknowns(self):
        tally = frozen.partition(["hit", "miss", "pending_game", "unknown", "push", "dnp"], 12)
        self.assertEqual((tally["requested"], tally["issued"], tally["unfilled"]), (12, 6, 6))
        self.assertEqual((tally["decided"], tally["rate"], tally["verified_venue_voids"]), (2, .5, 0))
        self.assertEqual(sum(tally[k] for k in frozen.STATES), tally["issued"])
        with self.assertRaises(ValueError):
            frozen.partition(["unknown", "miss"], 1)
        with self.assertRaises(ValueError):
            frozen.partition(["void"])

    def test_frozen_line_is_not_a_later_line(self):
        old = ("known", 30)
        self.assertEqual(frozen.side_result("under", 29.5, old), "miss")
        self.assertEqual(frozen.side_result("under", 30.5, old), "hit")
        self.assertEqual(frozen.side_result("under", 30, old), "push")
        for state in ("pending_game", "dnp", "unknown"):
            self.assertEqual(frozen.side_result("under", 29.5, (state, None)), state)

    def test_adjudication_preserves_native_and_pending(self):
        zero = dict(participation="played", state="known", actual=0)
        self.assertEqual(frozen.overlay(("unknown", None), zero), ("known", 0))
        for prior in [("pending_game", None), ("known", 1), ("dnp", None)]:
            with self.assertRaises(ValueError):
                frozen.overlay(prior, zero)
        with self.assertRaises(ValueError):
            frozen.overlay(("unknown", None), dict(zero, participation="unknown"))
        with self.assertRaises(ValueError):
            frozen.overlay(("unknown", None), dict(zero, actual=False))

    def test_ordinary_paired_masks_and_fixed_order(self):
        def point(pid, prediction):
            return dict(game_id="g", player_id=pid, category="pass_att",
                        base_source="provider_projection", point=prediction)

        def pick(pid, prediction):
            return dict(game_id="g", player_id=pid, key="pass_att", direction="under",
                        line=29.5, line_from="dk", adj=prediction)

        arm = dict(alpha=1, method_id="fixture",
                   points=[point("A", 20), point("B", 18), point("C", 29.5), point("D", 33)],
                   ranking=dict(picks=dict(under=[pick("A", 20), pick("B", 18)], over=[])))
        refs = {frozen.key(p): dict(reference_index=i, name=p["player_id"], line=29.5,
                                    line_from="ours" if i == 3 else "dk")
                for i, p in enumerate(arm["points"])}
        outcomes = dict(zip(refs, [("pending_game", None), ("known", 31), ("known", 28), ("known", 0)]))
        result, cases = frozen.evaluate(arm, refs, outcomes)
        self.assertEqual(result["ordinary"]["opportunities"], 3)
        self.assertEqual(result["strict"]["abstained"], 1)
        self.assertNotIn("ordinary", cases[-1])
        self.assertEqual([r["player_id"] for r in result["lists"]["under"]["rows"]], ["A", "B"])
        self.assertEqual(result["lists"]["first_six"]["ticket"], "NO_TICKET")
        self.assertEqual(result["lists"]["under"]["counts"]["unfilled"], 10)
        self.assertEqual(result["lists"]["under"]["counts"]["pending_game"], 1)

    def test_ml_no_quote_and_updated_spread(self):
        game = dict(id="1", home="MIA", away="CIN", kickoff="2026-12-10T05:00Z",
                    ours_late=False, odds=dict(spread=7, total=55, ml_home=120, ml_away=None),
                    ours=dict(home_win=.4, lean_spread="CIN", lean_total="over"))
        final = dict(game, completed=True, state="post", home_score=24, away_score=31)
        record = frozen.game_record(game, final)
        self.assertEqual((record["spread"], record["total"], record["outright"]), ("push", "push", "hit"))
        self.assertIsNone(record["hypothetical_ml"])
        self.assertIsNone(record["no_vig_home"])
        with self.assertRaises(ValueError):
            frozen.game_record(game, dict(final, kickoff="2026-12-10T05:01Z"))
        updated = dict(game, odds=dict(game["odds"], spread=7.5, ml_away=-110))
        later = frozen.game_record(updated, final)
        self.assertEqual(later["spread"], "miss")
        self.assertAlmostEqual(later["hypothetical_ml"]["result"], 100/110)
        self.assertEqual(frozen.game_record(updated, dict(final, state="pre", completed=False))["spread"],
                         "pending_game")

    def test_lab_export_does_not_fill_missing_or_pre_game_values(self):
        game = dict(id="1", home="A", away="B", kickoff="2026-12-11T01:15Z", completed=True,
                    state="post", home_score=24, away_score=31, detail="Final")
        person = dict(game_id="1", team="A", opp="B", pos="QB", name="Player", id="7", home=True)
        board = dict(players=[person], games=[game], season=2026, week=14)
        source = dict(week=14, season=2026, adapter="sleeper-week-stats-v1",
                      observed_at_utc="2026-12-14T05:00Z")
        row = dict(player_id="7", team="A", opponent="B", position="QB", stats=dict(gp=1, pass_int=0))
        meta = dict(version=frozen.w.scoring.PRESENCE_VERSION, kind="actual", original_row=row,
                    source_context=source)
        stats = {"7": dict(team="A", opp="B", pos="QB", stats=dict(row["stats"], _presence=meta))}

        def export():
            return frozen.game_export("fixture", {}, board, {"1": game}, stats, {"1"},
                                      "2026-12-14T06:00Z")

        self.assertEqual(export()["players"][0]["st"], {"gp": 1, "pass_int": 0})
        row["player_id"] = "8"
        self.assertFalse(export()["players"])
        row["player_id"] = "7"
        for clock in ["2026-12-11T01:15Z", "2026-12-14T06:00:01Z"]:
            source["observed_at_utc"] = clock
            self.assertEqual(export()["excluded"], {"source_time_unsupported": 1})


if __name__ == "__main__":
    unittest.main()
