"""Standard library readback, optionally with the authorized aligned outcome vector."""
import json,gzip,csv,sys,hashlib
from pathlib import Path
from collections import Counter
D=Path(__file__).parent
for line in (D/'FREEZE.sha256').read_text().splitlines():
    h,name=line.split()
    assert hashlib.sha256((D/name).read_bytes()).hexdigest()==h
x=json.loads(gzip.decompress((D/'RANKS.json.gz').read_bytes()))
raw=(D.parent/'website-challengers-20261217-v1'/'FORECASTS.json.gz').read_bytes()
assert hashlib.sha256(raw).hexdigest()==x['points']
old=json.loads(gzip.decompress(raw))
snaps={s['w']:s for s in old if s['w']>=6}
res=json.loads(gzip.decompress((D/'RESULTS.json.gz').read_bytes()))
assert all(15 not in c['weeks']for c in res.values())
labels={}
if len(sys.argv)>1:
    b=Path(sys.argv[1]).read_bytes()
    assert hashlib.sha256(b).hexdigest()=='f7a36e6b31c7026ae4b7caef0bd48e8258d560f445d65af72a833be51aa1f6a0'
    labels={s['w']:g for s,g in zip(old[:-1],json.loads(gzip.decompress(b)),strict=True)if s['w']>=6}
slots=list(csv.DictReader((D/'ORDER.csv').open()))
members={(int(r['week']),r['method'],r['side'],int(r['rank'])):r for r in slots}
assert len(slots)==len(members)
seen=0
for v in x['boards']:
    w=v['w'];s=snaps[w];rows=s['rows']
    assert v['source']==s['source']['sha256']
    for sd in ('over','under'):
        base=v['orders']['full'][sd]
        for a,d in v['orders'].items():
            L=d[sd]
            if a in ('agree','error','spread'):assert sorted(L)==sorted(base)
            else:assert L[:12]==s['lists'][a][sd]
            if a=='spread':assert set(L[:12])==set(base[:12])
            assert len({rows[i]['p']for i in L})==len(L)
            for j,i in enumerate(L,1):
                seen+=1
                r=members[w,a,sd,j];o=rows[i]
                assert (r['game'],r['player_id'],r['category'],r['book'],float(r['line']))==(o['g'],o['p'],o['k'],o['book'],o['line'])
            if w not in labels:continue
            for k in ('3','6','12','24','all'):
                counts=Counter()
                for i in L[:None if k=='all' else int(k)]:
                    g=labels[w][i];y=g['y']
                    if y is None:counts[g['state']]+=1
                    else:
                        assert y!=rows[i]['line']
                        counts['hit' if (y>rows[i]['line'])==(sd=='over') else 'miss']+=1
                q=res[str(w)]['ranking'][sd][k][a]['own']
                assert all(q[f]==counts[f]for f in ['hit','miss','dnp','unknown','push'])
assert seen==len(members)
print(seen,'slots,',len(res),'scopes,',len(labels),'weeks with independently recalculated statistical settlement')
