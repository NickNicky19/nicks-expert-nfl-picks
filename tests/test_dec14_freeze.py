"""Owned issue window, market observation and roster retention. Local fixtures only."""
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / k) for k in ("pull","tools")]
import classic_build_pair_v1 as pair
import books
import build
import gamemodel

AT = datetime(2026, 10, 19, 0, 20, tzinfo=timezone.utc)


def event(**kwargs):
    return dict({"id": "401873007", "kickoff": "2026-10-19T00:20Z", "state": "pre",
                 "home": "GB", "away": "DAL"}, **kwargs)


class FreezeTests(unittest.TestCase):
    def test_minute_precision_and_time_zones(self):
        self.assertFalse(build.game_started(event(), AT - timedelta(microseconds=1)))
        for after in (0, 2, 59):
            self.assertTrue(build.game_started(event(), AT + timedelta(seconds=after)))
        delayed = event(kickoff="2026-10-18T19:20:00.100-05:00")
        self.assertFalse(build.game_started(delayed, AT))
        self.assertTrue(build.game_started(delayed, AT + timedelta(milliseconds=100)))
        for state in ("in", "post"):
            self.assertTrue(build.game_started(event(state=state), AT - timedelta(minutes=1)))
        for bad in (None, "", "bad", "2026-10-19T00:20"):
            with self.assertRaises(ValueError):
                build.game_started(event(kickoff=bad), AT)
        with self.assertRaises(ValueError):
            build.game_started(event(), AT.replace(tzinfo=None))

    def test_commit_time_guard_and_legacy_late_pre(self):
        old = (AT - timedelta(seconds=2)).isoformat()
        game = event(issue_state="NEW_PREGAME", issue_generated_at=old, kickoff_at_issue=event()["kickoff"])
        board = {"generated_at": old, "games": [game]}
        build.validate_issue_window(board, AT - timedelta(seconds=1))
        for status, instant in (("pre", AT), ("pre", AT + timedelta(seconds=2)),
                                ("in", AT - timedelta(seconds=1))):
            game["state"] = status
            with self.assertRaisesRegex(ValueError, "PREGAME_WINDOW_CLOSED"):
                build.validate_issue_window(board, instant)
        board.update(generated_at=(AT + timedelta(seconds=2)).isoformat(), games=[event()])
        with self.assertRaisesRegex(ValueError, "LEGACY_POST_CUTOFF_ORIGIN_UNPROVEN"):
            build.freeze_events([event()], board, AT + timedelta(seconds=5))

    def test_original_spread_and_both_prices_are_one_issue(self):
        odds = dict(spread=7, total=42, spread_home_price=-110, spread_away_price=-110)
        old = event(id="401872982", home="MIA", away="CIN", odds=odds)
        previous = {"games":[old], "generated_at": (AT - timedelta(hours=1)).isoformat()}
        fresh = dict(old, state="post", odds=dict(odds, spread=7.5, spread_away_price=107))
        ours = {"lean_spread": "CIN"}
        self.assertEqual(gamemodel.grade(fresh, ours, 24, 31)[0], "miss")
        self.assertEqual(build.freeze_events([fresh], previous, AT), {"401872982"})
        self.assertEqual(gamemodel.grade(fresh, ours, 24, 31)[0], "push")
        self.assertEqual(fresh["odds"], odds)
        self.assertIsNot(fresh["odds"], odds)
        self.assertEqual(fresh["issue_generated_at"], previous["generated_at"])
        old["odds"] = None
        build.freeze_events([fresh], previous, AT)
        self.assertIsNone(fresh["odds"])

    def test_changed_or_absent_game_must_not_reassign_issued_players(self):
        prior = {"games":[event()]}
        for games in ([event(home="LAR")], []):
            with self.assertRaises(ValueError):
                build.freeze_events(games, prior, AT)

    def test_freeze_removed_traded_and_reappearing_player_all_props(self):
        game = event(id="401873066", state="post", home="HOU", away="IND", issue_state="FROZEN_PREVIOUS")
        other = event(id="other", home="GB", away="BBB")
        keys = ("pass_yd", "pass_td", "pass_int", "pass_cmp", "pass_att", "rush_yd")
        old = dict(id="5870", name="Daniel Jones", team="IND", pos="QB", opp="HOU", game_id=game["id"],
                   reference_model="old-origin", proj_ppr=15.5, espn_id="exact", injury=None,
                   props=[dict(key=k, proj=0, adj=0, line=.5, lean="under", source="model") for k in keys])
        picks = [{"game_id":game["id"], "player_id":"5870", "line_from":"dk", "score":-1, "key":"pass_int"}]
        previous = dict(players=[old], picks={"over":[], "under":picks})
        original = deepcopy(previous)
        for roster in ({}, {"5870": {"team":"GB"}}, {"5870": {"team":"IND", "injury":"Out"}}):
            entries, received = build.assemble(2026, 10, roster, [game, other], {}, {}, {}, 0,
                                              previous, {game["id"]}, {"5870":{"pass_int":{"close":1.5}}}, {}, None)
            self.assertEqual(entries, [old])
            self.assertEqual(received["under"], picks)
            self.assertIsNot(entries[0]["props"], old["props"])
            self.assertEqual(previous, original)

    def test_book_price_units_same_threshold_and_no_fabricated_side(self):
        sample = {"provider":{"id":"100"}, "overUnder":41.5, "spread":-3,
                  "overOdds":-115, "underOdds":-105,
                  "homeTeamOdds":{"spreadOdds":-107, "moneyLine":-120},
                  "awayTeamOdds":{"spreadOdds":-113, "moneyLine":110}}
        with patch.object(books.sources, "get_json", return_value={"items":[sample]}):
            quoted = books.game_odds("g")
        sample["$ref"]="/events/100/competitions/100/odds/100"
        with patch.object(books.sources, "get_json", return_value={"items":[sample]}):
            self.assertIsNone(books.game_odds("99"))
        self.assertEqual([quoted[k] for k in ("over_price","under_price","spread_home_price",
                                               "spread_away_price","ml_home","ml_away")],
                         [-115,-105,-107,-113,-120,110])
        item = dict(subject_id="11", subject_type="player", sport="nfl", game_status="pre_game", game_id="g",
                    wager_type="passing_yards", line_type="normal", outcome="over", outcome_value=195.5,
                    payout_multiplier="1.75")
        options = [item, dict(item, outcome="under", outcome_value=196.5), dict(item, subject_id="12", outcome="under")]
        with patch.object(books.sources, "get_json", return_value=[{"options": options}]):
            quote = books.sleeper_lines()["11"]["pass_yd"]
        self.assertEqual(quote["price_unit"], "SLEEPER_PAYOUT_MULTIPLIER")
        self.assertEqual((quote["over"], quote["under"]), (1.75,None))

    def test_dk_prop_event_price_missing_and_late_live_observation(self):
        item = {"athlete":{"$ref":"/athletes/11"}, "competition":{"$ref":"/events/99/competitions/99"},
                "type":{"name":"Total Passing Attempts (incl. overtime)"}, "lastUpdated":"2026-10-18T23:33Z",
                "current":{"target":{"value":27.5}}}
        live = {"events":[{"id":"99","competitions":[{"status":{"type":{"state":"in"}}, "competitors":[]}]}]}
        states = {}
        with patch.object(books.sources,"get_json",return_value={"items":[item]}), patch.object(books.sources,"scoreboard",return_value=live):
            players = {"x":{"team":"GB","espn_id":"11"}}
            self.assertEqual(books.week_lines(2026,7,["99"],players,event_by_team={"GB":"88"}), {})
            quoted = books.week_lines(2026,7,["99"],players,event_by_team={"GB":"99"},observed_states=states)["x"]["pass_att"]
            self.assertEqual(books.game_props("88",retain_quote=True), [])
        self.assertEqual(states, {"99":"in"})
        self.assertEqual((quoted["close"], quoted["over"], quoted["under"], quoted["quote_at"]), (27.5,None,None,None))
        self.assertEqual(quoted["source_updated_at"],item["lastUpdated"])

    def test_live_profile_legacy_transition_and_week_rollover(self):
        # No issue clock or binding can carry over a week boundary. Reopen the
        # pre-wrapper compact archive after the actual model origin annotator.
        model = pair.CORRECTED_HISTORY_MODEL
        g = event(issue_state="NEW_PREGAME", issue_generated_at=(AT - timedelta(days=1)).isoformat(),
                  kickoff_at_issue=event()["kickoff"], ours={"home_win":.347})
        p = dict(id="11", name="Receiver", game_id=g["id"], team="GB", opp="DAL", pos="WR", proj_ppr=10,
                 props=[dict(key="rec", line=4.5, proj=6, adj=6, lean="over", source="model")])
        picks = {"over":[{"game_id":g["id"], "player_id":p["id"], "direction":"over", "line":4.5}],"under":[]}
        board = dict(season=2026, week=7, players=[p], games=[g], picks=picks, generated_at=g["issue_generated_at"])
        prior = dict(season=2026, week=6, issued_edition={"sha256":"stale"})
        with tempfile.TemporaryDirectory() as tmp, patch.object(build,"OUT",Path(tmp)):
            archive = build.archive_of(2026,7,[p],picks,board["generated_at"],[g],model=model)
            ref = build.retain_edition(archive,{},None,{},board["generated_at"])
            board["issued_edition"] = ref
            pair.bind_reference_origins(board,prior,model=model)
            board["execution_model"] = {"model":model}
            self.assertEqual(board["players"][0]["reference_model"],model)
            self.assertEqual(board["picks"]["over"],archive["picks"]["over"])
            body = json.loads(gzip.decompress((Path(tmp)/ref["path"]).read_bytes()))
            self.assertIsNone(body["predecessor"])
            new_ref = build.retain_edition(archive,board,"a"*64,{},board["generated_at"])
            self.assertNotEqual(new_ref["sha256"],ref["sha256"])

    def test_market_read_crosses_kickoff_no_line_or_player_replacement(self):
        old = event(odds={"spread":7,"total":40}, ours={"lean_spread":"DAL"}, ours_late=False)
        p = dict(id="11", name="Receiver", game_id=old["id"], team="GB", opp="DAL", pos="WR", proj_ppr=10,
                 espn_id="401", reference_model="legacy", props=[dict(key="anytime_td", td_chance=0.23, line=.5)])
        previous = dict(season=2026, week=1, players=[p], games=[old], picks={"over":[],"under":[]},
                        generated_at=(AT-timedelta(seconds=45)).isoformat())
        clock = [AT-timedelta(seconds=2)]
        def after_read(_):
            clock[0] = AT + timedelta(seconds=2)
            return {"spread":7.5,"total":41}
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root = Path(tmp)
            out = root/"output"/"data"
            out.mkdir(parents=True)
            original = json.dumps(previous).encode()
            (out/"week.json").write_bytes(original)
            stack.enter_context(patch.multiple(build, OUT=out, ARCHIVE=out/"archive", CACHE=root/"cache",
                now_utc=lambda: clock[0], load_players=lambda: ({},{}), load_games=lambda *_: [event()],
                projections=lambda *_: {}, load_stats_through=lambda *a,**k: {}, week_stats=lambda *a,**k: {},
                point_in_time=lambda *a,**k: ({},{},0), league_points_per_team=lambda *_:22,
                future_weeks=lambda *_:{}, season_schedule=lambda *_:[], depth_charts=lambda *_:{}))
            stack.enter_context(patch.object(build.sources, "nfl_state", return_value={"season":2026,"week":1,"season_type":"regular"}))
            stack.enter_context(patch.multiple(books, week_lines=lambda *a,**k:{},sleeper_lines=lambda:{},game_odds=after_read))
            stack.enter_context(patch.multiple(build.news, injury_report=lambda *_:{},update_timeline=lambda *_:{}))
            stack.enter_context(patch.object(build.grade,"grade_all",return_value={}))
            board = build.run()
            self.assertEqual(board["games"][0]["issue_state"],"FROZEN_PREVIOUS")
            self.assertEqual(board["games"][0]["odds"]["spread"],7)
            self.assertEqual(board["players"][0]["espn_id"],"401")
            ref = board["issued_edition"]
            path = out / ref["path"]
            body = path.read_bytes()
            self.assertEqual(hashlib.sha256(body).hexdigest(), ref["sha256"])
            version = json.loads(gzip.decompress(body))
            self.assertEqual(version["archive"]["players"][0]["props"][0]["td_chance"],.23)
            self.assertEqual(version["observations"]["dk_game"][old["id"]]["spread"],7.5)
            self.assertEqual(version["previous_board_sha256"],hashlib.sha256(original).hexdigest())
            previous_ref = version["predecessor"]
            self.assertTrue((out/previous_ref["path"]).exists())
            next_board = build.run()
            successor = json.loads(gzip.decompress((out/next_board['issued_edition']['path']).read_bytes()))
            self.assertEqual(successor["predecessor"],ref)
            self.assertEqual(path.read_bytes(),body)
            changed = deepcopy(board)
            changed["games"][0]["odds"]["spread"] = 7.5
            with self.assertRaisesRegex(ValueError, "ISSUED_PREDECESSOR_CHANGED"):
                build.retain_edition(version["archive"],changed,ref["sha256"],{},clock[0].isoformat())
            # A completely different season/week skips even a broken prior
            # predecessor. An archive for the *current* week would block.
            (out/"archive"/"2026_w01.json").unlink()
            (out/"week.json").write_text(json.dumps(dict(board,season=2025)))
            path.write_bytes(b"fixture tamper")
            rollover = build.run()
            self.assertEqual(rollover["games"][0]["issue_state"],"LATE_NO_ORIGINAL")
            rolled = json.loads(gzip.decompress((out/rollover["issued_edition"]["path"]).read_bytes()))
            self.assertIsNone(rolled["previous_board_sha256"])
            self.assertIsNone(rolled["predecessor"])
            self.assertEqual(rollover["players"],[])
            with self.assertRaisesRegex(ValueError, "ISSUED_PREDECESSOR_BINDING"):
                build.retain_edition(version["archive"],board,ref["sha256"],{},clock[0].isoformat())


if __name__ == "__main__":
    unittest.main()
