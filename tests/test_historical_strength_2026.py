"""Regressions specific to the historical origin and paired opportunity adaptation."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from historical_strength_2026 import point_views,decision,unavailable_rankable_offer


class HistoricalStrengthReplayTests(unittest.TestCase):
    def test_missing_exact_base_cannot_be_recovered_from_adjusted_point(self):
        p=dict(key="rec",source="average",adj=5,mf=1.25)
        self.assertEqual(point_views(p,8)[3],{})

    def test_future_and_duplicate_history_fail_before_reconstructing_base(self):
        p=dict(key="rec",source="average",adj=2,mf=1,n=2,values=[dict(s=2026,w=2,v=2),dict(s=2026,w=8,v=2)])
        self.assertEqual(point_views(p,8)[2],"FUTURE_OR_UNBOUND_HISTORY")
        p["values"][1]["w"]=2
        self.assertEqual(point_views(p,8)[2],"DUPLICATE_HISTORY")

    def test_provider_zero_and_control_parity(self):
        p=dict(key="pass_int",source="model",proj=0,mf=.877,adj=0)
        self.assertEqual(point_views(p,8)[3],{"0":0,"0.5":0,"1":0})
        p["adj"]=1
        self.assertEqual(point_views(p,8)[2],"ALPHA1_POINT_MISMATCH")

    def test_same_opportunity_can_reverse_or_abstain(self):
        self.assertEqual([decision(point,5,.5) for point in (3,5,7,None)],["under","abstain","over","unavailable"])

    def test_missing_point_only_blocks_on_a_potentially_selectable_line(self):
        row = dict(k="rec", book="dk", line=0.5, points={})
        self.assertFalse(unavailable_rankable_offer(row))
        self.assertTrue(unavailable_rankable_offer(dict(row, line=1.5)))
        self.assertFalse(unavailable_rankable_offer(dict(row, book="ours", line=1.5)))
        self.assertFalse(unavailable_rankable_offer(dict(row, line=1.5, points={"1": 0})))
