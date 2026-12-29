"""Offline test doubles. No current registration, source writes, or real offers."""
import json
import sys
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "pull")]
import qualification_receipt_v1 as q
import qualified_books_v1 as b
import weekly_comparison_v1 as w


class Intake(unittest.TestCase):
    now = datetime.fromisoformat("2020-01-01T00:05+00:00")
    stamp = "2020-01-01T00:04Z"

    def item(self, line=4.5, stamp=stamp):
        return dict(type=dict(name="Total Receptions (incl. overtime)"),
                    competition={"$ref":"/events/5/competitions/5"},
                    provider={"$ref":"/casinos/100"}, athlete={"$ref":"/athletes/12"},
                    current=dict(target=dict(value=line)), lastUpdated=stamp)

    def collect(self, items, **kwargs):
        pages = [dict(count=len(items), pageIndex=i+1, pageCount=len(items), items=[r])
                 for i,r in enumerate(items)]
        with patch.object(b.sources, "get_json", side_effect=pages):
            return b.game_props("5", now=self.now, **kwargs)

    def test_duplicates(self):
        for rows in ([self.item(),self.item(5.5)], [self.item(5.5),self.item()]):
            batch=self.collect(rows)
            self.assertEqual(batch.status,"identity_conflict")
            self.assertFalse(batch)
        normal=self.collect([self.item()]*2)
        self.assertEqual(len(normal.pages),2)
        self.assertEqual(normal,[("12","rec",None,4.5)])

    def test_missing_empty_partial(self):
        empty=dict(count=0,pageIndex=1,pageCount=0,items=[])
        with patch.object(b.sources,"get_json",side_effect=[TimeoutError(),empty,dict(empty,count=1)]):
            self.assertEqual([b.game_props("5").status for _ in range(3)],["failed","empty","partial"])

    def test_conflicts_and_clocks(self):
        for row in (self.item(float("inf")),self.item(stamp="2020-01-02T00:00Z"),
                    dict(self.item(),competition={"$ref":"/events/6/competitions/5"})):
            self.assertEqual(self.collect([row]).status,"identity_conflict")
        self.assertEqual(self.collect([self.item()],max_age=30).status,"stale")
        self.assertEqual(self.collect([self.item(stamp=None)],max_age=60).status,"unverified")

    def test_sleeper(self):
        x=dict(sport="nfl",subject_type="player",game_id="5",subject_id="12",line_type="normal",
               wager_type="receptions",game_status="pre_game",outcome="over",
               lastUpdated=self.stamp,outcome_value=4.5,payout_multiplier=1.8)
        y=dict(x,outcome="under")
        def read(*pairs):
            with patch.object(b.sources,"get_json",return_value=[dict(options=p) for p in pairs]):
                return b.sleeper_lines(now=self.now)
        self.assertEqual(read([y,x])["12"]["rec"]["line"],4.5)
        for field,v in (("outcome_value",5.5),("game_id","9"),("subject_id","7"),("outcome","over")):
            self.assertFalse(read([x,{**y,field:v}]))
        for order in (0,1):
            pairs=[[x,y],[dict(x,outcome_value=5.5),dict(y,outcome_value=5.5)]]
            self.assertFalse(read(*(pairs[::-1] if order else pairs)))

    def test_td_scores_withheld(self):
        one=dict(actual_event=True,status="KNOWN_EVENT",participation="played",
                 probability_state="VALID",source_binding_sha256="b"*64)
        report=dict(records=[one],decided=1,brier=.09,log_loss=.1,actual_event_rate=1.)
        self.assertIsNone(w.event_performance(report)["brier"])
        report.update(decided=2,records=[one,dict(one,actual_event=False)])
        self.assertEqual(w.event_performance(report)["brier"],.09)


