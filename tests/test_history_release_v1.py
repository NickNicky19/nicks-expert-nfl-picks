"""Fictional versioned-source/capture checks; no NFL accuracy claim."""
from copy import deepcopy
import hashlib
import gzip
import json
import subprocess
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
import os
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import classic_build_pair_v1 as pair
import classic_model_v2 as old
import classic_model_v3 as corrected
import reliability
import classic_failure_v1 as failure
import publication_guard_v1 as publication_guard
import weekly_public_feed as public_feed
import weekly_selected_rankings as ranking


class VersionedHistoryReleaseTests(unittest.TestCase):
    def test_old_source_registration_is_not_mutated(self):
        self.assertEqual(old.MODEL, 'sleeper-matchup-classic-presence-strict-v2')
        self.assertEqual(old.ENGINE['pull/build.py'], 'b83126080149f2f0705682d1c0be0a8ee87610ebb0a88cd57b94b8a82b63ad73')
        self.assertEqual(old.CACHE, 'stat-keys-presence-strict-v3')
        self.assertEqual(corrected.CACHE, old.CACHE)
        self.assertNotEqual(corrected.MODEL, old.MODEL)
        self.assertNotEqual(corrected.CAPTURE, old.CAPTURE)
        self.assertEqual(corrected.HISTORY_VIEW, 'verified-history-admission-v1')

    def test_only_explicit_known_profile_selection_is_allowed(self):
        self.assertIs(pair.execution_profile(), old)
        self.assertIs(pair.execution_profile(corrected.MODEL), corrected)
        for unknown in (None, 'newest', 'research_model', corrected.MODEL+'-similar'):
            with self.subTest(unknown=unknown), self.assertRaisesRegex(ValueError, 'UNKNOWN_CLASSIC_CURRENT_PROFILE'):
                pair.execution_profile(unknown)

    def test_public_feed_dispatch_requires_an_exact_registered_profile(self):
        import classic_model_v1 as first
        with patch.object(first,'contract',side_effect=ValueError('old source mismatch')),\
                patch.object(old,'contract',side_effect=ValueError('old source mismatch')),\
                patch.object(corrected,'contract',return_value=corrected.descriptor()) as selected:
            self.assertEqual(public_feed.current_execution_contract(ROOT)['model'],corrected.MODEL)
            selected.assert_called_once_with(ROOT)
        with patch.object(first,'contract',side_effect=ValueError('old source mismatch')),\
                patch.object(old,'contract',side_effect=ValueError('old source mismatch')),\
                patch.object(corrected,'contract',side_effect=ValueError('new source mismatch')):
            with self.assertRaisesRegex(ValueError,'new source mismatch'):
                public_feed.current_execution_contract(ROOT)

    def test_public_code_inventory_closes_the_new_profile_and_history_adapter(self):
        with patch.object(public_feed,'current_execution_contract',return_value=corrected.descriptor()):
            actual=public_feed.current_code_files(ROOT)
        self.assertEqual(actual,public_feed.CURRENT_CODE_FILES|{
            'tools/classic_model_v2.py','tools/classic_model_v3.py','pull/history_admission_v1.py',
            'pull/dec14_adjudication_v1.json',
            'pull/history_source_anchors_v1.json','output/displayed-selection-attribution-v1.js',
            'tools/weekly_comparison_v1.py','config/weekly-comparison-v1.json'})
        self.assertTrue(set(corrected.ENGINE)<=actual)

    def test_v3_advisory_scope_is_not_a_false_numerical_parity_pass(self):
        import verify
        descriptor=corrected.descriptor()
        with patch.object(corrected,'contract',return_value=descriptor):
            result=verify.current_profile_status({'execution_model':descriptor},root=ROOT)
        self.assertEqual(result['model'],corrected.MODEL)
        self.assertEqual(result['status'],'NOT_EVALUATED_CURRENT_MODEL_INPUT_CLOSURE_REQUIRED')
        self.assertFalse(result['numerical_parity_passed'])
        self.assertEqual(result['provider_requests'],0)

    def test_pending_registration_never_scans_current_bytes_as_authority(self):
        with patch.object(corrected, 'SOURCE_FREEZE_PENDING', True):
            with self.assertRaisesRegex(ValueError, 'VERIFIED_HISTORY_SOURCE_REGISTRATION_PENDING'):
                corrected.contract(ROOT)

    def test_exact_registered_bytes_and_tampering_are_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); path=root/'pull/build.py';path.parent.mkdir();path.write_bytes(b'fictional approved bytes\n')
            engine = {'pull/build.py':hashlib.sha256(path.read_bytes()).hexdigest()}
            with patch.object(corrected, 'SOURCE_FREEZE_PENDING', False), patch.object(corrected, 'ENGINE', engine):
                descriptor = corrected.contract(root)
                self.assertEqual(descriptor['model'], corrected.MODEL)
                self.assertEqual(descriptor['engine_sha256'], engine)
                self.assertEqual(descriptor['matchup_strength'], 1)
                self.assertEqual(descriptor['historical_feature_view'], corrected.HISTORY_VIEW)
                path.write_bytes(b'changed bytes\n')
                with self.assertRaisesRegex(ValueError, 'UNRECOGNIZED_VERIFIED_HISTORY_SOURCE'):
                    corrected.contract(root)

    def test_original_v2_engine_pin_remains_reopenable_and_crossed_repair_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for name in old.ENGINE:
                raw=subprocess.check_output(['git','--no-replace-objects','-C',str(ROOT),'show',corrected.PREVIOUS_SOURCE+':'+name])
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertEqual(old.contract(root)['model'],old.MODEL)
            (root/'pull/build.py').write_bytes((root/'pull/build.py').read_bytes()+b'\n# changed repair source\n')
            with self.assertRaisesRegex(ValueError,'UNRECOGNIZED_CLASSIC_CURRENT_SOURCE'):
                old.contract(root)

    def history_fixture(self,root,*,extra_inputs=None,season=2099,cutoff='2099-10-02T00:00:00Z',generated_at='2099-10-02T00:01:00Z'):
        def asset(document,folder,compressed=False):
            raw=reliability.canonical(document)
            body=gzip.compress(raw,mtime=0)if compressed else raw
            checksum=hashlib.sha256(body).hexdigest()
            name=f'data/history-admission-v1/{folder}/{checksum}.json'+('.gz'if compressed else'')
            path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(body)
            ref=dict(path=name,sha256=checksum,bytes=len(body))
            if compressed:ref.update(raw_sha256=hashlib.sha256(raw).hexdigest(),raw_bytes=len(raw))
            return ref
        shared=asset({'native':[{'pass_int':None}],'derived':[{'pass_int':0}]},'inputs',True)
        feature=asset({'native_snapshot':shared, **(extra_inputs or {})},'inputs')
        view_version=corrected.HISTORY_VIEW+'-event-membership'
        trace={'factor':1,'player_game_n':0}
        target={'player_id':'p','season':season,'category':'rec','position':'WR','opponent':'QBB','factor_trace_sha256':reliability.digest(trace)}
        target_hash=reliability.digest(target)
        bundle=asset({'schema_version':'matchup-factor-bundle-v1','history_view_version':view_version,
                      'cutoff':cutoff,'input_binding':feature,
                      'records':[trace],'record_sha256':[reliability.digest(trace)],
                      'target_bindings':{target_hash:target}},'runs',True)
        history=dict(schema_version=corrected.HISTORY_VIEW,view_version=view_version,
            forecast_cutoff_utc=cutoff,source_index_sha256=corrected.SOURCE_INDEX_SHA256,
            feature_input=feature,factor_bundle=bundle)
        prop=dict(key='rec',forecast_base=0,forecast_base_source='provider_projection',mf_n=0,mf=1,adj=0,
                  factor_binding_sha256=target_hash,history_view_version=history['view_version'])
        data=dict(history_admission=history,generated_at=generated_at,players=[{'id':'p','opp':'QBB','props':[prop]}])
        payload=dict(rows=[{'player_id':'p','category':'rec','season':season,'position':'WR'}])
        return data,payload,shared

    def test_distinct_verified_empty_week_edges_only(self):
        for weeks in [(13, 14), (14, 13)]:
            for change, error in [(None, None), ('wrong_week', 'NATIVE_CACHE_REFERENCE'),
                    ('wrong_season', 'NATIVE_CACHE_REFERENCE'), ('no_context', 'NATIVE_CACHE_REFERENCE'),
                    ('wrong_adapter', 'NATIVE_CACHE_REFERENCE'), ('length', 'REFERENCE_CONFLICT'),
                    ('nonempty', 'REFERENCE_CONFLICT'), ('tamper', 'ASSET_HASH'),
                    ('wrong_kind', 'NATIVE_CACHE_REFERENCE')]:
                with self.subTest(weeks=weeks, change=change), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    raw = b'{"row":1}' if change == 'nonempty' else b'{}'
                    digest = hashlib.sha256(raw).hexdigest()
                    path = f'data/history-admission-v1/inputs/{digest}.json'
                    (root / path).parent.mkdir(parents=True)
                    (root / path).write_bytes(b'[]' if change == 'tamper' else raw)
                    contexts = [dict(adapter='sleeper-week-stats-v1', season=2099, week=w,
                        previous_native_cache=dict(kind='EXACT_PRE_REFRESH_NATIVE_CACHE_BYTES',
                            path=path, sha256=digest, bytes=len(raw),
                            original_path=f'data/cache/stat-keys-presence-strict-v3/stats_2099_{w:02d}.json'))
                        for w in weeks]
                    last = contexts[-1]
                    if change == 'wrong_week': last['week'] = 12
                    if change == 'wrong_season': last['season'] = 2098
                    if change == 'wrong_adapter': last['adapter'] = 'other'
                    if change == 'length': last['previous_native_cache']['bytes'] += 1
                    if change == 'no_context': contexts[-1] = last['previous_native_cache']
                    if change == 'wrong_kind': del last['previous_native_cache']['kind']
                    data, payload, _ = self.history_fixture(root, extra_inputs={'contexts': contexts})
                    if error:
                        with self.assertRaisesRegex(reliability.IntegrityError, error):
                            reliability.verified_history_payload(data, payload, root)
                    else:
                        reliability.verified_history_payload(data, payload, root)
                        self.assertEqual(payload['history_admission'], data['history_admission'])

    def test_capture_reopens_shared_feature_bodies_and_preserves_exact_zero_base(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);data,payload,_=self.history_fixture(root)
            reliability.verified_history_payload(data,payload,root)
            self.assertEqual(payload['rows'][0]['forecast_base'],0)
            self.assertEqual(payload['rows'][0]['matchup_player_games'],0)
            self.assertEqual(payload['history_admission'],data['history_admission'])
            self.assertIsNot(payload['history_admission'],data['history_admission'])

    def test_capture_rejects_changed_nested_inputs_or_fabricated_base(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);data,payload,shared=self.history_fixture(root)
            path=root/shared['path'];path.write_bytes(path.read_bytes()+b'changed')
            with self.assertRaisesRegex(reliability.IntegrityError,'VERIFIED_HISTORY_ASSET_HASH'):
                reliability.verified_history_payload(data,payload,root)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);data,payload,_=self.history_fixture(root)
            data['players'][0]['props'][0]['forecast_base']=None
            with self.assertRaises(reliability.IntegrityError):
                reliability.verified_history_payload(data,payload,root)

    def test_capture_rejects_future_cutoff_and_wrong_source_index(self):
        for key,value in [('forecast_cutoff_utc','2099-10-02T00:02:00Z'),('source_index_sha256','f'*64)]:
            with self.subTest(key=key),tempfile.TemporaryDirectory() as directory:
                root=Path(directory);data,payload,_=self.history_fixture(root)
                data['history_admission'][key]=value
                with self.assertRaises(reliability.IntegrityError):
                    reliability.verified_history_payload(data,payload,root)

    def test_registered_source_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'pull').mkdir();(root/'real.py').write_bytes(b'x')
            (root/'pull/build.py').symlink_to(root/'real.py')
            with patch.object(corrected, 'SOURCE_FREEZE_PENDING', False), patch.object(corrected, 'ENGINE', {'pull/build.py':hashlib.sha256(b'x').hexdigest()}):
                with self.assertRaisesRegex(ValueError, 'CURRENT_ENGINE_SCOPE'):
                    corrected.contract(root)

    def test_feature_adapter_does_not_change_default_refresh_policy(self):
        class Builder:
            def __init__(self): self.calls=[]
            def run(self, **kwargs): self.calls.append(kwargs);return 'actual called path'
        builder=Builder()
        self.assertEqual(corrected.run_builder(builder), 'actual called path')
        self.assertEqual(builder.calls, [{'history_admission_version':corrected.HISTORY_VIEW}])
        self.assertNotIn('refresh_all',builder.calls[0])

    def test_started_origins_survive_while_new_origins_use_exact_v3(self):
        game_old={'id':'oldgame','state':'post','kickoff':'2099-10-01T00:00:00Z','ours':{'total':1}}
        game_new={'id':'newgame','state':'pre','kickoff':'2099-10-03T00:00:00Z','ours':{'total':2}}
        previous={'season':2099,'week':5,'execution_model':{'model':old.MODEL},
                  'games':[deepcopy(game_old),deepcopy(game_new)],
                  'players':[{'id':'old','game_id':'oldgame','reference_model':old.MODEL},
                             {'id':'new','game_id':'newgame','reference_model':old.MODEL}]}
        original=deepcopy(previous)
        board=dict(season=2099,week=5,generated_at='2099-10-02T00:00:00Z',games=[deepcopy(game_old),deepcopy(game_new)],
                   players=[{'id':'old','game_id':'oldgame'},{'id':'new','game_id':'newgame'}],
                   picks={'over':[{'player_id':'old'}],'under':[{'player_id':'new'}]})
        pair.bind_reference_origins(board,previous,model=corrected.MODEL)
        self.assertEqual(board['players'][0]['reference_model'],old.MODEL)
        self.assertEqual(board['players'][1]['reference_model'],corrected.MODEL)
        self.assertEqual(board['picks']['over'][0]['reference_model'],old.MODEL)
        self.assertEqual(board['picks']['under'][0]['reference_model'],corrected.MODEL)
        self.assertEqual(previous,original)

    def test_unknown_inherited_origin_is_not_retagged_as_v3(self):
        previous={'season':2099,'week':5,'execution_model':{'model':'unknown legacy model'}}
        board={'season':2099,'week':5,'generated_at':'2099-10-02T00:00:00Z','games':[], 'players':[], 'picks':{}}
        with self.assertRaisesRegex(ValueError,'UNKNOWN_INHERITED_REFERENCE_MODEL'):
            pair.bind_reference_origins(board,previous,model=corrected.MODEL)

    def test_history_audit_installation_is_create_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);a=root/'a';b=root/'b';a.write_bytes(b'original')
            pair.immutable_copy(a,b);self.assertEqual(b.read_bytes(),b'original')
            a.write_bytes(b'replacement')
            with self.assertRaisesRegex(ValueError,'IMMUTABLE_OUTPUT_COLLISION'):
                pair.immutable_copy(a,b)
            self.assertEqual(b.read_bytes(),b'original')
        self.assertIn('data/history-admission-v1',corrected.OUTPUT_LANES)

    def test_v3_failure_forecast_retained_without_copying_feature_corpus(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);root=base/'repo';root.mkdir();run=base/'private';run.mkdir()
            current=run/'current';current.mkdir()
            now=datetime.now(timezone.utc)
            cutoff=reliability.stamp(now-timedelta(minutes=2))
            generated=(now-timedelta(microseconds=1)).isoformat(timespec='microseconds').replace('+00:00','Z')
            data,_,_=self.history_fixture(current,season=2026,cutoff=cutoff,generated_at=generated)
            validation=dict(schema_version=corrected.HISTORY_VIEW,index_sha256=corrected.SOURCE_INDEX_SHA256,
                validated_cases=88,explicit_zero_cases=48,positive_cases=40,source_bodies=50,reopened_at=cutoff,
                first_verified_available_at=cutoff,
                source_clock_scope='Conservative actual availability now; no original W4-W9 backdating.',
                population_limit='Selected-case collected partial88; population reporting separately covers native history rows.')
            data['history_admission'].update(source_validation=validation,admission_states={'SUPPLEMENTAL_KNOWN':48},
                population_coverage={'rec':{'eligible_rows':1,'played_rows':1,'native_known':1}})
            data.update(season=2026,week=13,categories={'rec':{'label':'Receptions'}},
                games=[dict(id='future',home='QAA',away='QBB',kickoff=reliability.stamp(now+timedelta(days=1)),state='pre')],
                picks={'over':[],'under':[]})
            data['players'][0].update(game_id='future',name='Fictional Receiver',team='QAA',pos='WR',
                reference_model=corrected.MODEL)
            data['players'][0]['props'][0].update(proj=0,line=4.5,line_from='dk',lean='under',values=[])
            env=dict(GITHUB_ACTIONS='true',GITHUB_REPOSITORY=publication_guard.REPOSITORY,GITHUB_REF='refs/heads/main',
                GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_RUN_ID='123',GITHUB_RUN_ATTEMPT='1',
                GITHUB_SHA='a'*40,GITHUB_WORKFLOW_SHA='a'*40,PAIR_OUTCOME='failure')
            fence=base/'fence.json'
            publication_guard.create(fence,dict(schema_version=publication_guard.VERSION+'-begin',
                **publication_guard.context(root,env)))
            with patch.object(corrected,'ENGINE',{'pull/build.py':'b'*64}):
                descriptor=corrected.descriptor()
                data['execution_model']=descriptor
                meta={k:data[k]for k in ('season','week','generated_at','execution_model')}
                with patch.object(corrected,'contract',return_value=descriptor),patch.dict(os.environ,GITHUB_SHA=env['GITHUB_SHA']):
                    path,_=reliability.capture_profile(data,meta,current,now,model=corrected.MODEL,mode='live')
                raw=path.read_bytes()
                issued=json.loads(gzip.decompress(raw))['payload']
                self.assertGreaterEqual(reliability.utc(issued['captured_at']),reliability.utc(generated))
                self.assertEqual(reliability.utc(issued['captured_at']),now)
                result=failure.record(root,run,fence,env)
                retained=next(r for r in result['files']if r['kind']=='NATIVE')
                self.assertEqual(retained['status'],'RETAINED_DERIVED_FORECAST')
                self.assertEqual(result['retained_forecast_rows'],1)
                target=root/'data/classic-failures/123-1'
                self.assertEqual((target/'current'/path.relative_to(current)).read_bytes(),raw)
                checked=failure.verify_retained(target)
                self.assertTrue(checked['native_retention_complete'])
                self.assertFalse(checked['source_context_verified_externally'])
                self.assertEqual(sum(p.is_file()for p in target.rglob('*')),2)
                self.assertFalse((target/'current/data/history-admission-v1').exists())
                payload=json.loads(gzip.decompress(raw))['payload']
                for defect in ('extra_history','private_path','wrong_base','wrong_lane'):
                    altered=deepcopy(payload);name=path.relative_to(current).as_posix()
                    if defect=='extra_history':altered['history_admission']['raw_provider_corpus']='PRIVATE_CANARY'
                    elif defect=='private_path':altered['history_admission']['feature_input']['path']='../private.json'
                    elif defect=='wrong_base':altered['rows'][0]['forecast_base']=5
                    else:name=name.replace('current-classic-verified-history/','current-classic/')
                    envelope=dict(payload=altered,payload_sha256=failure.sha(failure.canonical(altered)))
                    changed=gzip.compress(failure.canonical(envelope),mtime=0)
                    with self.subTest(defect=defect),self.assertRaises(ValueError):
                        failure.validate_native(changed,'current',name,publication_guard.context(root,env),result['recorded_at'])

    def test_native_v3_lane_is_exact_and_old_paths_still_identical(self):
        identity='a'*64+'.json.gz'
        for stage,lane in [('original','forward'),('current','current-classic'),('current','current-classic-verified-history')]:
            match=failure.native_name(stage,f'data/{lane}/2026/w13/{identity}')
            self.assertEqual(match.group(1,2),('2026','13'))
        self.assertIsNone(failure.native_name('original',f'data/current-classic-verified-history/2026/w13/{identity}'))
        self.assertIsNone(failure.native_name('current',f'data/current-classic-verified-history-replay/2026/w13/{identity}'))

    def test_current_capture_excludes_frozen_old_model_values(self):
        previous={'season':2099,'week':5,'execution_model':{'model':old.MODEL},'players':[
            {'id':'old','game_id':'oldgame','reference_model':old.MODEL,'reference_source_sha':'c'*40}],
            'games':[{'id':'oldgame','ours':{'total':7},'reference_model':old.MODEL}]}
        board=dict(season=2099,week=5,generated_at='2099-10-02T00:00:00Z',games=[
            {'id':'oldgame','state':'post','kickoff':'2099-10-01T00:00:00Z','ours':{'total':7}},
            {'id':'newgame','state':'pre','kickoff':'2099-10-03T00:00:00Z'}],players=[
                dict(id='old',name='Frozen',team='QAA',pos='WR',game_id='oldgame',reference_source_sha='c'*40,
                    props=[dict(key='rec',proj=1,adj=1)]),
                dict(id='new',name='New',team='QAA',pos='WR',game_id='newgame',props=[dict(key='rec',proj=2,adj=2)])],
            picks={'over':[{'player_id':'old','key':'rec','reference_source_sha':'c'*40}],'under':[]})
        pair.bind_reference_origins(board,previous,model=corrected.MODEL)
        self.assertEqual(board['players'][0]['reference_model'],old.MODEL)
        self.assertEqual(board['picks']['over'][0]['reference_model'],old.MODEL)
        self.assertEqual(board['picks']['over'][0]['reference_source_sha'],'c'*40)
        self.assertEqual(board['players'][0]['reference_source_sha'],'c'*40)
        payload=reliability.make_payload(board,reliability.utc('2099-10-02T00:01:00Z'),{},'replay')
        self.assertEqual([row['player_id']for row in payload['rows']],['new'])
        self.assertEqual(payload['excluded_started_or_late_games'],['oldgame'])

    def test_v3_uses_unchanged_selector_with_exact_native_and_frozen_origins(self):
        sys.path.insert(0,str(ROOT/'tests'))
        from test_weekly_selected_rankings import fixture,make,PERSIST
        import weekly_adaptive_overlay as overlay
        board,doc=fixture()
        board['execution_model']=old.descriptor()
        for player in board['players']:player['reference_model']=old.MODEL
        doc['rows']=[]
        doc['display_board_sha256']=doc['canonical_board_sha256']=overlay.digest(board)
        previous=make(board,doc)
        with tempfile.TemporaryDirectory() as directory:
            pointer=ranking.write_public(previous,directory,reliability.atomic_json,clock=lambda:PERSIST)
            old_picks=overlay.canonical(previous['picks'])
            board['execution_model']=corrected.descriptor()
            doc['display_board_sha256']=doc['canonical_board_sha256']=overlay.digest(board)
            successor=make(board,doc,now='2031-10-25T18:00:00Z',previous=previous,previous_receipt=pointer)
            self.assertEqual(successor['policy'],ranking.PRESENCE_POLICY)
            self.assertEqual(overlay.canonical(successor['picks']),old_picks)
            saved=ranking.write_public(successor,directory,reliability.atomic_json,clock=lambda:'2031-10-25T18:00:01Z')
            ranking.validate_document(successor,saved,board,overlay.digest(board),doc,root=directory)
        # A newly available corrected reference must keep its exact model ID;
        # no changed thresholds/scales and no R0 relabeling.
        for player in board['players']:player['reference_model']=corrected.MODEL
        doc['display_board_sha256']=doc['canonical_board_sha256']=overlay.digest(board)
        native=make(board,doc)
        items=[item for rows in native['picks'].values() for item in rows]
        self.assertTrue(items)
        self.assertEqual(native['policy'],ranking.PRESENCE_POLICY)
        self.assertTrue(all(item['model_version']==corrected.MODEL and item['forecast_source']=='CURRENT_BASELINE' for item in items))

    def test_compatibility_preserving_rollback_keeps_started_v3_picks(self):
        from test_weekly_selected_rankings import fixture,make,PERSIST
        import weekly_adaptive_overlay as overlay
        board,doc=fixture();board['execution_model']=corrected.descriptor();doc['rows']=[]
        for player in board['players']:player['reference_model']=corrected.MODEL
        doc['display_board_sha256']=doc['canonical_board_sha256']=overlay.digest(board)
        issued=make(board,doc)
        with tempfile.TemporaryDirectory() as directory:
            pointer=ranking.write_public(issued,directory,reliability.atomic_json,clock=lambda:PERSIST)
            frozen=overlay.canonical(issued['picks'])
            board['execution_model']=old.descriptor()
            doc['display_board_sha256']=doc['canonical_board_sha256']=overlay.digest(board)
            restored=make(board,doc,now='2031-10-25T18:00:00Z',previous=issued,previous_receipt=pointer)
            self.assertEqual(overlay.canonical(restored['picks']),frozen)
            saved=ranking.write_public(restored,directory,reliability.atomic_json,clock=lambda:'2031-10-25T18:00:01Z')
            ranking.validate_document(restored,saved,board,overlay.digest(board),doc,root=directory)
            self.assertTrue(all(p['model_version']==corrected.MODEL for rows in restored['picks'].values() for p in rows))


if __name__ == '__main__':
    unittest.main()
