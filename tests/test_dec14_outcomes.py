"""Statistical adjudication tests, no live source operations or forecast writes."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dec14_outcomes as o


class TestSupplement(unittest.TestCase):
    def test_component_admission_and_no_sparse_zeros(self):
        for missing in ("", "-", None, False, 0, "nan", "0.2", "-1"):
            with self.assertRaises(ValueError):
                o.literal_fields("pass_int", {}, {"passing_interceptions": missing}, 0)
        self.assertEqual(o.literal_fields("pass_int", {}, {"passing_interceptions": "0"}, 0)[0], 0)
        self.assertEqual(o.literal_fields("rush_yd", {}, {"rushingYards": "-5"}, 1)[0], -5)
        with self.assertRaises(ValueError):
            o.literal_fields("pass_int", {}, {"def_interceptions": "1"}, 0)
        self.assertIsNone(o.value("anytime_td", {"rush_td": 0}))
        self.assertEqual(o.value("anytime_td", {"rush_td": 2}), 1)
        self.assertEqual(o.value("anytime_td", {"rush_td": 0, "rec_td": 0}), 0)

    def test_composite_requires_every_field_and_compatible_native(self):
        native = {"rush_yd": 26}
        raw = {"rushing_yards": "26", "receiving_yards": "0"}
        self.assertEqual(o.literal_fields("rush_rec_yd", native, raw, 0)[0], 26)
        with self.assertRaisesRegex(ValueError, "CONFLICT"):
            o.literal_fields("rush_rec_yd", native, dict(raw, rushing_yards="27"), 0)
        with self.assertRaisesRegex(ValueError, "MISSING_LITERAL"):
            o.literal_fields("rush_rec_yd", native, {"rushing_yards": "26"}, 0)
        self.assertEqual(native, {"rush_yd": 26})

    def test_dnp_needs_explicit_matching_event_without_contrary_participation(self):
        self.assertTrue(o.dnp_candidate({"stats": {"tm_off_snp": 72}}, [], [], "ACT"))
        self.assertFalse(o.dnp_candidate({"stats": {"gp": 1}}, [], [], "INA"))
        self.assertFalse(o.dnp_candidate(None, [], [{"offense_snaps": "1"}], "INA"))
        self.assertFalse(o.dnp_candidate(None, [], [], "DEV"))
        path = "/events/123/competitions/123/competitors/16/roster"
        row = {"playerId": 111, "period": 0, "didNotPlay": True,
               "athlete": {"$ref": "http://example.org/seasons/2026/athletes/111?lang=en"}}
        raw = {"$ref": "http://example.org" + path, "entries": [row]}
        self.assertTrue(o.dnp_entry(raw, path, "111")["didNotPlay"])
        for entries in ([], [dict(row, playerId=222)], [row, row],
                        [dict(row, period=1)], [dict(row, didNotPlay=False)],
                        [dict(row, athlete={"$ref": "/seasons/2025/athletes/111"})]):
            with self.assertRaises(ValueError):
                o.dnp_entry(dict(raw, entries=entries), path, "111")
        with self.assertRaises(ValueError):
            o.dnp_entry(raw, path.replace("16", "12"), "111")

    def test_game_log_exact_regular_season_event_clock_and_score(self):
        g = {"id": "1", "kickoff": "2026-12-13T18:00Z", "home_score": 27, "away_score": 17}
        evt = dict(id="1", week=14, team={"abbreviation": "LAR"}, opponent={"abbreviation": "WSH"},
                   gameDate="2026-12-13T18:00:00+00:00", homeTeamScore="27", awayTeamScore="17")
        c = {"type": "event", "splitType": "2", "events": [{"eventId": "1", "stats": ["0"]}]}
        body = {"events": {"1": evt}, "names": ["receptions"],
                "seasonTypes": [{"displayName": "2026 Regular Season", "categories": [c]}]}
        self.assertEqual(o.game_log(body, g, 14, "LA", "WAS"), {"receptions": "0"})
        for wrong in ({"homeTeamScore": "17"}, {"week": 13}, {"gameDate": "2026-12-13T18:01Z"},
                      {"team": {"abbreviation": "PHI"}}, {"id": "2"}):
            with self.assertRaises(ValueError):
                o.game_log(dict(body, events={"1": dict(evt, **wrong)}), g, 14, "LA", "WAS")
        c["events"] *= 2
        with self.assertRaisesRegex(ValueError, "DUPLICATE"):
            o.game_log(body, g, 14, "LA", "WAS")

    def test_nonfinal_role_identity_and_conflict_guards(self):
        src = Mock()
        src.is_final.return_value = False
        game = dict(id="1", home="PHI", away="KC")
        p = dict(game_id="1", id="22", pos="WR", team="PHI", opp="KC")
        board = dict(games=[game], season=2026, week=14)
        cached = dict(team="PHI", opp="KC", stats={"gp": 1, "rec": 0})
        before = copy.deepcopy(cached)
        row, _ = o.resolve(src, board, game, p, "rec", cached, {})
        self.assertEqual(row["state"], "pending_game")
        self.assertEqual(o.grade_case(row, {"line": 1}, "under"), "pending_game")
        src.is_final.return_value = True
        row, _ = o.resolve(src, board, game, p, "rec", cached, {})
        self.assertEqual(row["actual"], 0)
        self.assertEqual(o.grade_case(row, {"line": 0}, "under"), "push")
        self.assertEqual(cached, before)
        bad = dict(cached, team="KC")
        row, _ = o.resolve(src, board, game, p, "rec", bad, {})
        self.assertEqual(row["reason"], "NATIVE_IDENTITY_CONFLICT")
        with self.assertRaisesRegex(ValueError, "ROLE"):
            o.resolve(src, board, game, p, "pass_td", cached, {})
        with self.assertRaisesRegex(ValueError, "TARGET_IDENTITY"):
            o.resolve(src, board, game, dict(p, game_id="99"), "rec", cached, {})
        src.qualify.assert_not_called()

    def test_practice_squad_alone_does_not_qualify_dnp(self):
        self.assertFalse(o.dnp_candidate(None, [], [], "DEV"))
        # A current status or an unrelated game cannot stand in for the exact
        # reviewed affirmative event/athlete non-elevation statement.
        article = dict(id=50773046, source="AP", type="Recap",
                       gameId="401873113", story="Practice squad receiver")
        with self.assertRaisesRegex(ValueError, "AP_ATHLETE_EVENT_SENTENCE"):
            o.non_elevation_evidence(article)
        with self.assertRaisesRegex(ValueError, "AP_RECAP_BINDING"):
            o.non_elevation_evidence(dict(article, gameId="401873112"))
        with self.assertRaisesRegex(ValueError, "AP_RECAP_BINDING"):
            o.non_elevation_evidence(dict(article, source="Unattributed"))

    def test_locked_inputs_are_not_substitutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = o.Sources.__new__(o.Sources)
            src.base, src.bodies, src.locks = Path(tmp), {}, {}
            body = b'{"a":1}'
            lock = dict(bytes=len(body), url="https://example.org/1", sha256=o.sha(body),
                        observed_at="2026-12-14T18:00Z")
            (src.base / "log-1.lock").write_bytes(o.canonical(lock))
            (src.base / "log-1").write_bytes(body.replace(b"1", b"2"))
            with self.assertRaisesRegex(ValueError, "SOURCE_LOCK"):
                src.load("log-1", lock["url"])
            (src.base / "log-1").write_bytes(body)
            self.assertEqual(src.load("log-1", lock["url"]), {"a": 1})
            with self.assertRaisesRegex(ValueError, "COLLISION"):
                src.load("log-1", "https://example.org/2")


if __name__ == "__main__":
    unittest.main()
