"""Verify partition, ordering, and optional restricted statistical settlement."""
import csv,gzip,json,sys,hashlib
from collections import Counter
from pathlib import Path
p=Path(__file__).parent
for line in (p/'FREEZE.sha256').read_text().splitlines():
    h,f=line.split()
    assert hashlib.sha256((p/f).read_bytes()).hexdigest()==h
def read(f):return json.loads(gzip.decompress(f.read_bytes()))
old=read(p.parent/'website-challengers-20261217-v1'/'FORECASTS.json.gz')
extension=read(p/'SHADOW.json.gz')
results=read(p/'RESULTS.json.gz')
for d in results.values():
    assert sum(d['coverage'].values())==d['points']==sum(d['outcomes'].values())
    assert 15 not in d['weeks']
    for arm,by_side in d['depth'].items():
        for side,m in by_side.items():
            for field in ['total','hit','miss','unknown','dnp','push']:
                assert sum(m[k]['record'][field]for k in ['1-6','7-12','13-24','25+'])==m['all_eligible']['record'][field]
                assert sum(k[field]for k in m['1-12']['by_category'].values())==m['1-12']['record'][field]
            assert sum(d['selection'][arm]['six']['tickets'].values())==len(d['weeks'])
            for test in ('ordinary','strict'):
                x=d['decisions'][arm]['all'][test]['all']
                assert d['offers']==sum(x[k]for k in ['hit','miss','unknown','dnp','push','abstain'])
rows=list(csv.DictReader((p/'ORDER.csv').open()))
board={s['w']:s for s in old if s['w']>=6}
assert len(rows)==sum(len(l) for s in extension['boards']for a in s['orders'].values()for l in a.values())
for s in extension['boards']:
    base=board[s['week']]
    for arm,f in s['orders'].items():
        for side,v in f.items():
            if arm!='volume':assert v[:12]==base['lists'][arm][side]
            assert len(set(base['rows'][i]['p']for i in v))==len(v)
print('OK',len(rows),'ordered slots',len(results),'scopes')
if len(sys.argv)>1:
    raw=Path(sys.argv[1]).read_bytes()
    assert hashlib.sha256(raw).hexdigest()=='f7a36e6b31c7026ae4b7caef0bd48e8258d560f445d65af72a833be51aa1f6a0'
    grades={s['w']:g for s,g in zip(old[:-1],json.loads(gzip.decompress(raw)),strict=True) if s['w']>=6}
    changes={k:Counter()for k in ['common','role_only','full_only']}
    for s in extension['boards'][:-1]:
        w=s['week'];frame=board[w]['rows'];g=grades[w]
        def state(i,side):
            y=g[i]['y']
            if y is None:return g[i]['state']
            assert y!=frame[i]['line']
            return 'hit' if (y>frame[i]['line'])==(side=='over') else 'miss'
        for a,f in s['orders'].items():
            for side,v in f.items():
                for cut,idx in [('1-12',v[:12]),('13+',v[12:]),('all_eligible',v)]:
                    counts=Counter(state(i,side) for i in idx)
                    assert all(counts[k]==results[str(w)]['depth'][a][side][cut]['record'][k]for k in ['hit','miss','dnp','unknown'])
        f,r=(set(s['orders'][a]['under'][:12])for a in ('full','role'))
        for k,idx in zip(changes,(r&f,r-f,f-r)):
            changes[k].update(state(i,'under')for i in idx)
    print('Private grade and swap verification passed',changes)