class Qualification(unittest.TestCase):
    def setUp(self):
        clock=lambda m:f"2020-01-01T00:{m:02d}:00Z"
        self.meta=dict(season=2019,week=1,origin="fixture",expected=1,state="loaded",decision=clock(3),
                       cutoff=clock(2),issue_time=clock(3),persisted=clock(4),deadline=clock(6),
                       first_kick=clock(9),generated=clock(0),expires=clock(7))
        self.now=clock(5)
        key=dict(season=2019,week=1,event="A",team="B",opponent="C",athlete="1",market="rec",
                 period="full_game_ot",operator="DraftKings",product="ordinary_single",line=4.5,
                 offer="example",observed=clock(2),revision="1")
        self.policy=dict(identity=key,side="under",probability=.8,lower=.7,eligible=True,role=True,
                         participation=True,consensus=True,executable=True,terms=True)
        self.pair={s:dict(key,side=s,decimal=1.9) for s in ("over","under")}

    def test_blocked_states_remain_distinct(self):
        for state in ("unavailable", "partial", "disabled", "stale", "failed"):
            result = self.run_case(state=state)
            self.assertEqual(result["state"], state)
            self.assertFalse(result["qualified"])

    def run_case(self,**options):
        self.bodies={k:q.encode({"fixture":k}) for k in q.BODIES}
        self.bodies.update(prices=q.encode([self.pair]),eligibility=q.encode([self.policy]))
        return q.evaluate({**self.meta,**options},self.bodies,self.now)

    def test_gate_closed_even_with_favorable_price(self):
        d=self.run_case()
        self.assertEqual(d["state"],"evaluated_empty")
        self.assertEqual(d["decisions"][0]["blocked"],["NO_INDEPENDENT_ADMISSION"])
        self.assertEqual(d["qualified"],[])
        self.assertAlmostEqual(d["decisions"][0]["fair"],.5)
        with patch.object(q,"ADMISSIONS",frozenset({d["commitment"]})):
            self.assertEqual(self.run_case()["state"],"evaluated_with_output")
            self.policy.update(lower=.4)
            self.assertEqual(self.run_case()["state"],"evaluated_empty")
        self.pair["over"]["line"]=5.5
        self.assertEqual(self.run_case()["state"],"identity_conflict")

    def test_clock_and_scope(self):
        self.assertEqual(self.run_case(expected=2)["state"],"partial")
        self.assertEqual(self.run_case(expires=self.now)["state"],"stale")
        self.assertEqual(self.run_case(persisted=self.meta["first_kick"])["state"],"failed")
        self.assertEqual(self.run_case(state="disabled")["state"],"disabled")
        self.assertEqual(self.run_case(state="failed")["state"],"failed")
        for r in (*self.pair.values(),self.policy["identity"]):
            r["operator"]="Sleeper"
        self.assertEqual(self.run_case()["state"],"identity_conflict")

    def test_seal_empty_and_preserve_failures(self):
        self.run_case()
        self.bodies.update(prices=b"[]",eligibility=b"[]")
        self.meta.update(expected=0,state="empty")
        self.assertEqual(q.evaluate(self.meta,self.bodies,self.now)["reasons"],["NO_ELIGIBLE_OFFERS"])
        with tempfile.TemporaryDirectory() as d:
            receipt=q.seal_private(d,self.meta,self.bodies)
            raw=Path(d,"fixture.json").read_bytes()
            self.assertEqual(q.sha(raw),receipt["sha256"])
            self.assertEqual(json.loads(raw)["state"],"stale")
            with self.assertRaises(FileExistsError):
                q.seal_private(d,self.meta,self.bodies)

    def test_review_projection_and_readback(self):
        from qualification_display_v1 import display
        def bind(case):
            raw=q.encode(case)
            return raw,dict(origin="fixture",sha256=q.sha(raw),readback_at=self.now)
        receipt=self.run_case()
        raw, proof=bind(receipt)
        summary=display(raw,proof,self.bodies)
        self.assertEqual(summary["exclusions"],{"NO_INDEPENDENT_ADMISSION":1})
        self.assertEqual((summary["evaluated"],summary["priced"],summary["excluded"]),(1,1,1))
        self.assertNotIn("decisions",summary)
        self.assertNotIn("athlete",q.encode(summary).decode())
        self.assertEqual(summary["last_success"],self.now)
        broken, failed=bind(self.run_case(state="partial"))
        self.assertEqual(display(broken,failed,self.bodies,prior=(raw,proof,self.bodies))["last_success"],self.now)
        with self.assertRaisesRegex(ValueError,"RECEIPT_DIGEST"):
            display(broken,proof,self.bodies)
        with self.assertRaisesRegex(ValueError,"RECEIPT_CHANGED"):
            display(raw,proof,{**self.bodies,"prices":b"[]"})
        with patch.object(q,"ADMISSIONS",frozenset({receipt["commitment"]})):
            qualified=display(*bind(self.run_case()),self.bodies)
            self.assertEqual(len(qualified["qualified"]),1)
            self.assertEqual(qualified["qualified"][0]["line"],4.5)
            self.assertNotIn("offer",qualified["qualified"][0])
        self.assertRaises(ValueError,display,*bind({**receipt,"qualified_count":7}),self.bodies)
