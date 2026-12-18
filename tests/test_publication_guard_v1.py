"""Real local Git races, fictional website bytes/context; no provider or GitHub I/O."""
import importlib.util
import gzip
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

SPEC=importlib.util.spec_from_file_location('publication_guard',Path(__file__).resolve().parents[1]/'tools/publication_guard_v1.py')
f=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(f)


class PublicationFenceTests(unittest.TestCase):
    def git(self,*args,root=None):
        return subprocess.check_output(['git',*args],cwd=root or self.root,stderr=subprocess.DEVNULL,text=True).strip()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.root=self.base/'work';self.root.mkdir()
        self.origin=self.base/'origin.git'
        self.git('init','--bare',str(self.origin))
        self.git('init','--initial-branch=main')
        self.git('config','user.name','Fictional Audit');self.git('config','user.email','fictional@example.invalid')
        (self.root/'output/data').mkdir(parents=True)
        (self.root/'output/data/week.json').write_text('{"fictional":1}')
        (self.root/'output/app.js').write_text('/* fictional */')
        self.git('add','.');self.git('commit','-m','fictional initial')
        self.git('remote','add','origin',str(self.origin));self.git('push','-u','origin','main')
        source=self.git('rev-parse','HEAD')
        self.env=dict(GITHUB_ACTIONS='true',GITHUB_REPOSITORY=f.REPOSITORY,GITHUB_REF='refs/heads/main',
            GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_RUN_ID='12345',GITHUB_RUN_ATTEMPT='1',
            GITHUB_SHA=source,GITHUB_WORKFLOW_SHA=source)
        self.receipt=self.base/'fence.json'

    def advance_elsewhere(self):
        other=self.base/'other';self.git('clone','-b','main',str(self.origin),str(other))
        self.git('config','user.name','Other Fictional Writer',root=other)
        self.git('config','user.email','fictional@example.invalid',root=other)
        (other/'output/app.js').write_text('/* newer source */')
        self.git('add','.',root=other);self.git('commit','-m','newer legitimate source',root=other)
        self.git('push','origin','main',root=other)

    def publish_generated(self):
        (self.root/'output/data/week.json').write_text('{"fictional":2}')
        self.git('add','output/data');self.git('commit','-m','generated data');self.git('push','origin','main')

    def audit_asset(self,folder,*,compressed=True,body=None):
        raw=body if body is not None else b'{"fictional_derived_record":true}\n'
        encoded=gzip.compress(raw,mtime=0)if compressed else raw
        name=folder+'/'+hashlib.sha256(encoded).hexdigest()+'.json'+('.gz'if compressed else'')
        path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(encoded)
        return name,path

    def commit_audits(self):
        self.git('add','data');self.git('commit','-m','fictional create-only history audits');self.git('push','origin','main')

    def test_real_commit_push_and_all_publication_stages(self):
        f.begin(self.root,self.receipt,self.env);self.publish_generated()
        result=f.sealed(self.root,self.receipt,self.env)
        self.assertEqual(result['published_head_sha'],self.git('rev-parse','HEAD'))
        for stage in ['upload','deploy','retry','postdeploy']:
            self.assertEqual(f.check(self.root,self.receipt,self.env,stage)['files'],2)
        before=self.receipt.with_suffix('.published.json').read_bytes()
        f.sealed(self.root,self.receipt,self.env)
        self.assertEqual(self.receipt.with_suffix('.published.json').read_bytes(),before)

    def test_old_trigger_is_rejected_without_fast_forwarding_its_source(self):
        before=self.git('rev-parse','HEAD');self.advance_elsewhere()
        with self.assertRaisesRegex(f.FenceError,'STALE_TRIGGER_OR_CHECKOUT'):f.begin(self.root,self.receipt,self.env)
        self.assertEqual(self.git('rev-parse','HEAD'),before)
        self.assertFalse(self.receipt.exists())

    def test_different_workflow_source_rejected(self):
        with self.assertRaisesRegex(f.FenceError,'GENUINE_MATCHED_WORKFLOW_CONTEXT'):
            f.begin(self.root,self.receipt,dict(self.env,GITHUB_WORKFLOW_SHA='0'*40))

    def test_new_main_after_push_is_rejected_at_every_later_stage(self):
        f.begin(self.root,self.receipt,self.env);self.publish_generated();f.sealed(self.root,self.receipt,self.env)
        self.advance_elsewhere()
        for stage in ['upload','deploy','retry','postdeploy']:
            with self.subTest(stage=stage),self.assertRaisesRegex(f.FenceError,'SUPERSEDED_BEFORE_'+stage.upper()):
                f.check(self.root,self.receipt,self.env,stage)

    def test_source_changes_cannot_pose_as_generated_data(self):
        f.begin(self.root,self.receipt,self.env)
        (self.root/'output/app.js').write_text('/* changed source */')
        self.git('add','.');self.git('commit','-m','unexpected source');self.git('push','origin','main')
        with self.assertRaisesRegex(f.FenceError,'GENERATED_COMMIT_CHANGED_SOURCE'):f.sealed(self.root,self.receipt,self.env)

    def test_uncommitted_or_extra_upload_bytes_are_rejected(self):
        f.begin(self.root,self.receipt,self.env);f.sealed(self.root,self.receipt,self.env)
        (self.root/'output/app.js').write_text('/* tampered */')
        with self.assertRaisesRegex(f.FenceError,'CLEAN_COMMITTED_OUTPUT_REQUIRED'):
            f.check(self.root,self.receipt,self.env,'upload')
        self.git('restore','output/app.js')
        (self.root/'output/partial.tmp').write_text('unfinished')
        with self.assertRaisesRegex(f.FenceError,'UNTRACKED_OR_SPECIAL_OUTPUT'):
            f.check(self.root,self.receipt,self.env,'upload')

    def test_symlink_and_conflicting_receipt_never_overwrite(self):
        f.begin(self.root,self.receipt,self.env);first=self.receipt.read_bytes()
        with self.assertRaisesRegex(f.FenceError,'IMMUTABLE_FENCE_CONFLICT'):f.create(self.receipt,{'different':True})
        self.assertEqual(self.receipt.read_bytes(),first)
        (self.root/'output/alias').symlink_to('app.js')
        with self.assertRaisesRegex(f.FenceError,'OUTPUT_SYMLINK'):f.inventory(self.root)

    def test_classic_derived_capture_and_shadow_pass_all_fences(self):
        f.begin(self.root,self.receipt,self.env)
        names=['data/current-classic/2099/w02/'+('a'*64)+'.json.gz',
               'data/classic-r0-shadow/latest.json',
               *['data/classic-r0-shadow/'+('b'*64)+'/'+suffix for suffix in
                 ['PAIR.json','ORIGINAL_SOURCE.json','native.json.gz','state/output/data/week.json',
                  'state/output/data/archive/2098_w01.json','state/data/cache/stats_2098_01.json']]]
        for name in names:
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('FICTIONAL DERIVED')
        self.git('add','data');self.git('commit','-m','fictional derived captures');self.git('push','origin','main')
        f.sealed(self.root,self.receipt,self.env)
        for stage in ['upload','deploy','retry','postdeploy']:f.check(self.root,self.receipt,self.env,stage)

    def test_shadow_response_corpus_and_mutation_are_rejected(self):
        prefix='data/classic-r0-shadow/'+('b'*64)+'/'
        for suffix in ['inputs/INDEX.json',('a'*64)+'.json','original.log','state/data/cache/response.json']:
            with self.subTest(suffix=suffix):
                from unittest.mock import patch
                with patch.object(f,'git',return_value=('A\0'+prefix+suffix+'\0').encode()),self.assertRaises(f.FenceError):
                    f.classic_generated(self.root,'source','head')
        from unittest.mock import patch
        for name in [prefix+'PAIR.json','data/current-classic/2099/w02/'+('a'*64)+'.json.gz']:
            for status in ['M','D']:
                with self.subTest(name=name,status=status),patch.object(f,'git',return_value=(status+'\0'+name+'\0').encode()),self.assertRaises(f.FenceError):
                    f.classic_generated(self.root,'source','head')

    def test_verified_history_create_only_lanes_pass_real_publication_stages(self):
        f.begin(self.root,self.receipt,self.env)
        self.audit_asset('data/history-admission-v1/inputs',compressed=False)
        self.audit_asset('data/history-admission-v1/inputs')
        self.audit_asset('data/history-admission-v1/runs')
        name='data/current-classic-verified-history/2099/w02/'+('e'*64)+'.json.gz'
        path=self.root/name;path.parent.mkdir(parents=True);path.write_bytes(gzip.compress(b'{"fictional_capture":true}',mtime=0))
        self.commit_audits();f.sealed(self.root,self.receipt,self.env)
        for stage in ['upload','deploy','retry','postdeploy']:f.check(self.root,self.receipt,self.env,stage)

    def test_verified_history_lanes_reject_mutation_deletion_rename_and_bad_paths(self):
        good=['data/current-classic-verified-history/2099/w02/'+('a'*64)+'.json.gz',
              'data/history-admission-v1/inputs/'+('b'*64)+'.json',
              'data/history-admission-v1/inputs/'+('b'*64)+'.json.gz',
              'data/history-admission-v1/runs/'+('b'*64)+'.json.gz']
        for name in good:
            for status in ['M','D','T','R100']:
                with self.subTest(name=name,status=status),patch.object(f,'git',return_value=(status+'\0'+name+'\0').encode()),self.assertRaises(f.FenceError):
                    f.classic_generated(self.root,'source','head')
        bad=['data/history-admission-v1/inputs/INDEX.json',
             'data/history-admission-v1/runs/'+('a'*64)+'.json',
             'data/history-admission-v1/sources/'+('a'*64)+'.json',
             'data/history-admission-v1/inputs/response.json',
             'data/history-admission-v1/inputs/nested/'+('a'*64)+'.json',
             'data/current-classic-verified-history/2099/w00/'+('a'*64)+'.json.gz',
             'data/current-classic-verified-history/2099/w19/'+('a'*64)+'.json.gz',
             'data/current-classic-verified-history/2099/w02/response.json.gz']
        for name in bad:
            with self.subTest(name=name),patch.object(f,'git',return_value=('A\0'+name+'\0').encode()),self.assertRaises(f.FenceError):
                f.classic_generated(self.root,'source','head')

    def test_new_issue_bodies_create_only_with_real_hash(self):
        folder="output/data/issued-editions-v1/2026/w14"
        source=self.git("rev-parse","HEAD")
        _,path=self.audit_asset(folder)
        self.git("add","output/data")
        self.git("commit","-m","new issue")
        f.classic_generated(self.root,source,"HEAD")
        path.write_bytes(gzip.compress(b'{"edited":true}',mtime=0))
        self.git("add","output/data")
        self.git("commit","-m","replace")
        with self.assertRaisesRegex(f.FenceError,"EDITION_CREATE_ONLY"):
            f.classic_generated(self.root,"HEAD^","HEAD")
        with self.assertRaisesRegex(f.FenceError,"EDITION_FILENAME_HASH"):
            f.classic_generated(self.root,source,"HEAD")

    def test_history_filename_hash_is_actual_committed_body_not_a_claim(self):
        f.begin(self.root,self.receipt,self.env)
        name,path=self.audit_asset('data/history-admission-v1/inputs')
        path.write_bytes(gzip.compress(b'{"different":true}\n',mtime=0))
        self.commit_audits()
        with self.assertRaisesRegex(f.FenceError,'HISTORY_ADMISSION_FILENAME_HASH'):f.sealed(self.root,self.receipt,self.env)

    def reject_audit_mode(self,mode):
        f.begin(self.root,self.receipt,self.env)
        _,path=self.audit_asset('data/history-admission-v1/inputs',compressed=False)
        if mode=='symlink':path.unlink();path.symlink_to('/dev/null')
        else:path.chmod(0o755)
        self.commit_audits()
        with self.assertRaisesRegex(f.FenceError,'GENERATED_AUDIT_REGULAR_BLOB'):f.sealed(self.root,self.receipt,self.env)

    def test_history_audit_symlink_is_not_a_regular_derived_blob(self):
        self.reject_audit_mode('symlink')

    def test_history_audit_executable_is_not_a_regular_derived_blob(self):
        self.reject_audit_mode('executable')

    def test_history_publication_caps_cover_physical_decoded_and_file_counts(self):
        f.begin(self.root,self.receipt,self.env)
        self.audit_asset('data/history-admission-v1/inputs',compressed=False)
        self.commit_audits()
        for constant,value,reason in [('MAX_HISTORY_MANIFEST',1,'GENERATED_AUDIT_FILE_CAP'),
            ('MAX_HISTORY_BYTES',1,'HISTORY_ADMISSION_TOTAL_CAP'),
            ('MAX_HISTORY_DECODED',1,'HISTORY_ADMISSION_TOTAL_CAP'),
            ('MAX_HISTORY_FILES',0,'HISTORY_ADMISSION_TOTAL_CAP')]:
            with self.subTest(constant=constant),patch.object(f,constant,value),self.assertRaisesRegex(f.FenceError,reason):
                f.sealed(self.root,self.receipt,self.env)

    def test_verified_capture_caps_cover_count_physical_and_decoded_totals(self):
        f.begin(self.root,self.receipt,self.env)
        name='data/current-classic-verified-history/2099/w02/'+('e'*64)+'.json.gz'
        path=self.root/name;path.parent.mkdir(parents=True);path.write_bytes(gzip.compress(b'{"fictional_capture":true}',mtime=0))
        self.commit_audits()
        for constant,value,reason in [('MAX_CORRECTED_CAPTURE',1,'GENERATED_AUDIT_FILE_CAP'),
            ('MAX_CORRECTED_CAPTURE_TOTAL',1,'VERIFIED_HISTORY_CAPTURE_TOTAL_CAP'),
            ('MAX_CORRECTED_CAPTURE_DECODED',1,'VERIFIED_HISTORY_CAPTURE_TOTAL_CAP'),
            ('MAX_CORRECTED_CAPTURES',0,'VERIFIED_HISTORY_CAPTURE_TOTAL_CAP')]:
            with self.subTest(constant=constant),patch.object(f,constant,value),self.assertRaisesRegex(f.FenceError,reason):
                f.sealed(self.root,self.receipt,self.env)

    def test_audit_gzip_cannot_smuggle_a_second_body_or_expansion_over_cap(self):
        for body in [gzip.compress(b'{"fictional":true}',mtime=0)+gzip.compress(b'{"response":"extra"}',mtime=0),
                     gzip.compress(b'{"oversized":"'+(b'x'*1024)+b'"}',mtime=0)]:
            with self.subTest(kind=hashlib.sha256(body).hexdigest()),self.assertRaisesRegex(f.FenceError,'GENERATED_AUDIT_DECODE_CAP_OR_TRAILING'):
                f.audit_decoded_size(body,True,128)
        for raw in [b'{"same":1,"same":2}',b'{"value":NaN}',b'[]']:
            with self.subTest(raw=raw),self.assertRaises(f.FenceError):f.audit_decoded_size(raw,False,1024)

    def test_verified_history_does_not_admit_replay_response_tapes_or_an_extra_commit(self):
        f.begin(self.root,self.receipt,self.env)
        self.audit_asset('data/current-classic-verified-history-replay/2099/w02')
        self.commit_audits()
        with self.assertRaisesRegex(f.FenceError,'GENERATED_COMMIT_CHANGED_SOURCE'):f.sealed(self.root,self.receipt,self.env)
        self.audit_asset('data/history-admission-v1/inputs',compressed=False)
        self.commit_audits()
        with self.assertRaisesRegex(f.FenceError,'ONE_GENERATED_COMMIT_ONLY'):f.sealed(self.root,self.receipt,self.env)


