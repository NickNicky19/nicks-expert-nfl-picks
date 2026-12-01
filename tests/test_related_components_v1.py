"""Presence semantics for related inputs, without new source qualification."""
from pathlib import Path
import copy,sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pull'))
import scoring

class RelatedComponentChecks(unittest.TestCase):
    def test_positive_event_is_not_a_complete_td_count_or_denominator(self):
        stats={'rush_td':1}
        event=scoring.anytime_td_event(stats)
        self.assertEqual(event['state'],'YES')
        self.assertIs(event['value'],True)
        self.assertIsNone(scoring.stat_value('anytime_td',stats))
        self.assertIsNone(event['full_count'])
        self.assertFalse(event['frequency_denominator_eligible'])
        self.assertNotIn('rec_td',stats)

    def test_no_requires_both_explicit_components_zero(self):
        self.assertEqual(scoring.anytime_td_event({'rush_td':0,'rec_td':0})['state'],'NO')
        for stats in ({'rush_td':0},{'rec_td':0},{'rush_td':0,'rec_td':None},{}):
            self.assertEqual(scoring.anytime_td_event(stats)['state'],'UNKNOWN')
        self.assertTrue(scoring.anytime_td_event({'rush_td':0,'rec_td':0})['frequency_denominator_eligible'])

    def test_invalid_and_projected_values_never_become_observed_event(self):
        for value in (True,-1,0.5,float('nan')):
            self.assertEqual(scoring.anytime_td_event({'rush_td':value})['state'],'UNKNOWN')
        event=scoring.anytime_td_event({'rush_td':.4,'rec_td':.2},projection=True)
        self.assertIsNone(event['value'])
        self.assertFalse(event['frequency_denominator_eligible'])
        self.assertAlmostEqual(scoring.stat_value('anytime_td',{'rush_td':.4,'rec_td':.2},projection=True),.6)

    def test_provider_ppr_does_not_complete_missing_scoring_components(self):
        stats={'rec':3,'rec_yd':40,'pts_ppr':7}
        self.assertIsNone(scoring.ppr_points(stats))
        self.assertEqual(stats['pts_ppr'],7)
        self.assertIsNone(scoring.stat_value('fpts',stats))

    def test_full_ppr_keeps_exact_registered_component_contract(self):
        stats={k:0 for k in scoring.PPR};stats.update(idp_fum_rec=0,rec=2,rec_yd=20)
        self.assertEqual(scoring.ppr_points(stats),4)
        stats.pop('st_ff')
        self.assertIsNone(scoring.ppr_points(stats))

    def test_snap_conflict_is_withheld_and_originals_unchanged(self):
        for numerator,denominator in ((63,62),(61,58),(56,54)):
            stats={'off_snp':numerator,'tm_off_snp':denominator};before=copy.deepcopy(stats)
            result=scoring.snap_share_component(stats)
            self.assertIsNone(result['value'])
            self.assertEqual(result['state'],'PLAYER_TEAM_DEFINITION_OR_IDENTITY_CONFLICT')
            self.assertEqual(stats,before)

    def test_snap_missing_zero_invalid_and_real_zero_are_distinct(self):
        for stats in ({'off_snp':5},{'tm_off_snp':10},{'off_snp':1,'tm_off_snp':0},{'off_snp':-1,'tm_off_snp':10}):
            self.assertIsNone(scoring.snap_share_component(stats)['value'])
        self.assertEqual(scoring.snap_share_component({'off_snp':0,'tm_off_snp':10})['value'],0)
        self.assertEqual(scoring.snap_share_component({'off_snp':5,'tm_off_snp':10})['value'],.5)

    def test_composite_signed_yards_require_both_components(self):
        self.assertEqual(scoring.stat_value('rush_rec_yd',{'rush_yd':-2,'rec_yd':3}),1)
        self.assertIsNone(scoring.stat_value('rush_rec_yd',{'rush_yd':-2}))
        self.assertIsNone(scoring.stat_value('rush_rec_yd',{'rush_yd':0,'rec_yd':None}))

if __name__=='__main__':unittest.main()
