"""Fictional software fixtures for the frozen three-strength study."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'tools'),str(Path(__file__).resolve().parents[1]/'pull')]
import matchup_strength_study_v1 as m
import weekly_adaptive_overlay as o
import weekly_selected_rankings as r

NOW='2031-10-24T12:00:00Z'
NEXT='2031-10-25T18:00:00Z'
SOURCE='b'*40


def board():
    rows=[]
    for pid,gid,base,factor in [('a','game-a',10,1.25),('b','game-b',20,.75)]:
        rows.append(dict(id=pid,name='Fictional'+pid,pos='QB',team='AAA',opp='BBB',game_id=gid,
            injury=None,games_this_season=6,snap_share=.75,proj_ppr=20,
            reference_model=r.PRESENCE_MODEL,props=[dict(key='pass_cmp',source='model',proj=base,forecast_base=base,
                forecast_base_source='provider_projection',mf=factor,mf_n=5,adj=round(base*factor,2),
                line=12.5,line_from='dk',over=2,n=6,values=[])]))
    return dict(season=2031,week=7,generated_at=NOW,execution_model={'model':r.PRESENCE_MODEL},
        players=rows,categories=deepcopy(m.scoring.CATEGORIES),picks={'over':[],'under':[]},
        games=[dict(id='game-a',kickoff='2031-10-25T17:00:00Z',state='pre',home='AAA',away='BBB'),
               dict(id='game-b',kickoff='2031-10-26T17:00:00Z',state='pre',home='AAA',away='BBB')])


class StrengthTests(unittest.TestCase):
    def test_exact_three_settings_half_movement_and_native_round(self):
        self.assertEqual(m.alpha_factor(1.2,0),1)
        self.assertEqual(m.alpha_factor(1.2,.5),1.1)
        self.assertEqual(m.alpha_factor(.8,.5),.9)
        self.assertEqual(m.alpha_forecast(20,1.2,.5),22)
        self.assertEqual(m.alpha_forecast(2.675,1,1),round(2.675,2))
        for alpha in (True,-1,.25,1.5,2):
            with self.assertRaises(ValueError):m.alpha_factor(1,alpha)
        for factor in (.5,1.5,1.1234,float('nan'),True):
            with self.assertRaises(ValueError):m.alpha_factor(factor,.5)

    def test_never_divides_adjusted_by_factor_for_missing_base(self):
        prop=dict(source='average',adj=7.5,mf=.75,n=2)
        self.assertEqual(m.exact_base(prop,2031),(None,'UNAVAILABLE_EXACT_BASE'))
        b=board();b['players'][0]['props'][0]=dict(prop,key='pass_cmp',line=12.5,line_from='dk')
        changed,records=m.strength_board(b,0)
        self.assertIsNone(changed['players'][0]['props'][0]['adj'])
        self.assertFalse(records[0]['available'])
        self.assertEqual(b['players'][0]['props'][0]['adj'],7.5)

    def test_exact_saved_history_base_and_zero_are_supported_but_incomplete_is_not(self):
        prop=dict(source='average',n=2,values=[{'s':2031,'v':0},{'s':2031,'v':0}])
        self.assertEqual(m.exact_base(prop,2031),(0,'reconstructed_exact_saved_history_values'))
        prop['n']=3;self.assertIsNone(m.exact_base(prop,2031)[0])
        prop['forecast_base']=float('nan')
        with self.assertRaises(ValueError):m.exact_base(prop,2031)

    def test_alpha1_reproduces_declared_control_and_originals_are_immutable(self):
        b=board();original=deepcopy(b);result,available=m.strength_board(b,1)
        self.assertEqual(result,b)
        self.assertTrue(all(x['available']for x in available))
        m.strength_board(b,0);self.assertEqual(b,original)
        b['players'][0]['props'][0]['adj']=99
        with self.assertRaisesRegex(ValueError,'ALPHA1_DOES_NOT_REPRODUCE'):m.strength_board(b,1)

    def test_real_lines_fixed_ours_line_changes_under_same_rule(self):
        b=board();result,_=m.strength_board(b,0)
        self.assertEqual(result['players'][0]['props'][0]['line'],12.5)
        b['players'][0]['props'][0]['line_from']='ours'
        result,_=m.strength_board(b,0)
        self.assertEqual(result['players'][0]['props'][0]['line'],10.5)
        self.assertIsNone(result['players'][0]['props'][0]['lean'])

    def test_native_zero_and_unknown_are_not_merged(self):
        b=board();stats={'a':dict(team='AAA',opp='BBB',stats={'gp':1,'pass_cmp':0}),
                         'b':dict(team='AAA',opp='BBB',stats={'gp':1})}
        result=m.evaluate_board(b,stats,alpha=1,control_version='fictional-control')
        cat=result['categories']['pass_cmp']
        self.assertEqual(cat['coverage']['available_forecasts'],2)
        self.assertEqual(cat['numerical']['decided'],1)
        self.assertEqual(cat['coverage']['unknown_numerical_outcomes'],1)
        self.assertEqual(result['rows'][0]['outcome'],0)
        self.assertIsNone(result['rows'][1]['outcome'])
        self.assertEqual(cat['own_sides']['strict']['over']['unknown'],1)

    def test_negative_count_base_is_invalid_but_signed_yards_are_not_clamped(self):
        b=board();b['players'][0]['props'][0].update(forecast_base=-1,proj=-1,adj=-1.25)
        variant,records=m.strength_board(b,0)
        self.assertIsNone(variant['players'][0]['props'][0]['adj'])
        self.assertEqual(records[0]['state'],'INVALID_NEGATIVE_COUNT_BASE')
        b['players'][0]['props'][0]['key']='rush_yd'
        variant,records=m.strength_board(b,0)
        self.assertEqual(variant['players'][0]['props'][0]['adj'],-1)
        self.assertTrue(records[0]['available'])

    def test_actual_selector_alpha1_value_and_policy_parity(self):
        b=board();doc=o.prepare_overlay(b,o.digest(b),[],{},website_source_sha=SOURCE,prepared_at=NOW)
        direct=r.prepare(b,o.digest(b),doc,o.digest(doc),now=NOW,website_source_sha=SOURCE)
        result=m.replay_strength_batches([dict(board=b,decision_at=NOW,complete_board=True)],alpha=1,website_source_sha=SOURCE)[0]
        self.assertEqual(result['ranking'],direct)
        self.assertIn('COUNTERFACTUAL',result['lane'])
        self.assertEqual(result['raw_ranker_result_sha256'],o.digest(direct))

    def test_corrected_control_uses_its_own_exact_history_and_provider_bases(self):
        b=board();b['players'][1]['props'][0]['source']='average'
        native={w:{pid:dict(team='AAA',opp='BBB',stats={'gp':1,'pass_cmp':value})
                   for pid,value in [('a',0 if w==1 else 10),('b',0 if w==1 else 4)]}
                for w in (1,2)}
        before=deepcopy(b)
        corrected,diff,mx=m.corrected_proxy_control(b,native,decision_at=NOW,input_binding={'source':'fixture'})
        self.assertEqual(corrected['players'][0]['props'][0]['forecast_base'],10)
        self.assertEqual(corrected['players'][1]['props'][0]['forecast_base'],2)
        self.assertEqual(corrected['players'][0]['props'][0]['n'],2)
        self.assertEqual(corrected['players'][0]['props'][0]['values'][0]['v'],0)
        self.assertEqual(m.strength_board(corrected,1)[0],corrected)
        self.assertEqual(b,before)
        self.assertTrue(all(x['eligible_prior_games']==2 for x in diff))
        self.assertIn('PROXY',corrected['counterfactual_control']['cohort'])
        native[7]=native[1]
        with self.assertRaisesRegex(ValueError,'ONLY_PRIOR_WEEK_INPUTS'):
            m.corrected_proxy_control(b,native,decision_at=NOW,input_binding={})

    def test_each_alpha_owns_earlier_started_picks_not_incumbent_slots(self):
        b=board();later=deepcopy(b);later['games'][0]['state']='in'
        prop=later['players'][0]['props'][0];prop.update(forecast_base=100,proj=100,adj=125)
        later['picks']={'under':[{'player_id':'b','adj':999}],'over':[]}
        batches=[dict(board=b,decision_at=NOW,complete_board=True),dict(board=later,decision_at=NEXT,complete_board=True)]
        zero=m.replay_strength_batches(batches,alpha=0,website_source_sha=SOURCE)
        one=m.replay_strength_batches(batches,alpha=1,website_source_sha=SOURCE)
        self.assertEqual(zero[0]['ranking']['picks']['under'][0]['player_id'],'a')
        self.assertEqual(zero[1]['ranking']['picks']['under'][0]['adj'],10)
        self.assertEqual(zero[1]['ranking']['picks']['under'][0]['selected_at'],NOW)
        self.assertEqual(one[0]['ranking']['picks']['under'],[])
        self.assertEqual(one[1]['ranking']['picks']['under'],[])
        self.assertTrue(zero[1]['ranking']['frozen_proofs'])
        self.assertEqual(later['players'][0]['props'][0]['adj'],125)

    def test_final_board_cannot_supply_missing_preslate_history(self):
        b=board();b['games'][0]['state']='post'
        with self.assertRaisesRegex(ValueError,'MISSING_EARLIER_STARTED_GAME_SLOTS'):
            m.replay_strength_batches([dict(board=b,decision_at=NEXT,complete_board=True)],alpha=0,website_source_sha=SOURCE)
        with self.assertRaises(ValueError):m.replay_strength_batches([dict(board=board(),decision_at=NOW)],alpha=0,website_source_sha=SOURCE)

    def test_first_six_is_exact_ordered_under_prefix_or_no_ticket(self):
        ranking={'prepared_at':NOW,'picks':{'over':[],'under':[{'id':str(i)}for i in range(8)]}}
        result=m.first_six(ranking,side='under')
        self.assertEqual(result['ordered_legs'],ranking['picks']['under'][:6])
        self.assertEqual(result['status'],'FROZEN_SIX')
        self.assertEqual(m.first_six(ranking,side='over')['status'],'INSUFFICIENT_PICKS_NO_TICKET')
        with self.assertRaises(ValueError):m.first_six(ranking,side='best-winning-side')

    def test_paired_game_error_uncertainty_and_offer_direction_disagreements(self):
        rows=[dict(game_id='g1',player_id='a',category='rec',prediction=0,outcome=1,line=.5,line_from='dk',
                   strict_grade='miss',strict_direction='under'),
              dict(game_id='g2',player_id='b',category='rec',prediction=2,outcome=0,line=.5,line_from='dk',
                   strict_grade='miss',strict_direction='over')]
        candidate=deepcopy(rows);candidate[0].update(prediction=2,strict_grade='hit',strict_direction='over');candidate[1]['prediction']=1
        numeric=m.paired_game_uncertainty(rows,candidate)
        self.assertEqual(numeric['difference_candidate_minus_control'],-.5)
        self.assertEqual(numeric['games'],2)
        repeats=m.paired_game_uncertainty(rows+rows,candidate+candidate)
        self.assertEqual(repeats['paired_cases'],2)
        self.assertEqual(repeats['duplicate_offer_views_not_independent'],{'control':2,'candidate':2})
        policy=m.paired_policy_uncertainty(rows,candidate)
        self.assertEqual(policy['candidate_only_correct'],1)
        self.assertEqual(policy['side_disagreements'],1)
        self.assertEqual(policy['accuracy_difference_candidate_minus_control'],.5)
        with self.assertRaises(ValueError):m.paired_policy_uncertainty(rows+rows,candidate)
        self.assertIsNone(m.paired_game_uncertainty(rows[:1],candidate[:1])['lower'])


if __name__=='__main__':unittest.main()
