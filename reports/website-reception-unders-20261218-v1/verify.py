"""Independent count checks. Public summary checks need no grade vector."""
import csv,collections,gzip,hashlib,json,sys
from pathlib import Path
here=Path(__file__).resolve().parent
for line in (here/'FREEZE.sha256').read_text().splitlines():
    h,name=line.split()
    assert hashlib.sha256((here/name).read_bytes()).hexdigest()==h
def read(f):return json.loads(gzip.decompress(Path(f).read_bytes()))
a=read(here/'ORDERS.json.gz')
v=read(here/'RESULTS.json.gz')
with (here/'LISTS.csv').open() as f: slots=list(csv.DictReader(f))
assert len(slots)==500
if len(sys.argv)==2:
    file=Path(sys.argv[1])
    assert hashlib.sha256(file.read_bytes()).hexdigest()=='f7a36e6b31c7026ae4b7caef0bd48e8258d560f445d65af72a833be51aa1f6a0'
    labels=read(file)
for s in a['main']:
    w=s['w']
    assert w<15 and all(int(k)<w for k in s['training'])
    for t,li in s['lists'].items():
        chosen=li['under']
        assert len(chosen)==len(set(chosen))==min(12,s['eligible'][t])
        lines=[r for r in slots if int(r['week'])==w and r['policy']==t]
        assert len(lines)==len(chosen)
        for j,(i,slot) in enumerate(zip(chosen,lines,strict=True),1):
            r=s['rows'][i]
            assert (slot['event'],slot['player'],slot['book'],float(slot['under']),slot['first_six'],int(slot['rank']))==(r['g'],r['p'],r['book'],r['line'],str(j<=6),j)
        for k in [6,12]:
            d=v[str(w)][str(k)][t]['own']
            assert d['total']==min(k,len(chosen))==sum(d[x]for x in ['hit','miss','dnp','unknown','push'])
            if len(sys.argv)==2:
                hits=collections.Counter()
                for i in chosen[:k]:
                    r=s['rows'][i]
                    y=labels[w-3][r['index']]
                    hits[y['state'] if y['y'] is None else 'hit' if y['y']<r['line'] else 'miss']+=1
                assert all(d[x]==hits[x]for x in ['hit','miss','dnp','unknown','push'])
for k in ['6','12']:
    for t,d in v['all'][k].items():
        for key in ['hit','miss','unknown','dnp','total']:
            assert d['own'][key]==sum(v[str(w)][k][t]['own'][key] for w in range(6,15))
assert sum(len(s['rows']) for s in a['early'])==448
assert len({(r['g'],r['p']) for s in a['early'] for r in s['rows']})==448
assert sum(r['external'] for s in a['early'] for r in s['rows'])==204
print('Passed 500 memberships, 100 totals, 448 early identities, statistical vector checked:',len(sys.argv)==2)
