"""Fictional history inputs; no forecast/accuracy or live-source claim."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pull"))
import history_admission_v1 as h
import scoring
import build
from matchup import Matchups, QUALIFIED_MEMBERSHIP

CUTOFF = "2026-12-01T20:00:00Z"


def observation(player="p", week=1, value=0):
    row={"schema_version":h.VERSION,"season":2026,"season_type":"regular","week":week,
         "event_id":f"fixture-{week}","player_id":player,"espn_player_id":"espn-"+player,
         "team":"AAA","opponent":"BBB","position":None,"position_state":"UNKNOWN_EVENT_POSITION",
         "statistic":"pass_int","value":value,"completed":True,"kickoff_utc":"2026-09-10T17:00:00Z",
         "source_observed_at":"2026-11-12T20:00:00Z","source_publication_at":None,"source_revision_at":None,
         "available_at":"2026-12-01T19:00:00Z","availability_basis":"ACTUAL_BODY_REOPENING_AFTER_SOURCE_AND_IDENTITY_VALIDATION",
         "evidence_tier":"RETAINED_FINAL_SOURCE_REOPENED_FOR_CURRENT_FORECAST",
         "source_body":{"raw_sha256":"a"*64,"gzip_sha256":"b"*64,"path":"fixture-only"},
         "source_field":"passing.INT","source_pointer":"/boxscore/players/0/statistics/0/athletes/0/stats/4",
         "passing_counters":{},"participation_evidence":{"kind":"official_positive_passing_attempts","value":10,
            "reported_text":"6/10","source_raw_sha256":"a"*64,"json_pointer":"/boxscore/players/0/statistics/0/athletes/0/stats/0"}}
    return reseal(row)


def reseal(row):
    row["observation_id"]=h.digest({k:v for k,v in row.items() if k!="observation_id"})
    return row


def native(value="absent", played=True, *, game=None):
    stats={"gp":1 if played else None,"off_snp":20 if played else None}
    if value!="absent":stats["pass_int"]=value
    out={"team":"AAA","opp":"BBB","stats":stats}
    if game:out["game_id"]=game
    return out


def reconcile(weeks, obs, **kwargs):
    return h.reconcile_history(weeks,obs,forecast_season=2026,forecast_week=13,cutoff=CUTOFF,**kwargs)


class VerifiedHistoryTests(unittest.TestCase):
    def test_explicit_zero_admitted_without_touching_native_or_other_unknowns(self):
        weeks={(2026,1):{"p":native()}}
        original=h.canonical([[list(k),v]for k,v in weeks.items()])
        result, audit=reconcile(weeks,[observation()])
        self.assertEqual(scoring.stat_value("pass_int",result[(2026,1)]["p"]["stats"]),0)
        self.assertIsNone(scoring.stat_value("pass_td",result[(2026,1)]["p"]["stats"]))
        self.assertEqual(h.canonical([[list(k),v]for k,v in weeks.items()]),original)
        self.assertEqual(audit["states"],{"SUPPLEMENTAL_KNOWN":1})
        self.assertEqual(audit["records"][0]["native_state"],"unsupported_absence")
        self.assertIsNone(result[(2026,1)]["p"]["_history_admission_v1"]["position"])

    def test_equal_positive_corroborates_once_and_conflict_keeps_native(self):
        weeks={(2026,1):{"p":native(2)}}
        same, audit=reconcile(weeks,[observation(value=2)])
        self.assertEqual(audit["states"],{"CORROBORATED_NATIVE_KNOWN":1})
        self.assertEqual(same[(2026,1)]["p"]["stats"]["pass_int"],2)
        conflict,audit=reconcile(weeks,[observation(value=0)])
        self.assertEqual(conflict[(2026,1)]["p"]["stats"]["pass_int"],2)
        self.assertEqual(audit["states"],{"CONFLICT_NATIVE_KNOWN":1})
        self.assertIn("_history_conflict_v1",conflict[(2026,1)]["p"])

    def test_unknown_participation_is_not_supplied_by_zero(self):
        row=observation();row["participation_evidence"]=None;reseal(row)
        result,audit=reconcile({(2026,1):{"p":native(played=False)}},[row])
        self.assertNotIn("pass_int",result[(2026,1)]["p"]["stats"])
        self.assertEqual(audit["states"],{"EXCLUDED_PARTICIPATION_UNKNOWN":1})
        row["participation_evidence"]={"claimed":True};reseal(row)
        _,audit=reconcile({(2026,1):{"p":native(played=False)}},[row])
        self.assertEqual(audit["states"],{"EXCLUDED_PARTICIPATION_UNKNOWN":1})

    def test_positive_source_attempts_prove_appearance_without_inventing_gp(self):
        result,audit=reconcile({(2026,1):{"p":native(played=False)}},[observation()])
        entry=result[(2026,1)]["p"]
        self.assertIsNone(entry["stats"]["gp"])
        self.assertTrue(h.played(entry))
        self.assertEqual(len(build.build_history(result)["p"]),1)

    def test_cutoff_prior_week_and_diagnostic_lanes_are_separate(self):
        for field,value,state in [("available_at","2026-12-02T00:00:00Z","EXCLUDED_POST_CUTOFF"),
                                  ("week",13,"EXCLUDED_NOT_PRIOR_WEEK")]:
            row=observation();row[field]=value;reseal(row)
            _,audit=reconcile({(2026,1):{"p":native()}},[row])
            self.assertEqual(audit["states"],{state:1})
        diagnostic=h.source_observation_diagnostic([observation()])
        _,audit=reconcile({(2026,1):{"p":native()}},diagnostic)
        self.assertEqual(audit["states"],{"EXCLUDED_DIAGNOSTIC_NOT_LIVE":1})
        result,audit=reconcile({(2026,1):{"p":native()}},diagnostic,diagnostic=True)
        self.assertEqual(result[(2026,1)]["p"]["stats"]["pass_int"],0)
        self.assertTrue(audit["diagnostic"])

    def test_identity_period_stat_and_native_event_rejections(self):
        for field,value,expected in [("team","CCC","EXCLUDED_NATIVE_IDENTITY"),
                ("statistic","def_int","EXCLUDED_VALUE_PERIOD_ROLE_OR_EVENT"),
                ("season_type","postseason","EXCLUDED_VALUE_PERIOD_ROLE_OR_EVENT"),
                ("position","WR","EXCLUDED_VALUE_PERIOD_ROLE_OR_EVENT")]:
            row=observation();row[field]=value;reseal(row)
            _,audit=reconcile({(2026,1):{"p":native()}},[row]);self.assertEqual(audit["states"],{expected:1})
        _,audit=reconcile({(2026,1):{"p":native(game="different-game")}},[observation()])
        self.assertEqual(audit["states"],{"EXCLUDED_NATIVE_GAME_IDENTITY":1})

    def test_duplicate_and_changed_observation_binding_rejected(self):
        row=observation()
        with self.assertRaisesRegex(ValueError,"DUPLICATE_OBSERVATION"):
            reconcile({(2026,1):{"p":native()}},[row,row])
        row["value"]=1
        _,audit=reconcile({(2026,1):{"p":native()}},[row])
        self.assertEqual(audit["states"],{"EXCLUDED_OBSERVATION_BINDING":1})

    def test_invalid_native_repaired_only_in_effective_copy(self):
        entry=native("bad")
        original={"player_id":"p","team":"AAA","opponent":"BBB","stats":dict(entry["stats"])}
        entry["stats"]["_presence"]={"invalid_fields":["pass_int","rec"],"original_row":original,
            "source_context":{"season":2026,"week":1}}
        weeks={(2026,1):{"p":entry}}
        result,audit=reconcile(weeks,[observation()])
        self.assertEqual(scoring.component(result[(2026,1)]["p"]["stats"],"pass_int")["value"],0)
        self.assertEqual(weeks[(2026,1)]["p"]["stats"]["pass_int"],"bad")
        self.assertEqual(weeks[(2026,1)]["p"]["stats"]["_presence"]["invalid_fields"],["pass_int","rec"])
        self.assertEqual(result[(2026,1)]["p"]["stats"]["_presence"]["invalid_fields"],["rec"])
        self.assertEqual(audit["records"][0]["native_state"],"invalid_value")

    def test_wrong_presence_identity_and_source_counter_conflicts_stay_excluded(self):
        entry=native();entry["stats"]["_presence"]={"original_row":{"player_id":"wrong","team":"AAA","opponent":"BBB"},
            "source_context":{"season":2026,"week":1}}
        _,audit=reconcile({(2026,1):{"p":entry}},[observation()])
        self.assertEqual(audit["states"],{"EXCLUDED_NATIVE_PRESENCE_IDENTITY":1})
        row=observation();row["passing_counters"]={"pass_att":10};reseal(row)
        entry=native();entry["stats"]["pass_att"]=20
        _,audit=reconcile({(2026,1):{"p":entry}},[row])
        self.assertEqual(audit["states"],{"CONFLICT_MATCHING_PASSING_COUNTERS":1})

    def test_both_target_fallback_and_peer_factor_use_the_same_repaired_view(self):
        weeks={(2026,1):{"p":native()},(2026,2):{"p":dict(native(2),opp="CCC")}}
        repaired,audit=reconcile(weeks,[observation()])
        before=Matchups({w:v for (s,w),v in weeks.items()},{"p":"QB"},season=2026)
        after=Matchups({w:v for (s,w),v in repaired.items()},{"p":"QB"},season=2026,history_version=h.ZERO_ONLY_VERSION)
        self.assertEqual(before.factor("BBB","QB","pass_int",1),(1.0,0))
        self.assertEqual(after.factor("BBB","QB","pass_int",1),(.889,1))
        history=build.build_history(repaired)["p"]
        props=build.player_props({"pos":"QB"},None,history,2026,"BBB",after,target_player_id="p")
        prop=next(p for p in props if p["key"]=="pass_int")
        self.assertEqual(prop["forecast_base"],1)
        self.assertEqual(prop["forecast_base_source"],"qualified_history_average")
        self.assertEqual(prop["adj"],.89)
        self.assertEqual(prop["n"],2)
        self.assertEqual(prop["history_view_version"],h.ZERO_ONLY_VERSION)
        binding=after.explanation_bundle()["target_bindings"][prop["factor_binding_sha256"]]
        self.assertEqual(h.digest(binding),prop["factor_binding_sha256"])
        self.assertEqual([x["v"]for x in binding["known_history"]],[0,2])

    def test_historical_role_survives_current_roster_removal(self):
        weeks={(2026,1):{"p":native(0)},(2026,2):{"p":dict(native(2),opp="CCC")}}
        records=[]
        for week in (1,2):
            rec={"schema_version":h.MEMBERSHIP_VERSION,"season":2026,"week":week,"player_id":"p",
                 "event_id":f"fixture-{week}","team":"AAA","opponent":"BBB" if week==1 else "CCC",
                 "position":"QB","position_state":"RETAINED_EVENT_POSITION","available_at":"2026-12-01T19:00:00Z"}
            rec["record_id"]=h.digest(rec);records.append(rec)
        qualified,_=h.apply_membership(weeks,records,cutoff=CUTOFF,forecast_season=2026,forecast_week=13)
        mx=Matchups({w:r for (s,w),r in qualified.items()},{},membership_mode=QUALIFIED_MEMBERSHIP,season=2026)
        self.assertEqual(mx.factor("BBB","QB","pass_int",1),(.889,1))
        self.assertEqual(mx.observations["p"][0]["membership_basis"],"RETAINED_EVENT_POSITION")
        legacy=Matchups({w:r for (s,w),r in qualified.items()},{},season=2026)
        self.assertEqual(legacy.factor("BBB","QB","pass_int",1),(1.,0))

    def test_shared_input_and_factor_explanations_reopen_without_source_mutation(self):
        weeks={(2026,1):{"p":native()},(2026,2):{"p":dict(native(2),opp="CCC")}}
        repaired,audit=reconcile(weeks,[observation()])
        with tempfile.TemporaryDirectory()as root:
            binding,coverage=h.capture_feature_inputs(root,weeks,repaired,season=2026,week=13,cutoff=CUTOFF,
                source_validation={"fictional":True},admission_audit=audit,membership_audit={},membership_sources={},positions={"p":"QB"})
            reopened,manifest=h.reopen_feature_inputs(root,binding)
            self.assertEqual(reopened,repaired)
            mx=Matchups({w:r for (s,w),r in reopened.items()},{"p":"QB"},season=2026,input_binding=binding)
            trace=mx.factor_trace("BBB","QB","pass_int",1)
            self.assertEqual(trace["actual_total"],0)
            self.assertEqual(trace["expected_total"],2)
            self.assertEqual(trace["player_game_n"],1)
            self.assertEqual(trace["distinct_game_count"],1)
            self.assertEqual(trace["factor"],.889)
            again,_=h.capture_feature_inputs(root,weeks,repaired,season=2026,week=13,cutoff=CUTOFF,
                source_validation={"fictional":True},admission_audit=audit,membership_audit={},membership_sources={},positions={"p":"QB"})
            self.assertEqual(binding,again)
            Path(root,binding["path"]).write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError,"MANIFEST_BINDING"):h.reopen_feature_inputs(root,binding)

    def test_population_counts_native_universe_and_unknowns_not_selected_bets(self):
        weeks={(2026,1):{"p":native(),"unselected":native(1),"unknown":native(played=False)}}
        repaired,_=reconcile(weeks,[observation()])
        coverage=h.population_coverage(repaired,{"p":"QB","unselected":"QB","unknown":"QB"},season=2026,week=13)
        counts=coverage["categories"]["pass_int"]
        self.assertEqual(counts["all_native_universe_rows"],3)
        self.assertEqual(counts["eligible_rows"],3)
        self.assertEqual(counts["supplemental_known"],1)
        self.assertEqual(counts["native_known"],1)
        self.assertEqual(counts["participation_unknown"],1)

    def test_factor_n_is_player_games_and_neutral_reason_is_explicit(self):
        weeks={1:{"p":native(0),"q":native(0)},2:{"p":dict(native(2),opp="CCC"),"q":dict(native(2),opp="CCC")}}
        mx=Matchups(weeks,{"p":"QB","q":"QB"},season=2026)
        trace=mx.factor_trace("BBB","QB","pass_int",1)
        self.assertEqual(trace["player_game_n"],2)
        self.assertEqual(trace["distinct_game_count"],1)
        neutral=mx.factor_trace("NONE","QB","pass_int",1)
        self.assertEqual(neutral["factor"],1)
        self.assertEqual(neutral["neutral_reason"],"NO_QUALIFYING_EVIDENCE")

    def test_stable_source_anchor_does_not_backdate_a_changed_body(self):
        retained=h.source_anchors()["membership_sources"][0]
        source={k:retained[k]for k in("path","sha256","bytes")}
        now="2026-12-02T00:00:00Z"
        self.assertEqual(h.source_available_at(source,now),retained["first_proven_reopening_at"])
        self.assertEqual(h.source_available_at(dict(source,sha256="f"*64),now),now)

    def test_membership_source_precedence_and_conflict_are_explicit(self):
        weeks={(2026,1):{"p":native(0)}}
        def board(position):return {"season":2026,"week":1,"games":[{"id":"fixture-1","home":"AAA","away":"BBB"}],
            "players":[{"id":"p","game_id":"fixture-1","team":"AAA","opp":"BBB","pos":position}]}
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary);(root/"pull").mkdir()
            for folder in("weeks","archive"):(root/"output/data"/folder).mkdir(parents=True)
            for folder in("weeks","archive"):(root/"output/data"/folder/"2026_w01.json").write_text(json.dumps(board("QB")))
            with patch.object(h,"__file__",str(root/"pull/history_admission_v1.py")),patch.object(h,"source_available_at",return_value="2026-12-01T19:00:00Z"):
                records,audit=h.load_retained_membership(weeks,forecast_season=2026,forecast_week=13)
                self.assertEqual(len(records),1)
                self.assertEqual(records[0]["source_kind"],"retained_full_week_reported_roster")
                self.assertFalse(records[0]["historical_role_authenticated"])
                self.assertEqual(len(records[0]["corroborating_sources"]),1)
                (root/"output/data/archive/2026_w01.json").write_text(json.dumps(board("RB")))
                records,audit=h.load_retained_membership(weeks,forecast_season=2026,forecast_week=13)
                self.assertEqual(records,[])
                self.assertEqual(audit["conflicts"][0]["reason"],"CONFLICT_RETAINED_ROLE_OR_EVENT")
                effective,applied=h.apply_membership(weeks,records,cutoff=CUTOFF,forecast_season=2026,
                    forecast_week=13,conflicts=audit["conflicts"])
                mx=Matchups({1:effective[(2026,1)]},{"p":"QB"},membership_mode=QUALIFIED_MEMBERSHIP,season=2026)
                self.assertEqual(mx.games,{})
                self.assertEqual(mx.membership_exclusion_counts,{"CONFLICT_RETAINED_ROLE_OR_EVENT":1})

    def test_native_position_requires_actual_period_row_evidence(self):
        entry=native(0);entry["pos"]="QB"
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary);(root/"pull").mkdir()
            cache=root/"data/cache/stat-keys-presence-strict-v3";cache.mkdir(parents=True)
            with patch.object(h,"__file__",str(root/"pull/history_admission_v1.py")),patch.object(h,"source_available_at",return_value="2026-12-01T19:00:00Z"):
                (cache/"stats_2026_01.json").write_text(json.dumps({"p":entry}))
                records,_=h.load_retained_membership({(2026,1):{"p":entry}},forecast_season=2026,forecast_week=13)
                self.assertEqual(records,[])
                entry["stats"]["_presence"]={"original_row":{"player_id":"p","position":"QB"},
                    "source_context":{"season":2026,"week":1,"observed_at_utc":"2026-12-01T19:00:00Z"}}
                (cache/"stats_2026_01.json").write_text(json.dumps({"p":entry}))
                records,_=h.load_retained_membership({(2026,1):{"p":entry}},forecast_season=2026,forecast_week=13)
                self.assertEqual(records[0]["source_kind"],"native_week_row_explicit_position")

    def test_post_cutoff_membership_contradiction_cannot_change_earlier_role(self):
        weeks={(2026,1):{"p":native(0)}}
        def board(position):return {"season":2026,"week":1,"games":[{"id":"fixture-1","home":"AAA","away":"BBB"}],
            "players":[{"id":"p","game_id":"fixture-1","team":"AAA","opp":"BBB","pos":position}]}
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary);(root/"pull").mkdir()
            for folder in("weeks","archive"):
                (root/"output/data"/folder).mkdir(parents=True)
                (root/"output/data"/folder/"2026_w01.json").write_text(json.dumps(board("QB")))
            def availability(source,now):
                return "2026-12-01T20:01:00Z"if"/weeks/"in source["path"]else"2026-12-01T19:00:00Z"
            with patch.object(h,"__file__",str(root/"pull/history_admission_v1.py")),patch.object(h,"source_available_at",side_effect=availability):
                records,sources=h.load_retained_membership(weeks,forecast_season=2026,forecast_week=13)
                effective,audit=h.apply_membership(weeks,records,cutoff=CUTOFF,forecast_season=2026,
                    forecast_week=13,conflicts=sources["conflicts"])
                self.assertEqual(effective[(2026,1)]["p"]["_history_membership_v1"]["source_kind"],"retained_archive_event_roster")
                (root/"output/data/archive/2026_w01.json").write_text(json.dumps(board("RB")))
                records,sources=h.load_retained_membership(weeks,forecast_season=2026,forecast_week=13)
                self.assertEqual(records,[])
                effective,audit=h.apply_membership(weeks,records,cutoff=CUTOFF,forecast_season=2026,
                    forecast_week=13,conflicts=sources["conflicts"])
                self.assertEqual(effective[(2026,1)]["p"]["_history_membership_v1"]["position"],"RB")
                self.assertNotIn("_history_membership_conflict_v1",effective[(2026,1)]["p"])
                self.assertEqual(audit["conflict_keys"],[])
                later,audit=h.apply_membership(weeks,records,cutoff="2026-12-01T21:00:00Z",forecast_season=2026,
                    forecast_week=13,conflicts=sources["conflicts"])
                self.assertNotIn("_history_membership_v1",later[(2026,1)]["p"])
                self.assertEqual(audit["conflict_keys"],[[2026,1,"p"]])

    def test_reopen_rejects_parent_traversal_and_symlinked_input_directory(self):
        weeks={(2026,1):{"p":native()}}
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary)
            with self.assertRaisesRegex(ValueError,"MANIFEST_BINDING"):
                h.reopen_feature_inputs(root,{"path":"../outside.json","bytes":0,"sha256":"0"*64})
            binding,_=h.capture_feature_inputs(root,weeks,weeks,season=2026,week=13,cutoff=CUTOFF,
                source_validation={},admission_audit={},membership_audit={},membership_sources={},positions={"p":"QB"})
            path=root/binding["path"];outside=root/"relocated";path.parent.rename(outside)
            path.parent.symlink_to(outside,target_is_directory=True)
            with self.assertRaisesRegex(ValueError,"MANIFEST_BINDING"):h.reopen_feature_inputs(root,binding)

    def test_qualified_snap_window_withholds_conflicts_without_changing_native_values(self):
        games=[{"season":2026,"week":1,"stats":{"off_snp":20,"tm_off_snp":40}},
               {"season":2026,"week":2,"stats":{"off_snp":63,"tm_off_snp":62}}]
        original=deepcopy(games)
        self.assertIsNotNone(build.snap_share(games))
        self.assertIsNone(build.snap_share(games,qualified=True))
        self.assertEqual(build.snap_share_evidence(games)["state"],"WITHHELD_DEFINITION_OR_IDENTITY_CONFLICT")
        self.assertEqual(games,original)
        self.assertIsNone(build.snap_share([{ "season":2026,"week":1,"stats":{"off_snp":20}}],qualified=True))

    def test_v3_refresh_preserves_exact_prior_cache_encoding(self):
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary);cache=root/"data/cache";path=cache/build.STATS_CACHE_VERSION/"stats_2026_01.json"
            path.parent.mkdir(parents=True)
            original=b'{ "p": {"stats": {"pass_int": null}, "team": "AAA", "opp": "BBB"} }\n'
            path.write_bytes(original)
            source=[{"player_id":"p","team":"AAA","opponent":"BBB","stats":{"gp":1}}]
            with patch.object(build,"ROOT",root),patch.object(build,"CACHE",cache),patch.object(build.sources,"week_stats",return_value=source):
                result=build.week_stats(2026,1,refresh=True,preserve_native=True)
            binding=result["p"]["stats"]["_presence"]["source_context"]["previous_native_cache"]
            self.assertEqual((root/binding["path"]).read_bytes(),original)
            self.assertEqual(binding["sha256"],hashlib.sha256(original).hexdigest())
            self.assertNotEqual(path.read_bytes(),original)
            self.assertNotIn("pass_int",result["p"]["stats"])


if __name__=="__main__":unittest.main()