class FailurePublicationTests(unittest.TestCase):
    """Exercise the real failure-step shell against a local bare Git remote."""
    git=PublicationFenceTests.git
    advance_elsewhere=PublicationFenceTests.advance_elsewhere

    def setUp(self):
        PublicationFenceTests.setUp(self)
        self.source_root=Path(__file__).resolve().parents[1]
        (self.root/'tools').mkdir()
        for name in ['classic_failure_v1.py','classic_model_v1.py','classic_model_v2.py','publication_guard_v1.py']:
            shutil.copyfile(self.source_root/'tools'/name,self.root/'tools'/name)
        self.git('add','tools');self.git('commit','-m','fictional failure helper source');self.git('push','origin','main')
        self.source=self.git('rev-parse','HEAD')
        self.env.update(GITHUB_SHA=self.source,GITHUB_WORKFLOW_SHA=self.source)
        self.runner=self.base/'runner';self.runner.mkdir()
        self.receipt=self.runner/'publication-fence-12345-1.json'
        f.begin(self.root,self.receipt,self.env)
        self.environment=dict(os.environ,**self.env,RUNNER_TEMP=str(self.runner),RUN_OUTCOME='failure',
                              PAIR_OUTCOME='failure',PYTHONDONTWRITEBYTECODE='1')
        for name in ['GH_TOKEN','GITHUB_TOKEN','GIT_INDEX_FILE']:
            self.environment.pop(name,None)
        workflow=(self.source_root/'.github/workflows/hourly.yml').read_text()
        step=workflow.split('      - name: Preserve terminal failures without publishing a partial forecast\n',1)[1]
        self.command=textwrap.dedent(step.split('        run: |\n',1)[1])

    def execute_failure(self):
        return subprocess.run(['bash','-e','-o','pipefail','-c',self.command],cwd=self.root,
                              env=self.environment,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)

    def verify_only_failure_was_published(self,main_before):
        self.assertEqual(self.git('rev-parse','refs/heads/main',root=self.origin),main_before)
        ref='refs/heads/audit-failures/classic-12345-1'
        commit=self.git('rev-parse',ref,root=self.origin)
        self.assertEqual(self.git('rev-parse',commit+'^',root=self.origin),self.source)
        names=self.git('diff','--name-only',self.source,commit,root=self.origin).splitlines()
        self.assertTrue(names)
        self.assertTrue(all(name.startswith('data/classic-failures/12345-1/')for name in names))
        self.assertEqual(self.git('show',commit+':output/data/week.json',root=self.origin),'{"fictional":1}')
        restored=self.runner/'classic-failure-restored-12345-1/data/classic-failures/12345-1/FAILED.json'
        self.assertTrue(restored.is_file())
        import json
        document=json.loads(restored.read_bytes())
        self.assertEqual(document['state'],'FAILED_ATTEMPT_RETAINED')
        self.assertIs(document['successful_forecast'],False)
        self.assertIs(document['failure_record_publishes_forecasts'],False)
        return commit

    def test_failure_never_commits_previously_staged_partial_output(self):
        (self.root/'output/data/week.json').write_text('{"fictional_partial":true}')
        self.git('add','output/data/week.json')
        result=self.execute_failure()
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        self.verify_only_failure_was_published(self.source)
        self.assertIn('output/data/week.json',self.git('diff','--cached','--name-only'))
        self.assertEqual((self.root/'output/data/week.json').read_text(),'{"fictional_partial":true}')

    def test_failure_remains_durable_when_main_legitimately_advances(self):
        self.advance_elsewhere()
        main=self.git('rev-parse','refs/heads/main',root=self.origin)
        result=self.execute_failure()
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        self.verify_only_failure_was_published(main)


if __name__=='__main__':unittest.main()
