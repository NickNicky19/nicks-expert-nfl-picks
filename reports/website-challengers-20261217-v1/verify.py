"""Check the public freeze, case accounting and optional owner-only outcome readback."""
import csv, gzip, hashlib, json, sys
from pathlib import Path
R=Path(__file__).resolve().parent
for item in (R/'PREFREEZE.sha256').read_text().splitlines():
    digest,name=item.split()
    assert hashlib.sha256((R/name).read_bytes()).hexdigest()==digest
def read(name):return json.loads(gzip.decompress((R/name).read_bytes()))
snaps=read('FORECASTS.json.gz')
data=read('adjudicated.json.gz')
assert {s['w']for s in snaps}==set(range(4,16))
assert not any(15 in m['weeks'] for m in data.values())
assert all(not {'state','y','actual','result'}&r.keys() for s in snaps for r in s['rows'])
with (R/'LISTS.csv').open() as f:rows=list(csv.DictReader(f))
assert len(rows)==sum(len(v)for s in snaps for arm in s['lists'].values()for v in arm.values())
for k,d in data.items():
    group=[s for s in snaps if s['w'] in d['weeks']]
    assert sum(len(s['rows'])for s in group)==sum(d['counts'].values())==d['expected']
    assert sum(r['external'] for s in group for r in s['rows'])==sum(d['offered_status'].values())==d['offers']
    for cat in d['categories'].values():
        assert cat['provider']['available']+cat['history']['available']==cat['all']['available']
    for a,x in d['arms'].items():
        for policy in ['strict','ordinary']:
            c=x[policy]['all']
            assert c['total']==d['offers']==sum(c[p]for p in ['abstain','unavailable','hit','miss','push','unknown','dnp'])
        if 'six' in x:
            assert sum(x['six']['tickets'].values())==len(group)
            for side in ('over','under'):
                assert x[side]['own']['total']==sum(len(s['lists'][a][side])for s in group)
                assert x[side]['matched']['total']==x[side]['full_matched']['total']
if len(sys.argv)>1:
    raw=Path(sys.argv[1]).read_bytes()
    assert hashlib.sha256(raw).hexdigest()=='f7a36e6b31c7026ae4b7caef0bd48e8258d560f445d65af72a833be51aa1f6a0'
    for s,grades in zip(snaps[:-1],json.loads(gzip.decompress(raw)),strict=True):
        assert len(grades)==len(s['rows'])
        for arm,lists in s['lists'].items():
            for side,slots in lists.items():
                wins=loss=0
                for i in slots:
                    y=grades[i]['y'];line=s['rows'][i]['line']
                    if y is not None:
                        assert y!=line
                        if (y>line)==(side=='over'):wins+=1
                        else:loss+=1
                c=data[str(s['w'])]['arms'][arm][side]['own']
                assert (c['hit'],c['miss'])==(wins,loss)
print('PASS',len(data),'periods',len(rows),'list slots including W15, private parity','PASS' if len(sys.argv)>1 else 'SKIPPED (public only)')
