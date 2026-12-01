"""Fictional weekly snapshots and source-proof tests; no NFL performance claim."""
import copy
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'pull')]
import weekly_comparison_v1 as w
import weekly_adaptive_overlay as o
import weekly_selected_rankings as r
from reliability import atomic_json

SOURCE='b'*40
NOW=w.instant('2026-12-02T14:10:00Z')


def fixture(root, count=6, generated='2026-12-02T14:08:00Z'):
    root=Path(root);(root/'config').mkdir(parents=True)
    (root/'config/weekly-comparison-v1.json').write_bytes((ROOT/'config/weekly-comparison-v1.json').read_bytes())
    players=[]
    for n in range(count):
        players.append(dict(id=f'fictional-{n}',name=f'Fictional {n}',game_id='fictional-game',team='AAA',opp='BBB',pos='WR',
            injury=None,games_this_season=4,snap_share=.8,proj_ppr=12,reference_model=r.PRESENCE_MODEL,
            props=[dict(key='rec',adj=3.,proj=3.,forecast_base=3.,forecast_base_source='provider_projection',
                mf=1.,mf_n=7,line=5.5,line_from='dk',lean='under',source='model',over=1,n=4,values=[])]))
    board=dict(season=2026,week=13,generated_at=generated,execution_model={'model':r.PRESENCE_MODEL},
        categories={'rec':{'lean':.3}},scoring={},games=[dict(id='fictional-game',home='AAA',away='BBB',state='pre',kickoff='2026-12-04T01:15:00Z')],players=players,picks={'over':[],'under':[]})
    (root/'output/data').mkdir(parents=True)
    # Deliberately preserve a noncanonical original byte representation.
    raw=json.dumps(board,indent=1).encode();(root/'output/data/week.json').write_bytes(raw)
    prepared=w.stamp(w.instant(generated)+timedelta(minutes=1));published=w.stamp(w.instant(prepared)+timedelta(seconds=1))
    doc=o.prepare_overlay(board,w.sha(raw),[],{},website_source_sha=SOURCE,prepared_at=prepared)
    ranking=r.prepare(board,w.sha(raw),doc,o.digest(doc),now=prepared,website_source_sha=SOURCE)
    r.write_public(ranking,root/'output/data',atomic_json,clock=lambda:published)
    return board,raw,ranking


class WeeklyReferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.board,self.raw,self.ranking=fixture(self.root)

    def capture(self,at=NOW):
        result=w.capture_reference(self.root,now=lambda:at)
        packet=w.read(self.root,result['packet_path'])[0] if 'packet_path'in result else None
        return result,packet

    def test_origin_fixed_before_future_games_and_records_both_timezones(self):
        cfg,_=w.registration(self.root);origin=w.origin_for(self.board,cfg)
        self.assertEqual(origin['input_cutoff_utc'],'2026-12-02T14:30:00Z')
        self.assertEqual(origin['issuance_deadline_utc'],'2026-12-02T16:00:00Z')
        self.assertEqual(origin['input_cutoff_local'],'2026-12-02T08:30:00-06:00')

    def test_actual_native_reference_and_fullboard_preserve_bytes_and_exact_base(self):
        result,p=self.capture()
        self.assertEqual(result['state'],'PENDING_PRIMARY_SERVER_PROOF')
        self.assertEqual(w.read(self.root,p['board']['path'])[1],self.raw)
        self.assertEqual(p['rows'][0]['raw_provider'],3.)
        self.assertEqual(p['rows'][0]['exact_base'],3.)
        self.assertEqual(p['rows'][0]['mf_n'],7)
        self.assertEqual(p['rows'][0]['source_observed_at'],None)
        self.assertEqual(p['reference_forecast_rows'],6)
        self.assertEqual(p['first_six']['state'],'FROZEN_PREGAME_TICKET')
        self.assertFalse(p['all_four_primary_acknowledged'])

    def test_preparation_and_late_origin_do_not_become_primary(self):
        result,_=self.capture(at=w.instant('2026-12-01T19:00:00Z'))
        self.assertEqual(result['state'],'PREPARATION_ONLY')
        self.assertFalse(list((self.root/'output/data').glob('weekly-comparison-v1/**/*.json')))
        # A stale old board is rejected instead of refreshed with a new clock.
        with self.assertRaisesRegex(ValueError,'BOARD_FRESHNESS'):
            self.capture(at=w.instant('2026-12-02T16:01:00Z'))

    def test_late_fresh_board_is_honestly_shadow(self):
        b=copy.deepcopy(self.board);b['generated_at']='2026-12-02T15:59:00Z'
        raw=w.canonical(b);(self.root/'output/data/week.json').write_bytes(raw)
        doc=o.prepare_overlay(b,w.sha(raw),[],{},website_source_sha=SOURCE,prepared_at='2026-12-02T16:00:00Z')
        ranking=r.prepare(b,w.sha(raw),doc,o.digest(doc),now='2026-12-02T16:00:00Z',website_source_sha=SOURCE)
        r.write_public(ranking,self.root/'output/data',atomic_json,clock=lambda:'2026-12-02T16:00:01Z')
        result,p=self.capture(at=w.instant('2026-12-02T16:01:00Z'))
        self.assertEqual(result['state'],'LATE_ORIGIN_SHADOW')

    def test_pre_cutoff_generated_clock_cannot_admit_post_cutoff_inputs(self):
        result,packet=self.capture(at=w.instant('2026-12-02T14:31:00Z'))
        self.assertEqual(result['state'],'LATE_ORIGIN_SHADOW')
        self.assertEqual(packet['input_available_not_after'],'2026-12-02T14:31:00Z')
        self.assertEqual(packet['rows'][0]['source_available_not_after'],'2026-12-02T14:31:00Z')
        self.assertIsNone(packet['original_forecast_issue_at'])

    def test_first_six_never_replaced_by_later_lists(self):
        result,p=self.capture();original=w.read(self.root,result['packet_path'])[1]
        board=copy.deepcopy(self.board);board['players'][0]['props'][0]['adj']=20.
        (self.root/'output/data/week.json').write_bytes(w.canonical(board))
        result2,p2=self.capture(at=w.instant('2026-12-02T14:20:00Z'))
        self.assertEqual(result2['state'],'REFERENCE_ALREADY_FROZEN')
        self.assertEqual(w.read(self.root,result['packet_path'])[1],original)
        self.assertEqual(p['first_six'],p2['first_six'])

    def test_insufficient_first_six_and_started_prefix_are_not_tickets(self):
        item=copy.deepcopy(self.ranking);item['picks']['under']=item['picks']['under'][:5]
        self.assertEqual(w.first_six(item,NOW)['state'],'NO_TICKET_INSUFFICIENT_PICKS')
        self.assertEqual(w.first_six(self.ranking,w.instant('2026-12-04T02:00:00Z'))['state'],'NO_TICKET_NOT_ORIGINAL_PREGAME')

    def test_unknown_fallback_base_never_recovered_by_rounded_division(self):
        b=copy.deepcopy(self.board);prop=b['players'][0]['props'][0]
        for key in ('proj','forecast_base','forecast_base_source'):prop.pop(key,None)
        prop.update(source='average',adj=3.14,mf=.999)
        row=w.reference_rows(b,NOW)[0]
        self.assertIsNone(row['exact_base']);self.assertIn('NOT_INFERRED',row['base_state'])

    def test_expected_all48_cells_keep_missing_owner_packets_visible(self):
        _,p=self.capture();report=w.expected_report(p)
        self.assertEqual(len(report['rows']),48)
        self.assertEqual(sum(x['state']=='MISSING_PACKET'for x in report['rows']),36)
        chart=next(x for x in report['rows']if x['owner']=='Website'and x['category']=='nick-chart-ppr-v1')
        self.assertEqual(chart['state'],'UNSUPPORTED_EXACT_CHART_CONTRACT')

    def test_server_proof_does_not_mutate_native_output_or_invent_exact_persistence(self):
        result,p=self.capture();before={x.relative_to(self.root).as_posix():x.read_bytes()for x in(self.root/'output').rglob('*')if x.is_file()}
        proofdir=self.root/'privateproof';times=iter([NOW+timedelta(seconds=1),NOW+timedelta(seconds=3)])
        def fetch(url,limit):return w.read(self.root,result['packet_path'])[1],{'Date':'Wed, 02 Dec 2026 14:10:02 GMT','Age':'0'}
        proof=w.seal_reference(self.root,result['packet_path'],'a'*40,proof_root=proofdir,fetch=fetch,now=lambda:next(times))
        self.assertEqual(proof['state'],'PRIMARY_COMMON_ORIGIN_WEBSITE')
        self.assertEqual(proof['persistence_not_after_utc'],'2026-12-02T14:10:03Z')
        after={x.relative_to(self.root).as_posix():x.read_bytes()for x in(self.root/'output').rglob('*')if x.is_file()}
        self.assertEqual(before,after)
        self.assertTrue((proofdir/proof['proof_path']).exists())

    def test_late_server_persistence_remains_late_even_if_original_issue_was_early(self):
        result,_=self.capture();times=iter([w.instant('2026-12-02T16:00:00Z'),w.instant('2026-12-02T16:00:02Z')])
        proof=w.seal_reference(self.root,result['packet_path'],'a'*40,proof_root=self.root/'proof',fetch=lambda u,l:(w.read(self.root,result['packet_path'])[1],{'Date':'Wed, 02 Dec 2026 16:00:00 GMT'}),now=lambda:next(times))
        self.assertEqual(proof['state'],'LATE_ORIGIN_SHADOW')

    def test_grading_preserves_zeros_unknowns_own_sides_and_frozen_ticket(self):
        _,p=self.capture();stats={who['id']:{'team':'AAA','opp':'BBB','stats':{'gp':1,'rec':0}}for who in self.board['players']}
        stats['fictional-0']['stats'].pop('rec')
        result=w.grade_reference(p,self.board,stats,{'fictional-game'})
        own=result['ordinary_margin']['rec']
        self.assertEqual((own['under']['wins'],own['under']['unknown'],own['combined']['decided']),(5,1,5))
        self.assertEqual(result['numerical']['rec']['unknown'],1)
        self.assertIsNone(result['first_six']['statistical_all_legs_hit'])
        self.assertEqual(result['selection_coverage']['under']['selected'],6)
        self.assertFalse(result['original_forecasts_changed'])

    def test_numerical_dnp_is_separate_from_unknown_and_never_zero_or_loss(self):
        _,packet=self.capture()
        stats={p['id']:dict(team='AAA',opp='BBB',stats={'gp':1,'rec':0})for p in self.board['players']}
        stats['fictional-0']=dict(team='AAA',opp='BBB',stats={'gp':0},participation_status='dnp',participation_source='qualified-native-status')
        result=w.grade_reference(packet,self.board,stats,{'fictional-game'})
        self.assertEqual((result['numerical']['rec']['decided'],result['numerical']['rec']['unknown'],result['numerical']['rec']['dnp']),(5,0,1))
        row=next(r for r in w.expected_report(packet,grading=result)['rows']if r['owner']=='Website'and r['category']=='rec')
        self.assertEqual((row['unknown'],row['dnp'],row['state']),(0,1,'GRADED_COMPLETE_WITH_DNP_EXCLUSIONS'))

    def test_symlink_and_wrong_server_body_rejected(self):
        result,_=self.capture()
        with self.assertRaisesRegex(ValueError,'IMMUTABLE_SERVER_READBACK'):
            w.seal_reference(self.root,result['packet_path'],'a'*40,proof_root=self.root/'proof',fetch=lambda u,l:(b'{}',{}),now=lambda:NOW)
        (self.root/'outside').symlink_to('/tmp')
        with self.assertRaisesRegex(ValueError,'SYMLINK'):w.immutable(self.root,'outside/wrong.json',{})


class StrengthShadowCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.board,_,_=fixture(self.root)
        (self.root/'docs/matchup-strength-v1').mkdir(parents=True)
        (self.root/'docs/matchup-strength-v1/PREREGISTRATION_V1.json').write_bytes((ROOT/'docs/matchup-strength-v1/PREREGISTRATION_V1.json').read_bytes())
        import classic_model_v3 as profile
        self.board['execution_model']['model']=profile.MODEL
        self.board['history_admission']=dict(schema_version=profile.HISTORY_VIEW,view_version=profile.HISTORY_VIEW+'-event-membership',source_index_sha256=profile.SOURCE_INDEX_SHA256)
        for who in self.board['players']:
            who['reference_model']=profile.MODEL
            who['props'][0].update(mf=1.1,adj=3.3,history_view_version=self.board['history_admission']['view_version'])
        cfg,_=w.registration(self.root);self.origin=w.origin_for(self.board,cfg)
        self.binding=dict(path='shared-original-board.json',sha256=w.digest(self.board),canonical_sha256=w.digest(self.board),bytes=len(w.canonical(self.board)))

    def capture(self):
        return w.capture_strength_shadow(self.root,self.board,self.binding,SOURCE,self.origin,now=lambda:NOW)

    def test_exact_three_arms_are_frozen_before_outcomes_without_mutating_control(self):
        before=w.canonical(self.board);result=self.capture();body=(self.root/result['path']).read_bytes();packet=json.loads(body)
        self.assertEqual([a['alpha']for a in packet['arms']],[0,.5,1])
        self.assertEqual([a['points'][0]['point']for a in packet['arms']],[3.,3.15,3.3])
        self.assertEqual(packet['arms'][2]['alpha1_point_and_selector_parity'],'PASS_ON_DECLARED_SUPPORTED_CONTROL')
        self.assertEqual(packet['arms'][2]['ranking_sha256'],packet['supported_control_ranking_sha256'])
        self.assertFalse(packet['outcome_join_performed']);self.assertFalse(packet['primary_activation'])
        self.assertEqual(packet['assessment_scope'],'FIRST_FOUR_REGISTERED_CALENDAR_ORIGINS')
        self.assertNotIn('players',packet);self.assertLessEqual(len(body),4<<20)
        self.assertEqual(w.canonical(self.board),before)
        self.assertEqual(result['sha256'],w.sha(body))

    def test_missing_explicit_base_is_withheld_even_with_provider_and_rounded_values(self):
        self.board['players'][0]['props'][0].pop('forecast_base')
        before=w.canonical(self.board);result=self.capture();packet=w.read(self.root,result['path'])[0]
        for arm in packet['arms']:
            self.assertEqual(arm['availability']['unavailable'],1)
            self.assertFalse(arm['points'][0]['available']);self.assertIsNone(arm['points'][0]['exact_base'])
        self.assertEqual(w.canonical(self.board),before)

    def test_uncorrected_early_and_started_controls_cannot_issue_strength_forecasts(self):
        self.board['execution_model']['model']=r.PRESENCE_MODEL
        self.assertEqual(self.capture()['state'],'UNAVAILABLE')
        self.assertFalse(list(self.root.glob('output/data/weekly-comparison-v1/**/strength-shadow/*.json')))
        import classic_model_v3 as profile
        self.board['execution_model']['model']=profile.MODEL
        self.board['games'][0]['state']='in'
        self.assertIn('PRESLATE',self.capture()['reason'])

    def test_alpha1_arithmetic_mismatch_does_not_force_a_forecast(self):
        self.board['players'][0]['props'][0]['adj']=4.9
        result=self.capture()
        self.assertEqual(result['state'],'UNAVAILABLE')
        self.assertIn('ALPHA1_DOES_NOT_REPRODUCE',result['reason'])

    def test_failed_shadow_helper_does_not_suppress_valid_native_reference(self):
        with patch.object(w,'capture_strength_shadow',side_effect=ValueError('WEEKLY_COMPARISON_FROZEN_STRENGTH_HELPER')):
            result=w.capture_reference(self.root,now=lambda:NOW)
        packet=w.read(self.root,result['packet_path'])[0]
        self.assertEqual(result['state'],'PENDING_PRIMARY_SERVER_PROOF')
        self.assertEqual(packet['strength_shadow']['state'],'BLOCKED')
        self.assertFalse(packet['strength_shadow']['primary_activation'])
        self.assertEqual(packet['reference_forecast_rows'],6)
        self.assertIn('cpu_seconds',packet['strength_shadow']['cost'])

    def frozen_context(self):
        binding=self.capture();document,body=w.read(self.root,binding['path'])
        packet=dict(schema_version=w.VERSION,season=2026,week=13,registration_id='fictional',execution_model=self.board['execution_model'],
            board=self.binding,strength_shadow=binding,rows=w.reference_rows(self.board,NOW),selection={'over':[],'under':[]},first_six=document['arms'][2]['first_six'])
        return packet,document,body,dict(packet_sha256=w.digest(packet),native_stats_sha256='a'*64,final_games_sha256='b'*64,qualified_final_games=['fictional-game'])

    def test_frozen_arm_grades_use_saved_points_own_lists_and_immutable_sources(self):
        packet,document,body,bindings=self.frozen_context();original=w.canonical(self.board)
        # A later native/control board cannot become the frozen arm's forecast.
        later=copy.deepcopy(self.board);later['players'][0]['props'][0]['adj']=999
        (self.root/'output/data/week.json').write_bytes(w.canonical(later))
        stats={p['id']:dict(team='AAA',opp='BBB',stats={'gp':1,'rec':0})for p in self.board['players']}
        stats['fictional-0']['stats'].pop('rec')
        result=w.grade_frozen_strength(self.root,packet,self.board,stats,{'fictional-game'},input_bindings=bindings)
        self.assertEqual(result['state'],'GRADED_FROZEN_POINTS')
        self.assertEqual(result['arms'][0]['numerical']['rec']['decided'],5)
        self.assertEqual(result['arms'][0]['numerical']['rec']['unknown'],1)
        self.assertEqual(result['arms'][0]['numerical']['rec']['mae'],3.)
        self.assertEqual(result['arms'][2]['numerical']['rec']['mae'],3.3)
        delta=next(x for x in result['same_case_numerical_contrasts']if x['candidate_alpha']==0 and x['category']=='rec')
        self.assertEqual(delta['decided'],5);self.assertAlmostEqual(delta['candidate_minus_control']['mae'],-.3)
        for measured,saved in zip(result['arms'],document['arms']):
            self.assertNotIn('event_probability',measured)
            self.assertEqual([p['player_id']for p in measured['full_selection']['top_under']['picks']],
                [p['player_id']for p in saved['ranking']['picks']['under']])
            self.assertEqual(measured['source_first_six'],saved['first_six'])
        self.assertEqual((self.root/packet['strength_shadow']['path']).read_bytes(),body)
        self.assertEqual(w.canonical(self.board),original)

    def test_nonfinal_frozen_strength_outcomes_remain_pending_not_zero(self):
        packet,_,_,bindings=self.frozen_context()
        stats={p['id']:dict(team='AAA',opp='BBB',stats={'gp':1,'rec':0})for p in self.board['players']}
        result=w.grade_frozen_strength(self.root,packet,self.board,stats,set(),input_bindings=bindings)
        self.assertEqual(result['state'],'PENDING_CONFIRMED_FINAL_OUTCOMES')
        for arm in result['arms']:
            self.assertEqual((arm['numerical']['rec']['decided'],arm['numerical']['rec']['unknown']),(0,6))
            self.assertIsNone(arm['numerical']['rec']['mae'])
            self.assertEqual(arm['selection_coverage']['under']['unknown_or_ungraded'],6)

    def test_own_frozen_membership_is_not_refilled_or_replaced_by_control(self):
        packet,document,body,bindings=self.frozen_context()
        original_path=packet['strength_shadow']['path']
        # A separate synthetic frozen policy fixture deliberately selected fewer
        # cases; grading must retain that list instead of reranking to capacity.
        document['arms'][0]['ranking']['picks']['under']=document['arms'][0]['ranking']['picks']['under'][1:]
        document['arms'][0]['first_six']=w.first_six(document['arms'][0]['ranking'],NOW)
        changed=w.canonical(document);path='output/data/weekly-comparison-v1/2026/w13/strength-shadow/'+w.sha(changed)+'.json'
        w.immutable_body(self.root,path,changed)
        packet['strength_shadow'].update(path=path,sha256=w.sha(changed),bytes=len(changed))
        bindings['packet_sha256']=w.digest(packet)
        stats={p['id']:dict(team='AAA',opp='BBB',stats={'gp':1,'rec':0})for p in self.board['players']}
        result=w.grade_frozen_strength(self.root,packet,self.board,stats,{'fictional-game'},input_bindings=bindings)
        self.assertEqual([a['selection_coverage']['under']['selected']for a in result['arms']],[5,6,6])
        self.assertEqual(result['arms'][0]['first_six']['state'],'NO_TICKET_INSUFFICIENT_PICKS')
        self.assertEqual((self.root/original_path).read_bytes(),body)

    def test_frozen_grade_rejects_changed_shadow_bytes(self):
        packet,_,_,bindings=self.frozen_context()
        (self.root/packet['strength_shadow']['path']).write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'SOURCE_BINDING'):
            w.grade_frozen_strength(self.root,packet,self.board,{},set(),input_bindings=bindings)


class AnytimeProbabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.board,_,_=fixture(self.root)
        captured=w.capture_reference(self.root,now=lambda:NOW)
        self.packet=w.read(self.root,captured['packet_path'])[0]
        for who in self.board['players']:
            who['props'].append(dict(key='anytime_td',td_chance=.4,adj=None,line=.5,source='fixed',proj=.5))
        self.packet['rows']=w.reference_rows(self.board,NOW)
        self.packet['board']['canonical_sha256']=w.digest(self.board)

    def entry(self,pid,components,**overrides):
        body={'gp':1,**components}
        original=dict(player_id=pid,team='AAA',opponent='BBB',position='WR',stats=copy.deepcopy(body))
        body['_presence']=dict(version=w.scoring.PRESENCE_VERSION,kind='actual',original_row=original,
            source_context=dict(adapter='sleeper-week-stats-v1',season=2026,week=13,observed_at_utc='2026-12-05T18:00:00Z'))
        return dict(team='AAA',opp='BBB',pos='WR',stats=body,**overrides)

    def test_partial_positive_and_complete_zero_differ_from_missing_components(self):
        stats={'fictional-0':self.entry('fictional-0',{'rush_td':1}),
               'fictional-1':self.entry('fictional-1',{'rush_td':0,'rec_td':0}),
               'fictional-2':self.entry('fictional-2',{}),
               'fictional-3':self.entry('fictional-3',{'rush_td':0}),
               'fictional-4':self.entry('fictional-4',{'rec_td':1})}
        result=w.grade_reference(self.packet,self.board,stats,{'fictional-game'})
        event=result['event_probability']['anytime_td']
        self.assertEqual((event['decided'],event['unknown'],event['dnp']),(3,3,0))
        self.assertAlmostEqual(event['brier'],(.6**2+.4**2+.6**2)/3)
        self.assertAlmostEqual(event['actual_event_rate'],2/3)
        self.assertNotIn('anytime_td',result['numerical'])
        self.assertNotIn('anytime_td',result['strict_direction'])
        self.assertNotIn('anytime_td',result['ordinary_margin'])
        self.assertFalse(event['offered_no_market_invented'])
        report=w.expected_report(self.packet,grading=result)
        cell=next(x for x in report['rows']if x['owner']=='Website'and x['category']=='anytime_td')
        self.assertEqual((cell['decided'],cell['unknown'],cell['measured_product']),(3,3,'EVENT_PROBABILITY'))

    def test_not_final_dnp_and_identity_role_source_conflicts_are_distinct(self):
        entries={p['id']:self.entry(p['id'],{'rush_td':0,'rec_td':0})for p in self.board['players']}
        pending=w.grade_anytime_probability(self.packet,self.board,entries,set())
        self.assertEqual(pending['decided'],0)
        self.assertTrue(all(x['status']=='NOT_CONFIRMED_FINAL'for x in pending['records']))
        entries['fictional-0']=self.entry('fictional-0',{'gp':0,'rush_td':0,'rec_td':0},participation_status='dnp',participation_source='qualified-native-status')
        entries['fictional-1']['team']='BBB'
        entries['fictional-2'].pop('pos');entries['fictional-2']['stats']['_presence']['original_row'].pop('position')
        entries['fictional-3']['stats']['_presence']['source_context']['adapter']='unregistered-source'
        entries['fictional-4']['participation_status']='dnp';entries['fictional-4']['participation_source']='qualified-native-status'
        entries['fictional-5']['stats']['_presence']['original_row']['player_id']='another-player'
        event=w.grade_anytime_probability(self.packet,self.board,entries,{'fictional-game'})
        self.assertEqual((event['decided'],event['unknown'],event['dnp']),(0,5,1))
        statuses=[r['status']for r in event['records']]
        self.assertEqual(statuses,['DNP','SOURCE_OR_IDENTITY_CONFLICT','OUTCOME_ROLE_UNAVAILABLE',
            'QUALIFIED_NATIVE_SOURCE_BINDING_UNAVAILABLE','PARTICIPATION_UNRESOLVED_OR_CONFLICTING','SOURCE_OR_IDENTITY_CONFLICT'])

    def test_probability_endpoints_preserve_infinite_proper_scores_without_clipping(self):
        event_rows=[r for r in self.packet['rows']if r['native_category']=='anytime_td']
        for row,p in zip(event_rows,(0.,1.,0.,1.,-.1,1.1)):row['forecast_value']=p
        entries={p['id']:self.entry(p['id'],{'rush_td':1 if i in (0,3) else 0,'rec_td':0})for i,p in enumerate(self.board['players'])}
        event=w.grade_anytime_probability(self.packet,self.board,entries,{'fictional-game'})
        self.assertEqual((event['available'],event['unavailable'],event['decided']),(4,2,4))
        self.assertEqual(event['infinite_log_loss_count'],2)
        self.assertIsNone(event['log_loss']);self.assertEqual(event['log_loss_state'],'INFINITE')
        self.assertEqual(event['brier'],.5)
        self.assertEqual([x['log_loss']for x in event['records'][:4]],[None,None,0.,0.])
        self.assertEqual(w.canonical(event),w.canonical(json.loads(w.canonical(event))))


class EarlyAndGradingHookTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.board,_,_=fixture(self.root,generated='2026-12-01T19:06:00Z')

    def receipt(self):
        pointer,_=r.read_public(self.root/'output/data');bindings=[]
        for path in ('output/data/week.json','output/data/weekly-selected-rankings.json','output/data/'+pointer['path']):
            body=(self.root/path).read_bytes()
            bindings.append(dict(path=path,sha256=w.sha(body),bytes=len(body),commit='e'*40,readback_completed_at='2026-12-01T19:09:00Z',
                read_method='GIT_FETCH_SHOW',repository_url='https://github.com/NickNicky19/nicks-expert-nfl-picks.git',
                git_blob_sha1=w.hashlib.sha1(b'blob '+str(len(body)).encode()+b'\0'+body).hexdigest()))
        return dict(published_input_commit='e'*40,workflow_run=dict(id=123,repository='NickNicky19/nicks-expert-nfl-picks',path='.github/workflows/hourly.yml',conclusion='success',source_head=SOURCE,completed_at='2026-12-01T19:08:00Z'),bindings=bindings)

    def test_actual_early_capture_never_occupies_common_reference(self):
        result=w.capture_early_reference(self.root,self.root,source_receipt=self.receipt(),now=lambda:w.instant('2026-12-01T19:10:00Z'))
        self.assertEqual(result['state'],'EARLY_ORIGIN_SHADOW')
        self.assertEqual(result['reference_forecast_rows'],6)
        self.assertFalse((self.root/'output/data/weekly-comparison-v1/2026/w13/REFERENCE.json').exists())
        packet=w.read(self.root,result['packet_path'])[0]
        self.assertEqual(packet['original_board_generated_at'],'2026-12-01T19:06:00Z')
        self.assertIsNone(packet['original_forecast_issue_at'])
        self.assertEqual(packet['comparison_packet_issued_at'],'2026-12-01T19:10:00Z')
        with self.assertRaisesRegex(ValueError,'BODY_RECEIPT'):
            bad=self.receipt();bad['bindings'][0]['sha256']='f'*64
            w.capture_early_reference(self.root,self.root,source_receipt=bad,now=lambda:w.instant('2026-12-01T19:10:00Z'))

    def test_cache_only_grade_hook_preserves_unqualified_final_and_append_only_versions(self):
        result=w.capture_early_reference(self.root,self.root,source_receipt=self.receipt(),now=lambda:w.instant('2026-12-01T19:10:00Z'))
        pending=w.grade_saved_references(self.root,now=lambda:w.instant('2026-12-05T19:00:00Z'))
        self.assertEqual(pending['pending'][0]['state'],'QUALIFIED_NATIVE_OUTCOME_BODY_UNAVAILABLE')
        cache=self.root/'data/cache/stat-keys-presence-strict-v3/stats_2026_13.json';cache.parent.mkdir(parents=True)
        stats={p['id']:dict(player_id=p['id'],season=2026,week=13,game_id='fictional-game',team='AAA',pos='WR',stats={'rec':0.,'gp':1.})for p in self.board['players']}
        cache.write_bytes(w.canonical(stats))
        current=copy.deepcopy(self.board);current['games'][0]['state']='post'
        (self.root/'output/data/week.json').write_bytes(w.canonical(current))
        unconfirmed=w.grade_saved_references(self.root,now=lambda:w.instant('2026-12-05T19:00:00Z'))
        first=w.read(self.root,unconfirmed['grade_paths'][0])[0]
        self.assertEqual(first['numerical']['rec']['decided'],0)
        current['games'][0]['completed']=True
        (self.root/'output/data/week.json').write_bytes(w.canonical(current))
        confirmed=w.grade_saved_references(self.root,now=lambda:w.instant('2026-12-05T19:00:00Z'))
        second=w.read(self.root,confirmed['grade_paths'][0])[0]
        self.assertEqual(second['numerical']['rec']['decided'],6)
        self.assertNotEqual(unconfirmed['grade_paths'],confirmed['grade_paths'])
        self.assertTrue((self.root/unconfirmed['grade_paths'][0]).exists())
        report=w.read(self.root,confirmed['expected_paths'][0])[0]
        self.assertEqual(next(x for x in report['rows']if x['owner']=='Website'and x['category']=='rec')['state'],'GRADED_COMPLETE')


class FutureProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.inputs=self.root/'native';(self.inputs/'output/data').mkdir(parents=True)
        self.future=dict(season=2026,from_week=13,players={'p1':[{'w':13,'opp':'BBB','st':{'rec':0.,'rec_yd':2.4}}]},meta={'p1':['Fictional One','WR','AAA','Out']},byes={})
        self.teams=dict(season=2026,week=12,generated_at='2026-12-01T19:00:00Z',schedule=[dict(w=13,id='fictional-event',kickoff='2026-12-04T01:15Z',state='pre',home='AAA',away='BBB')],teams={})
        self.at=w.instant('2026-12-01T19:10:00Z');self.published='a'*40
        self.run=dict(id=123,repository={'full_name':'NickNicky19/nicks-expert-nfl-picks'},path='.github/workflows/hourly.yml',head_branch='main',event='workflow_dispatch',status='completed',conclusion='success',head_sha='b'*40,created_at='2026-12-01T19:00:00Z',run_started_at='2026-12-01T19:00:01Z',updated_at='2026-12-01T19:06:00Z',html_url='https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/123')
        self.commit=dict(sha=self.published,parents=[{'sha':'b'*40}],committer={'name':'github-actions[bot]','date':'2026-12-01T19:05:00Z'})
        self.store()

    def store(self):
        for name,data in [('future',self.future),('teams',self.teams)]:
            (self.inputs/f'output/data/{name}.json').write_bytes(w.canonical(data))

    def fetch(self,url,limit):
        if '/actions/runs/'in url:return w.canonical(self.run)
        if '/git/commits/'in url:return w.canonical(self.commit)
        name='future'if'/future.json?'in url else'teams'
        return(self.inputs/f'output/data/{name}.json').read_bytes()

    def issue(self):
        return w.capture_future_provider_reference(self.root,self.inputs,self.published,123,fetch=self.fetch,now=lambda:self.at)

    def test_actual_provider_zero_and_out_status_are_forecasts_not_outcomes(self):
        result=self.issue();packet=w.read(self.root,result['packet_path'])[0]
        rec=next(x for x in packet['rows']if x['category']=='rec')
        self.assertEqual(rec['forecast_value'],0.)
        self.assertIsNone(rec['outcome']);self.assertIsNone(rec['line']);self.assertEqual(packet['actual_offers'],0)
        self.assertEqual(packet['lane'],'EARLY_ORIGIN_SHADOW')
        self.assertEqual(packet['issued_at'],'2026-12-01T19:10:00Z')
        self.assertEqual(packet['source_observed_not_after'],'2026-12-01T19:06:00Z')
        self.assertFalse(packet['primary_activation']);self.assertFalse(result['published'])

    def test_stale_native_input_cannot_be_reissued_as_fresh(self):
        self.at=w.instant('2026-12-01T22:00:00Z')
        with self.assertRaisesRegex(ValueError,'SOURCE_AGE'):self.issue()

    def test_future_server_proof_is_separate_immutable_shadow_evidence(self):
        issued=self.issue();before=(self.root/issued['packet_path']).read_bytes();calls=[]
        def fetch(url,limit):
            calls.append(url)
            return before,{'Date':'Tue, 01 Dec 2026 19:11:00 GMT','Age':'0'}
        proof=w.seal_future_provider_reference(self.root,issued['packet_path'],'d'*40,proof_root=self.root/'proofs',fetch=fetch,now=lambda:w.instant('2026-12-01T19:11:01Z'))
        self.assertEqual(len(calls),1)
        self.assertEqual(proof['state'],'DELIVERED_EARLY_ORIGIN_SHADOW_FORECAST_ONLY')
        self.assertTrue(proof['persisted_before_expiry']);self.assertFalse(proof['primary_common_comparison'])
        self.assertEqual((self.root/issued['packet_path']).read_bytes(),before)
        self.assertTrue((self.root/'proofs'/proof['proof_path']).is_file())

    def test_readable_expired_future_packet_does_not_become_current(self):
        issued=self.issue();body=(self.root/issued['packet_path']).read_bytes()
        proof=w.seal_future_provider_reference(self.root,issued['packet_path'],'d'*40,proof_root=self.root/'proofs',
            fetch=lambda *_:(body,{'Date':'Tue, 01 Dec 2026 22:00:00 GMT'}),now=lambda:w.instant('2026-12-01T22:00:01Z'))
        self.assertEqual(proof['state'],'READABLE_EXPIRED_FORECAST_ONLY')
        self.assertFalse(proof['persisted_before_expiry'])

    def test_wrong_opponent_or_missing_supported_identity_produces_no_fake_packet(self):
        self.future['players']['p1'][0]['opp']='CCC';self.store()
        with self.assertRaisesRegex(ValueError,'NO_SUPPORTED_FORECASTS'):self.issue()
        self.future['players']['p1'][0]['opp']='BBB';self.future['meta']={};self.store()
        with self.assertRaisesRegex(ValueError,'NO_SUPPORTED_FORECASTS'):self.issue()

    def test_input_commit_must_bind_actual_completed_native_run(self):
        self.commit['parents']=[{'sha':'c'*40}]
        with self.assertRaisesRegex(ValueError,'COMMIT_RUN_BINDING'):self.issue()

    def test_postgame_status_never_becomes_future_query(self):
        self.teams['schedule'][0]['state']='post';self.store()
        with self.assertRaisesRegex(ValueError,'NO_FUTURE_GAMES'):self.issue()

    def test_later_native_future_horizon_is_not_relabelled_as_earlier_week(self):
        self.future['players']['p1'][0]['w']=14
        self.teams['schedule'].append(dict(self.teams['schedule'][0],w=14,id='other-future',kickoff='2026-12-11T01:15Z'))
        self.store();issued=self.issue();packet=w.read(self.root,issued['packet_path'])[0]
        self.assertEqual(packet['week'],14);self.assertEqual(packet['unsupported_earlier_schedule_weeks'],[13])


if __name__=='__main__':unittest.main()
