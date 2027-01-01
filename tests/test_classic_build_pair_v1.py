"""Actual original/current builders in independent subprocesses; no providers."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import classic_build_pair_v1 as pair
import classic_model_v2 as model
import classic_model_v3 as corrected
import retained_presence_source as retained

class ActualBuildPairTests(unittest.TestCase):
    def assert_workflow_feed_policy(self,workflow,*,candidate_policy=None):
        import shlex
        commands=[shlex.split(line.strip()[5:])for line in workflow.splitlines()
                  if line.strip().startswith('run: python tools/weekly_adaptive_overlay.py ')]
        self.assertEqual(len(commands),1)
        command=commands[0]
        path=command[command.index('--feed-policy')+1]
        schemas={'config/weekly-derived-selected-policy-v3.json':'weekly-derived-selected-policy-v3',
                 'config/weekly-derived-selected-policy-v4.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v5.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v6.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v7.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v8.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v9.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v10.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v11.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v12.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v13.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v14.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v15.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v16.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v17.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v19.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v20.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v21.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v22.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v23.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v24.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v25.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v26.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v27.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v28.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v29.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v30.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v31.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v32.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v33.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v34.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v35.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v37.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v38.json':'weekly-derived-selected-policy-v4',
                 'config/weekly-derived-selected-policy-v39.json':'weekly-derived-selected-policy-v4'}
        self.assertIn(path,schemas)
        body=(ROOT/path).read_bytes()if candidate_policy is None else candidate_policy
        self.assertEqual(command[command.index('--feed-policy-sha256')+1],hashlib.sha256(body).hexdigest())
        value=json.loads(body)
        self.assertEqual(value['schema_version'],schemas[path])
        if path.endswith('-v3.json'):
            import weekly_public_feed as feed
            feed.policy_check_v3(value,root=ROOT)
            self.assertEqual(value['historical_policy_sha256'],feed.HISTORICAL_POLICY_SHA256)
        else:
            import weekly_public_feed_v4 as feed
            feed.policy_check(value,root=ROOT)
            self.assertIn('tools/weekly_public_feed_v4.py',value['website_code_sha256'])
        import weekly_public_feed as common_feed
        self.assertEqual(value['current_execution'],common_feed.current_execution_contract(ROOT))

    def test_compare_ui_preserves_v37(self):
        import weekly_public_feed_v4 as feed
        raw=(ROOT/'config/weekly-derived-selected-policy-v37.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'891a2b09d3fc6a67352a5cddf65bafd817b1e11cc42eb112cffe3df8c56409e3')
        old=json.loads(raw)
        with tempfile.TemporaryDirectory() as tmp:
            hist=Path(tmp)
            for name in set(old['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                data=subprocess.check_output(['git','-C',str(ROOT),'show','92b2effd17a87477c9b272af9e1fdea1ae1668ec:'+name])
                dest=hist/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(data)
            feed.policy_check(old,root=hist)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(old,root=ROOT)

    def test_compare_ui_preserves_v38(self):
        import weekly_public_feed_v4 as feed
        raw=(ROOT/'config/weekly-derived-selected-policy-v38.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'2a5653a939c07d5db57566a3f90ef5765cc400c5d95d679e403329955c6cc291')
        old=json.loads(raw)
        with tempfile.TemporaryDirectory() as tmp:
            hist=Path(tmp)
            for name in set(old['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                data=subprocess.check_output(['git','-C',str(ROOT),'show','32f2310c7bc7e2c18197afd4cc7af1ea86b80478:'+name])
                dest=hist/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(data)
            feed.policy_check(old,root=hist)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(old,root=ROOT)

    def test_consumer_only_rebinding_preserves_old_policy_and_rejects_stale_code(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v6.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v7.json').read_bytes())
        changed={key for key in old if old[key]!=new[key]}
        self.assertEqual(changed,{'registered_at_utc','website_code_sha256'})
        self.assertEqual({name for name in old['website_code_sha256']
                          if old['website_code_sha256'][name]!=new['website_code_sha256'][name]},
                         {'output/app.js','output/index.html'})
        # V7 remains valid only under its actual old source, never the changed
        # presence engine. Restore those exact public Git bytes for this check.
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','fe369c7462e4e4f290727b2d03b696d28ef5454b:'+name])
                target=historical/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
            broken=json.loads(json.dumps(new))
            broken['website_code_sha256']['output/app.js']=old['website_code_sha256']['output/app.js']
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(broken,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(json.loads((ROOT/'config/weekly-derived-selected-policy-v10.json').read_bytes()),root=ROOT)
        successor=json.loads((ROOT/'config/weekly-derived-selected-policy-v14.json').read_bytes())
        self.assertEqual({key for key in new if new[key]!=successor[key]},
                         {'current_execution','website_code_sha256','registered_at_utc'})
        with retained.policy_root(successor) as historical:
            feed.policy_check(successor,root=historical)

    def test_expiry_consumer_rebinding_preserves_all_publisher_and_model_contracts(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v13.json').read_bytes())
        current=json.loads((ROOT/'config/weekly-derived-selected-policy-v14.json').read_bytes())
        self.assertEqual({key for key in old if old[key]!=current[key]},
                         {'registered_at_utc','website_code_sha256'})
        self.assertEqual({name for name in old['website_code_sha256']
                          if old['website_code_sha256'][name]!=current['website_code_sha256'][name]},
                         {'output/app.js','output/index.html'})
        with retained.policy_root(current) as historical:
            feed.policy_check(current,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)

    def test_verified_history_rebinding_preserves_publisher_authority_and_old_policy(self):
        import weekly_public_feed_v4 as feed
        old_body=(ROOT/'config/weekly-derived-selected-policy-v14.json').read_bytes()
        old=json.loads(old_body)
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v39.json').read_bytes())
        self.assertEqual({key for key in old if old[key]!=new[key]},
                         {'registered_at_utc','current_execution','website_code_sha256'})
        self.assertEqual(old['current_execution']['model'],model.MODEL)
        self.assertEqual(new['current_execution'],corrected.contract(ROOT))
        feed.policy_check(new,root=ROOT)
        with retained.policy_root(old) as historical:feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):feed.policy_check(old,root=ROOT)
        self.assertEqual((ROOT/'config/weekly-derived-selected-policy-v14.json').read_bytes(),old_body)

    def test_event_grading_rebinding_preserves_published_V15_and_publisher_scope(self):
        import weekly_public_feed_v4 as feed
        old_body=(ROOT/'config/weekly-derived-selected-policy-v15.json').read_bytes()
        old=json.loads(old_body);new=json.loads((ROOT/'config/weekly-derived-selected-policy-v16.json').read_bytes())
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual({k for k in old['website_code_sha256'] if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'tools/weekly_comparison_v1.py'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(old['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','869f7997c2a80e9845f42efdf3e6d7e6f902575a:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):feed.policy_check(old,root=ROOT)
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','874398f96971d570f32287513b0a81506d395d88:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            feed.policy_check(new,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):feed.policy_check(new,root=ROOT)
        self.assertEqual((ROOT/'config/weekly-derived-selected-policy-v15.json').read_bytes(),old_body)

    def test_historical_display_and_shadow_capture_rebinding_preserves_V16(self):
        import weekly_public_feed_v4 as feed
        old_body=(ROOT/'config/weekly-derived-selected-policy-v16.json').read_bytes()
        old=json.loads(old_body);new=json.loads((ROOT/'config/weekly-derived-selected-policy-v17.json').read_bytes())
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual({k for k in old['website_code_sha256'] if old['website_code_sha256'][k]!=new['website_code_sha256'][k]},
                         {'output/app.js','output/index.html','output/displayed-selection-attribution-v1.js','tools/weekly_comparison_v1.py'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','c7708345b171184cc67788d40654d5c0f97aef48:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            feed.policy_check(new,root=historical)
        self.assertEqual((ROOT/'config/weekly-derived-selected-policy-v16.json').read_bytes(),old_body)

    def test_week15_verifier_only_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v17.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v19.json').read_bytes())
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']), set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'tools/reliability.py'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','0b683ae543f6f91c0ff341a12baf473fa9e5bcff:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_research_ui_only_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v19.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v20.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','18d926612963984d7259fabebf0bd6c9c3edee0a:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(historical/'output/index.html').read_text())
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_builder_history_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v20.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v21.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','dca8dfb1255405f6e6934bbb8bec7b3c5de053c5:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(historical/'output/index.html').read_text())
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_workload_history_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v21.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v22.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','9f852e9fcd429ede7b24f47003a5e58cc2a48fb0:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(historical/'output/index.html').read_text())
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_rank_history_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v22.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v23.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','e47eb57cf7aeccb595cfcc3761dd0fadfbb84043:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(historical/'output/index.html').read_text())
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_volume_history_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v23.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v24.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','ca43be0bee2a5e6d2b32d523d3b9c9cc3843e677:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(historical/'output/index.html').read_text())
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_linked_evidence_display_only_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v24.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v25.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','874106837ee857a3c2227ffb0a5433c9bc38b74c:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(historical/'output/index.html').read_text())
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_coverage_display_only_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v25.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v26.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','603e59c65eb78eb6b0e09f045c25d5cd24a11763:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(historical/'output/index.html').read_text())
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_sensitivity_display_only_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v26.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v27.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','ace9aced6bc6d54341cc4fd5645f78088b619e4f:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(historical/'output/index.html').read_text())
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_line_review_display_only_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v27.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v28.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            historical=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','b3acc057a414f40735e9cdbb752fbabfbb258fa7:'+name])
                path=historical/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(historical/'output/index.html').read_text())
            feed.policy_check(new,root=historical)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=historical)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(new,root=ROOT)

    def test_qualification_display_only_preserves_production_policy(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v28.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v29.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]}, {'output/app.js','output/index.html'})
        with tempfile.TemporaryDirectory() as directory:
            history=Path(directory)
            for name in set(new['website_code_sha256'])|{'config/weekly-derived-selected-policy-v2.json'}:
                raw=subprocess.check_output(['git','-C',str(ROOT),'show','40a41db6e204aa79e51a64d9bf9bc6bd43130006:'+name])
                path=history/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(history/'output/index.html').read_text())
            feed.policy_check(new,root=history)
            with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
                feed.policy_check(old,root=history)

    def test_statistical_display_rebinding_keeps_original_engine(self):
        import weekly_public_feed_v4 as feed
        old=json.loads((ROOT/'config/weekly-derived-selected-policy-v29.json').read_bytes())
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v39.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]},
                         {'output/app.js','output/index.html','tools/weekly_comparison_v1.py'})
        self.assertIn('app.js?v='+new['website_code_sha256']['output/app.js'],(ROOT/'output/index.html').read_text())
        feed.policy_check(new,root=ROOT)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(old,root=ROOT)

    def test_qualification_summary_preserves_scoring_and_grade_bindings(self):
        import weekly_public_feed_v4 as feed
        old_bytes=(ROOT/'config/weekly-derived-selected-policy-v30.json').read_bytes()
        self.assertEqual(hashlib.sha256(old_bytes).hexdigest(), '3dab6cb19b40a4c74110623157f483634c5b06dc099c1b1a2e885b231638cc85')
        old=json.loads(old_bytes)
        new=json.loads((ROOT/'config/weekly-derived-selected-policy-v39.json').read_bytes())
        self.assertEqual(set(old),set(new))
        self.assertEqual({k for k in old if old[k]!=new[k]}, {'registered_at_utc','website_code_sha256'})
        self.assertEqual(set(old['website_code_sha256']),set(new['website_code_sha256']))
        self.assertEqual({k for k in old['website_code_sha256']
                          if old['website_code_sha256'][k]!=new['website_code_sha256'][k]},
                         {'output/app.js','output/index.html'})
        feed.policy_check(new,root=ROOT)
        with self.assertRaisesRegex(ValueError,'V4_CURRENT_EXECUTION_OR_INVENTORY'):
            feed.policy_check(old,root=ROOT)

    def test_workflow_installs_pair_before_current_policy_and_publishes_both_lanes(self):
        import re
        workflow=(ROOT/'.github/workflows/hourly.yml').read_text()
        commands=[line.strip()for line in workflow.splitlines()if 'run:'in line]
        stage=next(i for i,line in enumerate(commands)if 'classic_build_pair_v1.py'in line and '--install-staged-output'not in line)
        install=next(i for i,line in enumerate(commands)if '--install-staged-output'in line)
        capture=next(i for i,line in enumerate(commands)if 'tools/reliability.py'in line)
        feed=next(i for i,line in enumerate(commands)if 'tools/weekly_adaptive_overlay.py'in line)
        self.assertLess(stage,install);self.assertLess(install,capture);self.assertLess(capture,feed)
        self.assertEqual(commands[capture].count('--model '),1)
        import weekly_public_feed as common_feed
        self.assertIn('--model '+common_feed.current_execution_contract(ROOT)['model'],commands[capture])
        self.assertIn('--mode live',commands[stage]);self.assertNotIn('--refresh',commands[stage])
        self.assert_workflow_feed_policy(workflow)
        self.assertIn('data/current-classic data/classic-r0-shadow',workflow)
        for operation in ['begin','sealed','check --stage upload','check --stage deploy','check --stage retry','check --stage postdeploy']:
            self.assertIn('tools/publication_guard_v1.py '+operation,workflow)

    def test_explicit_v4_workflow_branch_requires_new_schema_scope_and_physical_policy(self):
        from test_weekly_public_feed_v4 import fixture
        p,*_=fixture();body=json.dumps(p,sort_keys=True,separators=(',',':')).encode()
        import re
        actual=(ROOT/'.github/workflows/hourly.yml').read_text()
        candidate,count=re.subn(r'--feed-policy \S+ --feed-policy-sha256 [a-f0-9]{64}',
            '--feed-policy config/weekly-derived-selected-policy-v4.json --feed-policy-sha256 '+hashlib.sha256(body).hexdigest(),actual)
        self.assertEqual(count,1)
        self.assert_workflow_feed_policy(candidate,candidate_policy=body)
        with self.assertRaises(AssertionError):
            self.assert_workflow_feed_policy(candidate.replace(hashlib.sha256(body).hexdigest(),'0'*64),candidate_policy=body)
        with self.assertRaises(AssertionError):
            self.assert_workflow_feed_policy(candidate.replace('-policy-v4.json','-policy-v3.json'),candidate_policy=body)
        p['website_code_sha256'].pop('tools/weekly_public_feed_v4.py')
        invalid=json.dumps(p,sort_keys=True,separators=(',',':')).encode()
        candidate=candidate.replace(hashlib.sha256(body).hexdigest(),hashlib.sha256(invalid).hexdigest())
        with self.assertRaises(ValueError):self.assert_workflow_feed_policy(candidate,candidate_policy=invalid)

    def test_v4_unregistered_template_cannot_activate_actual_workflow_branch(self):
        import re
        import weekly_public_feed_v4 as feed
        template=feed.template(ROOT)
        self.assertEqual(template['state'],'PREPARED_UNREGISTERED')
        body=json.dumps(template,sort_keys=True,separators=(',',':')).encode()
        workflow,count=re.subn(r'--feed-policy \S+ --feed-policy-sha256 [a-f0-9]{64}',
            '--feed-policy config/weekly-derived-selected-policy-v4.json --feed-policy-sha256 '+hashlib.sha256(body).hexdigest(),
            (ROOT/'.github/workflows/hourly.yml').read_text())
        self.assertEqual(count,1)
        with self.assertRaisesRegex(ValueError,'V4_ROOT_REGISTRATION_REQUIRED'):
            self.assert_workflow_feed_policy(workflow,candidate_policy=body)

    def test_original_deployed_default_and_no_refresh_override(self):
        import ast
        repository=Path(os.environ.get('NFL_ORIGINAL_REPOSITORY',ROOT))
        workflow=pair.original_blob(repository,'.github/workflows/hourly.yml').decode()
        self.assertIn('run: python pull/build.py\n',workflow)
        self.assertNotIn('pull/build.py --refresh',workflow)
        calls=[node for node in ast.walk(ast.parse((ROOT/'tools/classic_build_pair_v1.py').read_text()))
               if isinstance(node,ast.Call)and isinstance(node.func,ast.Attribute)and isinstance(node.func.value,ast.Name)
               and node.func.value.id=='build'and node.func.attr=='run']
        self.assertTrue(calls)
        self.assertTrue(all(not call.args and not call.keywords for call in calls))

    def source(self,root,*,model_id=model.MODEL):
        source=root/'source';source.mkdir()
        for name in ['pull','tools','config','schemas']:
            shutil.copytree(ROOT/name,source/name,ignore=shutil.ignore_patterns('__pycache__'))
        # This fixture executes the old v2 profile, not repaired sources under
        # its old ID. Reopen that profile's authenticated immutable Git bytes.
        if model_id==model.MODEL:retained.copy_engine(source)
        (source/'output/data').mkdir(parents=True)
        (source/'data/cache').mkdir(parents=True)
        from classic_fixture_transport import ROWS
        legacy={row['player_id']:dict(team=row['team'],opp=row['opponent'],stats={key:value for key,value in row['stats'].items()if key!='fgm'})for row in ROWS}
        (source/'data/cache/stats_2098_01.json').write_text(json.dumps(legacy,sort_keys=True)+'\n')
        (source/'data/forward/2098/w01').mkdir(parents=True)
        (source/'data/forward/2098/w01/fictional-original.json.gz').write_bytes(gzip.compress(b'{"fictional_original_receipt":true}',mtime=0))
        (source/'output/data/track_record.json').write_bytes(b'{"grading_version":"statistical-v2","weeks":[]}\n')
        if model_id==corrected.MODEL:
            # Reuse the authenticated retained 88-case source bodies. No new
            # source fetch and no substitution of a synthetic adjudication.
            pair.copy_tree(ROOT/'output/data/verified-int-v1',source/'output/data/verified-int-v1')
        return source

    def run_fixture(self,root,source,run,*,model_id=model.MODEL):
        bootstrap=root/'bootstrap';bootstrap.mkdir(exist_ok=True)
        (bootstrap/'sitecustomize.py').write_text('from classic_fixture_transport import install\ninstall()\n')
        repository=Path(os.environ.get('NFL_ORIGINAL_REPOSITORY',ROOT))
        environment=dict(PYTHONPATH=str(bootstrap)+os.pathsep+str(ROOT/'tests'),CLASSIC_FIXTURE_COUNTER=str(root/'transport-count.txt'))
        # Data is wholly fictional; the original code objects are independently
        # read from real 89512ed. The exporter has its own real Git test below.
        def fixture_state(repository,target):
            for lane in ['output/data','data/cache']:pair.copy_tree(source/lane,target/lane)
        with patch.dict(os.environ,environment),patch.object(pair,'export_original_state',side_effect=fixture_state):
            return pair.run_pair(source,run,repository,mode='replay',model=model_id)

    def test_actual_v3_worker_forwards_native_preservation_and_captures_audit_bodies(self):
        with tempfile.TemporaryDirectory()as d:
            root=Path(d);source=self.source(root,model_id=corrected.MODEL);run=root/'private'
            before=(source/'data/cache/stats_2098_01.json').read_bytes()
            from classic_fixture_transport import ROWS
            original_native=json.dumps({row['player_id']:dict(team=row['team'],opp=row['opponent'],stats=row['stats'])for row in ROWS},sort_keys=True).encode()
            previous_native=source/'data/cache'/corrected.CACHE/'stats_2099_01.json'
            previous_native.parent.mkdir(parents=True)
            previous_native.write_bytes(original_native)
            result=self.run_fixture(root,source,run,model_id=corrected.MODEL)
            worker=json.loads((run/'current/WORKER.json').read_bytes())
            board=json.loads((run/'current/output/data/week.json').read_bytes())
            envelope=json.loads(gzip.decompress((run/'current'/worker['native_receipt']).read_bytes()))
            payload=envelope['payload']
            self.assertEqual(result['model'],corrected.MODEL)
            self.assertEqual(payload['schema_version'],corrected.CAPTURE)
            self.assertTrue(worker['cache_events'])
            self.assertEqual(payload['history_admission'],board['history_admission'])
            self.assertTrue(payload['rows'])
            factor_rows=[row for row in payload['rows']if row['category']in {
                'pass_yd','pass_td','pass_cmp','pass_att','pass_int','rush_yd','rush_att','rec','rec_yd','rush_rec_yd','fpts'}]
            self.assertTrue(factor_rows)
            self.assertTrue(all(row['history_view_version']==corrected.HISTORY_VIEW+'-event-membership' for row in factor_rows))
            # This is a real worker with preserve_native=True, not just a direct
            # capture mock. Its old source/native cache remains unchanged.
            self.assertEqual((source/'data/cache/stats_2098_01.json').read_bytes(),before)
            self.assertTrue((run/'current/data/history-admission-v1/inputs').is_dir())
            self.assertTrue((run/'current/data/history-admission-v1/runs').is_dir())
            retained_native=run/'current/data/history-admission-v1/inputs'/(hashlib.sha256(original_native).hexdigest()+'.json')
            self.assertEqual(retained_native.read_bytes(),original_native)
            installed=pair.install_pair_outputs(source,run)
            self.assertEqual(installed['model'],corrected.MODEL)
            for name in ('feature_input','factor_bundle'):
                reference=board['history_admission'][name]
                self.assertEqual(hashlib.sha256((source/reference['path']).read_bytes()).hexdigest(),reference['sha256'])
            self.assertFalse(installed['git_published'])

    def test_bootstrap_state_uses_exact_git_objects(self):
        import subprocess
        with tempfile.TemporaryDirectory()as d:
            root=Path(d);repo=root/'git';repo.mkdir()
            def git(*a):return subprocess.check_output(['git','-C',str(repo),*a],stderr=subprocess.DEVNULL).decode().strip()
            git('init','-b','main');git('config','user.name','Fictional');git('config','user.email','fictional@example.invalid')
            (repo/'data/cache').mkdir(parents=True);(repo/'output/data').mkdir(parents=True)
            (repo/'data/cache/stats_2098_01.json').write_text('{"fictional":1}')
            (repo/'output/data/week.json').write_text('{"fictional_original_board":1}')
            git('add','.');git('commit','-m','Fictional original state');sha=git('rev-parse','HEAD')
            with patch.object(pair,'ORIGINAL_SOURCE',sha):pair.export_original_state(repo,root/'export')
            self.assertEqual((root/'export/data/cache/stats_2098_01.json').read_bytes(),(repo/'data/cache/stats_2098_01.json').read_bytes())
            self.assertEqual((root/'export/output/data/week.json').read_bytes(),(repo/'output/data/week.json').read_bytes())

    def test_actual_default_original_then_current_with_qualified_history_extension(self):
        with tempfile.TemporaryDirectory()as d:
            root=Path(d);source=self.source(root);run=root/'private'
            before={p.relative_to(source).as_posix():p.read_bytes()for p in source.rglob('*')if p.is_file()}
            result=self.run_fixture(root,source,run)
            old=json.loads((run/'original/output/data/week.json').read_bytes())
            new=json.loads((run/'current/output/data/week.json').read_bytes())
            self.assertNotIn('execution_model',old);self.assertEqual(new['execution_model']['model'],model.MODEL)
            self.assertEqual(old['games'][0]['ours']['spread'],8.8)
            self.assertEqual(new['games'][0]['ours']['spread'],1.0)
            workers=[json.loads((run/lane/'WORKER.json').read_bytes())for lane in ['original','current']]
            self.assertEqual(workers[0]['source_inputs']['input_index_sha256'],workers[1]['source_inputs']['parent_index_sha256'])
            self.assertFalse(result['complete_input_sets_identical'])
            self.assertEqual(workers[1]['source_inputs']['additional_requests'],1)
            self.assertEqual(workers[0]['procedure'],'original-builder-default-refresh-v1')
            self.assertTrue(all(not event['refresh']for event in workers[0]['cache_events']if event['season']==2098))
            self.assertEqual(workers[0]['normalized_fgm_presence']['projections']['2099:2']['fgm_present'],0)
            self.assertEqual(workers[1]['normalized_fgm_presence']['projections']['2099:2']['fgm_present'],2)
            self.assertEqual(workers[0]['normalized_fgm_presence']['stats']['2098:1']['fgm_present'],0)
            self.assertEqual(workers[1]['normalized_fgm_presence']['stats']['2098:1']['fgm_present'],2)
            calls=(root/'transport-count.txt').read_text().splitlines()
            self.assertEqual(len(calls),workers[0]['source_inputs']['recorded_requests']+workers[1]['source_inputs']['additional_requests'])
            for lane,expected in [('original',model.ORIGINAL_MODEL),('current',model.MODEL)]:
                info=json.loads((run/lane/'WORKER.json').read_bytes())
                payload=json.loads(gzip.decompress((run/lane/info['native_receipt']).read_bytes()))['payload']
                self.assertEqual(payload['model'],expected)
            self.assertEqual((source/'data/cache/stats_2098_01.json').read_bytes(),before['data/cache/stats_2098_01.json'])
            self.assertEqual((source/'output/data/track_record.json').read_bytes(),before['output/data/track_record.json'])
            for name,raw in before.items():self.assertEqual((source/name).read_bytes(),raw,name)
            self.assertFalse((source/'.git').exists())
            self.assertFalse(result['source_checkout_written']);self.assertFalse(result['deployed'])
            # Simulate data-only workflow installation on this fictional copy.
            installed=pair.install_pair_outputs(source,run)
            self.assertFalse(installed['git_published']);self.assertFalse(installed['deployed'])
            self.assertEqual((source/'data/cache/stats_2098_01.json').read_bytes(),before['data/cache/stats_2098_01.json'])
            preserved=source/'output/data/grading-history'/(hashlib.sha256(before['output/data/track_record.json']).hexdigest()+'.json')
            self.assertEqual(preserved.read_bytes(),before['output/data/track_record.json'])
            self.assertTrue((source/'data/classic-r0-shadow/latest.json').exists())
            self.assertFalse((source/'inputs').exists())
            # A later run discovers the preserved original previous board;
            # copied current-model output cannot become original shadow state.
            next_root=root/'private-second'
            repository=Path(os.environ.get('NFL_ORIGINAL_REPOSITORY',ROOT))
            pair.seed(source,next_root,repository)
            previous=json.loads((next_root/'original/output/data/week.json').read_bytes())
            self.assertNotIn('execution_model',previous)
            self.assertEqual(previous['games'][0]['ours']['spread'],8.8)
            self.assertEqual((next_root/'original/data/cache/stats_2098_01.json').read_bytes(),before['data/cache/stats_2098_01.json'])
            print(json.dumps(dict(actual_pair='PASS',original_spread=8.8,current_spread=1.0,
                original_recorded_requests=workers[0]['source_inputs']['recorded_requests'],
                corrected_history_extension_requests=workers[1]['source_inputs']['additional_requests'],
                actual_HTTP_requests=0,original_procedure='default_refresh',model=model.MODEL)))

    def test_missing_original_objects_stops_before_any_staging(self):
        with tempfile.TemporaryDirectory()as d:
            root=Path(d);source=self.source(root);run=root/'private'
            with self.assertRaises(Exception):pair.seed(source,run,root/'absent-repository')
            self.assertFalse(run.exists())

    def test_current_board_cannot_bootstrap_an_original_shadow(self):
        with tempfile.TemporaryDirectory()as d:
            root=Path(d);source=self.source(root)
            (source/'output/data/week.json').write_text(json.dumps(dict(execution_model=model.contract(source))))
            with self.assertRaisesRegex(ValueError,'PRIOR_ORIGINAL_R0_STATE_REQUIRED'):
                pair.seed(source,root/'private',root/'unused-repository')

if __name__=='__main__':unittest.main()
