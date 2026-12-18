"""Check public slots, counters and optionally the restricted statistical labels without the study scorer."""
from pathlib import Path
import csv,sys,gzip,json,hashlib
from collections import Counter,defaultdict
if not __debug__:raise ValueError('Assertions required')
root=Path(__file__).resolve().parent
digest=lambda b:hashlib.sha256(b).hexdigest()
decode=lambda b:json.loads(gzip.decompress(b))
for line in (root/'FREEZE.sha256').read_text().splitlines():
    h,f=line.split()
    assert digest((root/f).read_bytes())==h
raw=(root.parent/'website-challengers-20261217-v1'/'FORECASTS.json.gz').read_bytes()
assert digest(raw)=='fb75a066a27258530f499d4e8ece17cf00ed5acb1b65c9030fb7385703e2fc61'
old=decode(raw)
rows={s['w']:s for s in old}
grades={}
if len(sys.argv)>1:
    vec=Path(sys.argv[1]).read_bytes()
    assert digest(vec)=='f7a36e6b31c7026ae4b7caef0bd48e8258d560f445d65af72a833be51aa1f6a0'
    grades={s['w']:v for s,v in zip(old[:-1],decode(vec),strict=True) if 6<=s['w']<=14}
    assert set(grades)==set(range(6,15))
orders=decode((root/'ORDERS.json.gz').read_bytes())['boards']
assert [b['w']for b in orders]==list(range(6,15))
slots=iter(csv.DictReader((root/'ORDER.csv').open()))
seen=0
replacements=defaultdict(Counter)
for b in orders:
    w=b['w'];s=rows[w];r=s['rows']
    assert b['source']==s['source']['sha256']
    for sd in ('over','under'):
        for a in ('error','full','role','defense','workload','peers'):
            ids=b['orders'][a][sd]
            assert len(set(r[i]['p']for i in ids))==len(ids)
            if a!='role':assert set(ids)==set(b['orders']['full'][sd])
            if a in ('full','role'):assert ids[:12]==s['lists'][a][sd]
            for j,i in enumerate(ids,1):
                v=next(slots);o=r[i];seen+=1
                assert (int(v['week']),v['arm'],v['side'],int(v['rank']))==(w,a,sd,j)
                assert (v['game'],v['player'],v['category'],v['book'],float(v['line']),float(v['point']))==(o['g'],o['p'],o['k'],o['book'],o['line'],o['role' if a=='role'else 'full'])
                if grades and w>=9 and sd=='under' and a=='peers' and j<=6 and i not in b['orders']['error'][sd][:6]:
                    y=grades[w][i]['y'];assert y is not None and y!=o['line']
                    replacements[v['status']]['hit' if y<o['line'] else 'miss']+=1
assert next(slots,None) is None
results=decode((root/'RESULTS.json.gz').read_bytes())
count=0
for label,doc in results.items():
    weeks=doc['weeks']
    assert set(weeks)<=set(range(6,15))
    for sd,types in doc['records'].items():
        for k,arms in types.items():
            for a,v in arms.items():
                count+=1
                total=Counter();tickets=Counter();num=0
                for b in orders:
                    w=b['w']
                    if w not in weeks:continue
                    ids=b['orders'][a][sd][:None if k=='all'else int(k)]
                    num+=len(ids)
                    if not grades:continue
                    t=Counter()
                    for i in ids:
                        y=grades[w][i]['y'];line=rows[w]['rows'][i]['line']
                        if y is None:t[grades[w][i]['state']]+=1
                        elif y==line:t['push']+=1
                        else:t['hit' if (y>line)==(sd=='over') else 'miss']+=1
                    total.update(t)
                    if k=='6':
                        tickets['no_ticket' if len(ids)<6 else 'failed' if t['miss'] else 'all_hit' if t['hit']==6 else 'incomplete']+=1
                q=v['own']
                assert num==q['total']==sum(q[z] for z in ('hit','miss','push','unknown','dnp'))
                assert q['n']==q['hit']+q['miss']
                if grades:
                    assert all(q[f]==total[f] for f in ('hit','miss','dnp','unknown','push'))
                    assert dict(tickets)==v['tickets']
print('slots',seen,'cells',count,'private statistical weeks',len(grades),'W9–14 first-six Under additions',dict(replacements))
