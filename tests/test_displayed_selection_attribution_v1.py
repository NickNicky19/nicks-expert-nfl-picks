"""Frozen recorded-list regression and explicit adjudication checks; no HTTP."""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import displayed_selection_attribution_v1 as attribution


def original(path):
    return subprocess.check_output(['git','-C',str(ROOT),'show',attribution.SOURCE_PIN+':'+path])


class FrozenDisplayAttributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup)
        cls.root=Path(cls.temp.name)
        names=['output/data/week.json','output/data/track_record.json',
            'output/data/weekly-selected-rankings.json','data/cache/stat-keys-presence-strict-v3/stats_2026_12.json']
        names += [f'output/data/archive/2026_w{week:02d}.json'for week in range(4,13)]
        names += [f'output/data/weekly-selected-rankings/{name}'for name in (
            '0a47da22ce385e9b8048630b93fb59e4735998e4176c413903e654a8fc2fac72.json',
            attribution.FIRST_RANK+'.json',attribution.FIRST_RECEIPT+'.receipt.json')]
        for name in names:
            path=cls.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(original(name))
        for name in ('pull/grade.py','pull/scoring.py',attribution.EVIDENCE_PATH,
                     'output/data/displayed-selection-attribution-v1/FIRST_SIX_HOST_PROOF_V1.json'):
            path=cls.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes((ROOT/name).read_bytes())
        cls.evidence=attribution.load_evidence(cls.root)
        cls.archive=attribution.load(cls.root/'output/data/archive/2026_w12.json')
        cls.stats=attribution.load(cls.root/'data/cache/stat-keys-presence-strict-v3/stats_2026_12.json')
        cls.report=attribution.build_report(cls.root)

    def test_displayed_and_archived_membership_are_not_interchanged(self):
        d=self.report
        self.assertEqual((d['displayed']['over']['hit'],d['displayed']['over']['miss'],d['displayed']['over']['dnp']),(6,5,1))
        self.assertEqual((d['displayed']['under']['hit'],d['displayed']['under']['miss'],d['displayed']['under']['unresolved']),(10,2,0))
        self.assertEqual((d['archive']['original']['over']['hit'],d['archive']['original']['over']['miss']),(7,5))
        self.assertEqual((d['archive']['original']['under']['hit'],d['archive']['original']['under']['miss'],d['archive']['original']['under']['unresolved']),(9,2,1))
        diff=d['archive']['membership_difference']['over']
        self.assertEqual(diff['common'],11)
        self.assertEqual(diff['typed_only'],[['401873087','6801','rec_yd','over','dk',66.5]])
        self.assertEqual(diff['archive_only'],[['401873084','9509','rush_yd','over','dk',75.5]])

    def test_explicit_passing_td_zero_resolves_only_bound_player_game_stat(self):
        d=self.report;row=next(x for x in d['displayed']['under']['picks']if x['player_id']=='4984')
        self.assertEqual(row['actual'],0)
        self.assertEqual(row['result'],'hit')
        self.assertEqual(row['original_native'],{'actual':None,'result':'unresolved'})
        self.assertEqual(row['key'],'pass_td')
        self.assertEqual(row['adjudication']['fact_kind'],'EXPLICIT_STAT_AND_PARTICIPATION')
        self.assertEqual(self.stats['4984']['stats'].get('pass_td'),None)
        self.assertEqual(self.stats['4984']['stats']['pass_int'],2)

    def test_missing_field_and_current_out_never_create_zero_or_dnp(self):
        who=next(x for x in self.archive['players']if x['id']=='6801')
        pick={'key':'rec_yd','line':66.5}
        for entry in (None,{'injury':'Out','stats':{}}, {'stats':{'gp':0}}):
            value,result,_,proof=attribution.adjudicate(self.archive,who,pick,'over',entry,{'cases':{}})
            self.assertIsNone(value);self.assertEqual(result,'unresolved');self.assertIsNone(proof)

    def test_explicit_recap_dnp_is_not_zero_miss_or_venue_void(self):
        row=next(x for x in self.report['displayed']['over']['picks']if x['player_id']=='6801')
        self.assertEqual(row['result'],'dnp');self.assertIsNone(row['actual'])
        self.assertEqual(row['original_native']['result'],'unresolved')
        self.assertEqual(row['adjudication']['source_pointer'],'/article/story')
        self.assertEqual(row['settlement_status'],'STATISTICAL_ONLY_NOT_VENUE_VERIFIED')
        self.assertNotIn('void',row['result'])

    def test_native_participation_contradiction_is_visible_conflict(self):
        who=next(x for x in self.archive['players']if x['id']=='6801')
        value,result,_,proof=attribution.adjudicate(self.archive,who,{'key':'rec_yd','line':66.5},'over',
            {'stats':{'gp':1,'rec_yd':10}},self.evidence)
        self.assertIsNone(value);self.assertEqual(result,'unresolved')
        self.assertEqual(proof['state'],'CONFLICT_PLAYED_VS_DNP')

    def test_wrong_team_or_role_cannot_reuse_qualified_zero(self):
        who=deepcopy(next(x for x in self.archive['players']if x['id']=='4984'))
        for field,value in (('team','NE'),('pos','WR')):
            changed=dict(who,**{field:value})
            with self.assertRaisesRegex(ValueError,'ADJUDICATION_ROLE_TEAM_IDENTITY'):
                attribution.adjudicate(self.archive,changed,{'key':'pass_td','line':1.5},'under',self.stats['4984'],self.evidence)

    def test_known_conflicting_value_is_not_overwritten(self):
        who=next(x for x in self.archive['players']if x['id']=='4984')
        value,result,old,proof=attribution.adjudicate(self.archive,who,{'key':'pass_td','line':1.5},'under',
            {'stats':{'gp':1,'pass_td':2}},self.evidence)
        self.assertEqual(old,{'actual':2,'result':'miss'})
        self.assertIsNone(value);self.assertEqual(result,'unresolved')
        self.assertEqual(proof['state'],'CONFLICT_NATIVE_VS_REVIEWED')

    def test_model_provenance_stays_row_scoped_and_unknowns_remain_unknown(self):
        h=self.report['archive_history']
        self.assertEqual(len(h['rows']),204)
        self.assertEqual(h['model_counts'],{'sleeper-matchup-classic-presence-strict-v2':94,
            'sleeper-matchup-classic-fg-identity-v1':20,'original_sleeper_matchup_baseline':2,'UNKNOWN_NOT_RETAINED':88})
        self.assertEqual(sum(r['model_version']is None for r in h['rows']),88)
        self.assertTrue(all(r['selector_version']=='UNKNOWN_NOT_RETAINED'for r in h['rows']))
        self.assertTrue(all(r['model_version']=='sleeper-matchup-classic-presence-strict-v2'for side in self.report['displayed'].values()for r in side['picks']))

    def test_versioned_totals_keep_original_and_corrected_denominators_separate(self):
        h=self.report['archive_history']
        self.assertEqual((h['original_totals']['over']['hit'],h['original_totals']['over']['miss'],h['original_totals']['over']['unresolved']),(49,47,7))
        self.assertEqual((h['original_totals']['under']['hit'],h['original_totals']['under']['miss'],h['original_totals']['under']['unresolved']),(60,40,1))
        self.assertEqual((h['corrected_totals']['under']['hit'],h['corrected_totals']['under']['miss'],h['corrected_totals']['under']['unresolved']),(61,40,0))
        self.assertEqual(sum(x['original']!=x['corrected']for x in h['rows']),1)

    def test_original_first_six_is_a_distinct_fixed_pregame_ticket(self):
        ticket=self.report['first_six']
        self.assertEqual([x['name']for x in ticket['ordered_legs']],['Michael Penix Jr.','Patrick Mahomes','Joe Burrow','Joe Milton','CeeDee Lamb','Jordan Love'])
        self.assertEqual([x['line']for x in ticket['ordered_legs']],[32.5,33.5,37.5,32.5,7.5,267.5])
        self.assertEqual([x['actual']for x in ticket['ordered_legs']],[21,29,19,15,7,198])
        self.assertEqual(ticket['tally']['hit'],6);self.assertEqual(ticket['ticket_result'],'hit')
        self.assertEqual(ticket['hosted_publication_proof']['published_head'],'6815eaa3e3b57eacc4833f43a5710c7bc09d49a5')
        self.assertLess(attribution.instant(ticket['hosted_publication_proof']['run_completed_at']),attribution.instant(ticket['earliest_kickoff']))
        self.assertNotEqual(ticket['ordered_legs'][0]['line'],next(x['line']for x in self.report['displayed']['under']['picks']if x['player_id']=='11559'))

    def test_publishing_cannot_mutate_old_forecasts_caches_or_grades(self):
        watched=['output/data/archive/2026_w12.json','output/data/track_record.json',
            'data/cache/stat-keys-presence-strict-v3/stats_2026_12.json','output/data/weekly-selected-rankings.json']
        before={name:(self.root/name).read_bytes()for name in watched}
        p=attribution.publish_report(self.root,self.report)
        body=(self.root/'output'/p['path']).read_bytes()
        self.assertEqual(hashlib.sha256(body).hexdigest(),p['sha256'])
        self.assertEqual(len(body),p['bytes'])
        self.assertEqual(p['ranking_sha256'],self.report['ranking_sha256'])
        for name,b in before.items():self.assertEqual((self.root/name).read_bytes(),b)
        self.assertEqual(attribution.publish_report(self.root,self.report),p)

    def test_changed_reviewed_evidence_bytes_fail_closed(self):
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary);p=root/attribution.EVIDENCE_PATH;p.parent.mkdir(parents=True)
            p.write_bytes((self.root/attribution.EVIDENCE_PATH).read_bytes()+b' ')
            with self.assertRaisesRegex(ValueError,'REVIEWED_ADJUDICATION_BYTES_CHANGED'):
                attribution.load_evidence(root)

    def test_final_event_validator_rejects_wrong_game_period_and_unfinished(self):
        case=attribution.CASES['allen_pass_td']
        game={'id':case['game_id'],'date':'2026-11-27T01:20Z','status':{'type':{'completed':True,'state':'post','detail':'Final'}},
              'competitors':[{'team':{'abbreviation':'BUF'}},{'team':{'abbreviation':'KC'}}]}
        value={'header':{'id':case['game_id'],'season':{'year':2026,'type':2},'week':12,'competitions':[game]}}
        attribution.final_header(value,case)
        for mutation in ('id','season','completed'):
            bad=deepcopy(value)
            if mutation=='id':bad['header']['id']='wrong'
            elif mutation=='season':bad['header']['season']['type']=1
            else:bad['header']['competitions'][0]['status']['type']['completed']=False
            with self.assertRaises(ValueError):attribution.final_header(bad,case)


if __name__=='__main__':unittest.main()
