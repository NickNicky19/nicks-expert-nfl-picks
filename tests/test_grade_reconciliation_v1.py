"""Offline record tests. No forecast or cache mutation."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pull"))
import archive_grading_v8 as grade


class Reconciliation(unittest.TestCase):
    def setUp(self):
        prop = dict(key="rush_rec_yd", lean="under", line=1.5, line_from="dk")
        self.board = dict(season=2026, week=16, games=[dict(id="g", home="H", away="A")],
                          players=[dict(game_id="g", id="p", team="H", opp="A", pos="RB", props=[prop])],
                          picks={"under": [dict(prop, game_id="g", player_id="p")]})
        self.stats = {"p": {"team": "H", "stats": {"gp": 1, "rush_yd": -1}}}
        self.fact = dict(team="H", opponent="A", position="RB", state="known", actual=-1,
                         observation={"rush_yd": -1, "rec_yd": 0})

    def read(self, finals=("g",)):
        return grade.grade_week(self.board, self.stats, finals,
                                supplements={(2026,16,"g","p","rush_rec_yd"): self.fact})

    def test_reopen_and_reject_changed_archive(self):
        lock, facts = grade._grade_only_revision()
        self.assertEqual(len(facts), 1407 + 129)
        self.assertEqual(len(lock), 13)
        self.assertFalse(any(k[1] == 16 and k[3] == "11588" for k in facts))
        with self.assertRaisesRegex(ValueError, "ARCHIVE_CHANGED"):
            grade.retained_supplements(16, "b"*64)

    def test_explicit_zero_negative_and_conflict(self):
        saved = copy.deepcopy((self.board,self.stats))
        result = self.read()
        self.assertEqual(result["top_under"]["picks"][0]["actual"], -1)
        self.assertEqual(result["leans"]["hit"], 1)
        self.assertEqual((self.board,self.stats), saved)
        self.stats["p"]["stats"]["rush_yd"] = 0
        result = self.read()
        self.assertEqual(result["leans"]["unresolved"], 1)
        self.assertTrue(result["adjudication"]["conflicts"])
        self.assertTrue(result["games_complete"])
        self.assertFalse(result["statistics_complete"])

    def test_unknown_dnp_no_void(self):
        self.stats.clear()
        self.assertEqual(self.read()["leans"]["unresolved"], 1)
        self.fact.update(state="dnp", actual=None, observation={"didNotPlay": True, "period": 0})
        result = self.read()["top_under"]
        self.assertEqual((result["issued"],result["dnp"],result["void"],result["unfilled"]), (1,1,0,11))
        self.stats["p"] = {"stats": {"off_snp": 1}}
        self.assertEqual(self.read()["top_under"]["dnp"], 0)

    def test_pending_and_invalid_opponent(self):
        result = self.read(())
        top = result["top_under"]
        self.assertEqual((top["issued"],top["pending_game"],top["missing_outcome"]), (1,1,0))
        self.assertEqual(top["pending_picks"][0]["rank"], 1)
        self.assertEqual(grade.combine([result,self.read()])["top_under"]["requested"],24)
        self.fact["opponent"] = "Z"
        self.assertTrue(self.read()["adjudication"]["conflicts"])

    def test_missing_player_preserves_slot(self):
        self.board["players"].clear()
        self.assertEqual(self.read()["top_under"]["missing_outcome"],1)

    def test_exact_push(self):
        for p in [self.board["players"][0]["props"][0],self.board["picks"]["under"][0]]:
            p["line"] = 1
        self.fact.update(actual=1,observation={"rush_yd":-1,"rec_yd":2})
        self.assertEqual(self.read()["top_under"]["push"], 1)
