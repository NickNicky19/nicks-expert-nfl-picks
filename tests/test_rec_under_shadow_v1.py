"""No network, live issue, mutable capture or outcome access."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools/context_shadow'))
import rec_under_capture as rec
import rec_under_policy as policy

class ReceptionShadow(unittest.TestCase):
    def test_real_parity(self):
        # Checked against Website report 4b8f181d. These are replay cases only.
        for week,expected in [(13,'903245bd8a17c99fc6503990ea87e48b302d73316736d4c913cadcd03815dff8'),
                              (14,'681ff574ed3907b9663f49388e7b532302615f3b47432ae8ae95190de8ccc9b4')]:
            packet,board,_=rec.bound(ROOT,week)
            before=rec.weekly.digest(board)
            v=rec.derive(ROOT,packet,board)
            self.assertEqual(before,rec.weekly.digest(board))
            self.assertEqual(rec.weekly.digest(v),expected)
            self.assertTrue(all(int(k)<week for k in v['training']))
            self.assertTrue(all('y' not in r and 'state' not in r for r in v['rows']))

    def test_repeated_and_out_of_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            t=Path(folder)
            f=t/'weekly-comparison-capture.json'
            for state in ('REFERENCE_ALREADY_FROZEN','PREPARATION_ONLY','LATE_ORIGIN_SHADOW'):
                f.write_text(json.dumps(dict(state=state,origin=dict(week=15))))
                rec.capture(t,t)
                self.assertEqual(list(t.iterdir()),[f])

    def test_time_bounds(self):
        for w,day in rec.DATES.items():
            at=lambda t:day+'T'+t+'Z'
            p=dict(week=w,origin=dict(preparation_start_utc=at('14:06:00'),input_cutoff_utc=at('14:30:00'),
                issuance_deadline_utc=at('16:00:00'),earliest_kickoff_utc=at('19:00:00')),
                comparison_packet_issued_at=at('14:30:00'),lane='PENDING_PRIMARY_SERVER_PROOF')
            self.assertEqual(rec.lane(p,rec.instant(at('16:00:00'))),'PENDING_BOTH_SERVER_PROOFS')
            self.assertEqual(rec.lane(p,rec.instant(at('16:00:01'))),'LATE_ORIGIN_SHADOW')
            with self.assertRaises(ValueError):rec.lane(p,rec.instant(at('19:00:00')))
            p['comparison_packet_issued_at']=at('14:30:01')
            self.assertEqual(rec.lane(p,rec.instant(at('15:00:00'))),'LATE_ORIGIN_SHADOW')
            p['comparison_packet_issued_at']=at('14:05:59')
            with self.assertRaises(ValueError):rec.lane(p,rec.instant(at('14:30:00')))

    def test_no_spurious_probability_or_agreement(self):
        a=dict(p='1',g='11',k='rec',raw=3.,role=3.,full=3.,line=5.5,eligible=True,provider=True,
               external=True,n=0,base=3.,u=None)
        self.assertIsNone(policy.probability(a,[(1,0.)]*28))
        self.assertIsNone(policy.probability(a,[(i%4,0.)for i in range(24)]))
        self.assertIsNone(policy.probability(dict(a,provider=False),[(i%4,0.)for i in range(30)]))
        self.assertEqual(policy.orders([a])[0]['agree']['under'],[])
        self.assertEqual(policy.orders([a])[0]['cdf']['under'],[])
        b=dict(a,p='2',n=5,u=.60)
        self.assertEqual(policy.orders([b,dict(b,p='1')])[0]['agree']['under'],[1,0])
        self.assertEqual(policy.orders([b,dict(b,p='1')])[0]['cdf']['under'],[1,0])
        self.assertEqual(policy.orders([dict(b,role=5.5)])[0]['agree']['under'],[])
        with self.assertRaises(AssertionError):policy.orders([b,b])

    def test_bad_earlier_capture_is_isolated(self):
        with tempfile.TemporaryDirectory() as d:
            t=Path(d)
            prior=t/rec.folder(16)
            prior.mkdir(parents=True)
            (prior/'REFERENCE.json').write_text('{}')
            rows,sources=rec.history(t,18)
            self.assertEqual(sources[17],'MISSING')
            self.assertTrue(sources[16].startswith('UNUSABLE_PRIOR'))
            self.assertEqual(max(r['w']for r in rows),15)
            with self.assertRaises((KeyError,ValueError,OSError)):rec.bound(t,16)

    def test_synthetic_issue_only_in_temp_and_no_overwrite(self):
        from unittest.mock import patch
        from os import environ
        at='2026-12-23T14:11:00Z'
        o=dict(week=16,preparation_start_utc='2026-12-23T14:06:00Z',input_cutoff_utc='2026-12-23T14:30:00Z',
               issuance_deadline_utc='2026-12-23T16:00:00Z',earliest_kickoff_utc='2026-12-24T18:00:00Z')
        c=dict(state='PENDING_PRIMARY_SERVER_PROOF',origin=o,packet_path=rec.folder(16)+'REFERENCE.json',packet_sha256='a'*64)
        p=dict(origin=o,lane=c['state'],week=16,comparison_packet_issued_at=at)
        with tempfile.TemporaryDirectory() as d, patch.dict(environ,GITHUB_RUN_ID='test',GITHUB_RUN_ATTEMPT='1'), \
             patch.object(rec,'bound',return_value=(p,{},c['packet_sha256'])), \
             patch.object(rec,'derive',side_effect=lambda *args:{'fixture':True}), \
             patch.object(rec.weekly,'live_now',return_value=rec.instant(at)):
            dest=Path(d)
            f=dest/'weekly-comparison-capture.json'
            f.write_text(json.dumps(c))
            rec.capture(dest,dest)
            path,=dest.glob('REC-UNDER-*.json')
            raw=path.read_bytes()
            self.assertIn(rec.sha(raw),path.name)
            self.assertEqual(json.loads(raw)['state'],'PENDING_BOTH_SERVER_PROOFS')
            f.write_text(json.dumps(dict(c,packet_sha256='b'*64)))
            with self.assertRaises(ValueError):rec.capture(dest,dest)
            self.assertEqual(raw,path.read_bytes())
