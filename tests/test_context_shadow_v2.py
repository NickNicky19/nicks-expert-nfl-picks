"""Admission boundaries for the packaged diagnostic examples and separate shadow."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools/context_shadow"))
import context_evidence as c
import opportunity
import capture
from replay import git_bytes

EVIDENCE = ROOT/"reports/context-opportunity-shadow-v1/evidence"


class ContextAdmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        with ZipFile(EVIDENCE/"nfl_matchup_context_package_20261202.zip") as z:
            z.extractall(cls.directory.name)
        cls.package=next(Path(cls.directory.name).glob("*/samples")).parent
        spec=importlib.util.spec_from_file_location("fixture_boundaries",cls.package/"test_context_adversarial.py")
        original=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(original)
        cls.fixture_class=original.AdversarialContextTests

    def setUp(self):
        self.fixture=self.fixture_class()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def load_sample(self,name):
        return json.loads((self.package/"samples"/(name+"_request.json")).read_bytes())

    def test_actuals_are_reopened_and_never_backdated(self):
        req=self.load_sample("dart_appearance")
        verified=c.build_sidecar(req,self.package,repo=ROOT)
        original=verified["appearances"][0]
        self.assertEqual((original["actuals"]["pass_yd"],original["actuals"]["pass_att"]),(20,5))
        self.assertFalse(original["automatic_exclusion"])
        self.assertEqual(verified["numerical_features"],{})
        req["appearances"][0]["actuals"]["pass_yd"]=99999
        with self.assertRaisesRegex(c.EvidenceError,"ACTUALS_FIELD_MISMATCH"):
            c.build_sidecar(req,self.package,repo=ROOT)
        unverified=c.build_sidecar(req,self.package)["appearances"][0]
        self.assertIsNone(unverified["actuals"])

    def test_bound_game_injury_relation_and_unverified_target(self):
        req=self.fixture.request()
        player=dict(game_id="game1",season=2026,week=13,team="NYG",player_id="1",position="QB")
        other=dict(player,team="SF",player_id="2",position="CB",status="out")
        for name,values in (("target",player),("injury",other)):
            req["sources"][name]=self.fixture.put(name+".json",values)
        def fact(name,values):
            return dict(source_id=name,values=values,bindings={k:"/"+k for k in values})
        injury=dict(fact("injury",other),relation="own_player")
        req.update(injury_facts=[injury],forecast_binding=player)
        unverified=c.build_sidecar(req,self.fixture.root)
        self.assertIsNone(unverified["injury_facts"][0]["relation"])
        req["target_evidence"]=fact("target",player)
        with self.assertRaisesRegex(c.EvidenceError,"INJURY_RELATION_CONFLICT"):
            c.build_sidecar(req,self.fixture.root)
        injury["relation"]="defender"
        self.assertEqual(c.build_sidecar(req,self.fixture.root)["injury_facts"][0]["relation"],"defender")
        req["forecast_binding"]=dict(player,team="SF")
        with self.assertRaisesRegex(c.EvidenceError,"FORECAST_BINDING_CONFLICT"):
            c.build_sidecar(req,self.fixture.root)

    def test_neutral_site_and_coordinates_have_separate_admission(self):
        req=self.load_sample("metlife_context")
        output=c.build_sidecar(req,self.package)
        self.assertTrue(output["weather"]["periods"])
        self.assertEqual(output["venue_coordinate_binding"],"UNVERIFIED_FOR_NUMERICAL_USE")
        self.assertFalse(output["weather"]["outdoor_values_zeroed"])
        req["event"]["neutral_site"]=not req["event"]["neutral_site"]
        with self.assertRaisesRegex(c.EvidenceError,"neutral_site"):
            c.build_sidecar(req,self.package)
        rows=b"stadium,latitude,longitude\nA Stadium,1,2\nA Stadium,3,4\n"
        with self.assertRaisesRegex(ValueError,"UNIQUE_VENUE"):
            capture.coordinate_match(rows,"A Stadium")

    def test_raw_revisions_against_first_observation(self):
        for src,field in (("hourly","updateTime"),("hourly","generatedAt"),("grid","updateTime"),("grid","generatedAt")):
            with self.subTest(src=src,field=field):
                q=self.fixture.request()
                desc=q["sources"][src]
                self.fixture.rewrite(desc,lambda data:data["properties"].update({field:"2026-12-02T18:30:00Z"}))
                desc["captured_at"]="2026-12-02T20:00:00Z"
                desc["first_capture_anchor"]=self.fixture.put("anchor.json",dict(source_sha256=desc["sha256"],url=desc["url"],captured_at=self.fixture.capture))
                with self.assertRaisesRegex(c.EvidenceError,"REVISION_AFTER_FIRST_CAPTURE"):
                    c.build_sidecar(q,self.fixture.root)

    def test_pair_history_zero_missing_and_future(self):
        prop=dict(values=[dict(w=1,s=2026,opp="NYG",v=0),dict(w=2,s=2026,opp="SF",v=None)])
        self.assertEqual(opportunity.values(prop,2026,3),{(1,"NYG"):0})
        prop["values"].append(dict(w=3,s=2026,opp="LAR",v=1))
        with self.assertRaisesRegex(ValueError,"Prior-week"):
            opportunity.values(prop,2026,3)

    def test_shadow_keeps_control_and_low_volume_backups(self):
        raw=git_bytes("6894e30222fd6523c31a4bcc726deadd91375fb3","output/data/week.json")
        board=json.loads(raw)
        before=deepcopy(board)
        new,rows=opportunity.candidate(board)
        self.assertEqual(board,before)
        self.assertEqual(len(rows),sum(p["pos"]=="QB" for p in board["players"]))
        for p,q in zip(board["players"],new["players"]):
            for a,b in zip(p["props"],q["props"]):
                if a["key"]!="pass_yd" or p["pos"]!="QB":
                    self.assertEqual(a,b)
