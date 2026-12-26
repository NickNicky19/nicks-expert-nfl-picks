"""Read-only checks of the companion and the existing producer's own arithmetic."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools/context_shadow"))
import reception_history as r


class Companion(unittest.TestCase):
    def test_offer_preserves_quote(self):
        point = dict(line=1.5, key="rec", values=[{"v":0},{"v":2}], n=2,
                     over=1, adj=1.3, lean=None)
        for book in ("sleeper", "dk", "ours"):
            saved = dict(line_from=book, line=3.5, adj=4, key="rec", over=1, lean="over")
            forecast = r.offer(saved, point)
            self.assertEqual(saved["adj"], 4)
            self.assertEqual(forecast["line_from"],book)
            expected = r.build.apply_book([deepcopy(point)],
                {"rec":{"close":3.5,"open":4.5}} if book=="dk" else {},
                {"rec":{"line":3.5}} if book=="sleeper" else {})[0]
            for k in ("our_line","line","over","lean","line_from"):
                self.assertEqual(forecast[k], expected[k])

    def test_no_duplicate_or_replaced_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            for state in ("REFERENCE_ALREADY_FROZEN","NO_ORIGIN","PREPARATION_ONLY"):
                p = Path(d)/"weekly-comparison-capture.json"
                p.write_bytes(r.weekly.canonical(dict(state=state)))
                r.capture(Path(d),Path(d))
                self.assertEqual(list(Path(d).iterdir()),[p])

    def test_current_week_is_rejected_before_derivation(self):
        for year, week in [(2026,17),(2026,18),(2027,1),(2026,0)]:
            with self.assertRaisesRegex(ValueError, "REC_PERIOD"):
                r.corrected_inputs({(year,week):{}},2026,17,None,[],None)

    def test_peer_and_native_use_the_same_history(self):
        # Two appearances vs X and Y. A zero against X and 4 against Y.
        def entry(opp, count):
            return {"team":"T","opp":opp,"stats":{"gp":1, **({"rec":count} if count is not None else {})},
                    "_history_membership_v1":{"position":"WR","position_state":"RETAINED_EVENT_POSITION"}}
        v = {1:{"p":entry("X",None)},2:{"p":entry("Y",4)}}
        for missing in (True,False):
            if not missing:
                v[1]["p"]["stats"]["rec"]=0
            mx = r.matchup.Matchups(v,{"p":"TE"},membership_mode=r.matchup.QUALIFIED_MEMBERSHIP,
                                    season=2026)
            history=r.build.build_history({(2026,w):a for w,a in v.items()})
            props=r.build.player_props({"pos":"WR"}, {},history["p"],2026,"Y",mx,target_player_id="p")
            rec=[a for a in props if a["key"]=="rec"]
            self.assertEqual([x["forecast_base"] for x in rec], [] if missing else [2])
            self.assertEqual(mx.factor("X","WR","rec",4), (1.0,0) if missing else (.889,1))
            self.assertEqual(mx.factor("X","TE","rec",4), (1.0,0))
            self.assertEqual(mx.factor("Y","WR","rec",4), (1.0,0))

    def test_isolated_fresh_capture_requires_parent_and_never_overwrites(self):
        from unittest.mock import patch
        # Synthetic event, no workflow, no real reference, no publication claim.
        w = 17
        dt = "2026-12-30T14:20:00Z"
        info = dict(state="PENDING_PRIMARY_SERVER_PROOF", origin=dict(week=w),
                    packet_path=r.folder(w)+"REFERENCE.json", packet_sha256="a"*64)
        empty = {"under":[],"over":[]}
        packet = dict(origin=info["origin"], comparison_packet_issued_at=dt, selection=empty,
                      website_source_sha="c"*40, lane=info["state"])
        board = {"games":[{"kickoff":"2026-12-31T22:00:00Z","state":"pre"}]}
        with tempfile.TemporaryDirectory() as directory, \
            patch.dict(r.os.environ, GITHUB_RUN_ID="fixture", GITHUB_RUN_ATTEMPT="1"), \
            patch.object(r, "bound", return_value=(packet,board,"a"*64)), \
            patch.object(r.weekly, "live_now", return_value=r.instant(dt)), \
            patch.object(r, "lane", return_value="fixture"), \
            patch.object(r, "rank", return_value=(empty,None)), \
            patch.object(r.rec, "load_retained_rec_observations", return_value=([],{})), \
            patch.object(r, "compare", return_value=(board,{})), \
            patch.object(r.subprocess, "check_output") as command:
            path = Path(directory)
            r.weekly.immutable(path, "weekly-comparison-capture.json", info)
            command.side_effect=["b"*40, b"wrong"]
            with self.assertRaisesRegex(ValueError,"REC_REVISION"):
                r.capture(path,path)
            self.assertEqual(len(list(path.glob("REC-*"))),0)
            command.side_effect=["b"*40, r.weekly.canonical(packet)]
            r.capture(path,path)
            out, = path.glob("REC-*")
            result, body = r.weekly.read(path,out.name)
            self.assertEqual(out.stem, "REC-HISTORY-"+r.sha(body))
            self.assertEqual(result["lists"]["rec_repair"]["ticket"], "NO_TICKET")
            self.assertFalse(result["production"])
            with self.assertRaisesRegex(ValueError, "IMMUTABLE_COLLISION"):
                r.weekly.immutable_body(path,out.name,b"replacement")
