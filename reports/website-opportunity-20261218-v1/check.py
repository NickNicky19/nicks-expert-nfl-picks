"""Check frozen commitments, result arithmetic and aggregate grade coverage, without calling the study scorer."""
from pathlib import Path
import hashlib,sys,csv,gzip,json,math
from collections import Counter,defaultdict
from statistics import mean
if not __debug__:raise ValueError('Assertions required')
root=Path(__file__).resolve().parent
def read(p,h):
    data=p.read_bytes()
    assert hashlib.sha256(data).hexdigest()==h
    return json.loads(gzip.decompress(data))
points=read(root/'POINTS.json.gz','1dab9b3268f075e3939c1981656894ee0285d9d0aa8e8adfd83adf6a8e01f30f')
parent=read(root.parent/'website-challengers-20261217-v1/FORECASTS.json.gz',points['parent'])
ss=[s for s in parent if 6<=s['w']<=14]
results=json.loads(gzip.decompress((root/'RESULTS.json.gz').read_bytes()))
grades={}
if len(sys.argv)>1:
    labels=read(Path(sys.argv[1]),'f7a36e6b31c7026ae4b7caef0bd48e8258d560f445d65af72a833be51aa1f6a0')
    grades={s['w']:x for s,x in zip(parent[:-1],labels,strict=True) if 6<=s['w']<=14}
    assert len(grades)==9
all_errors=[];brier=[];unresolved=defaultdict(set);fallback=set();counts=Counter()
for s,v in zip(ss,points['boards'],strict=True):
    w=s['w'];assert v['w']==w and v['source']==s['source']['sha256']
    for r,t in zip(s['rows'],v['outputs'],strict=True):
        counts[t['reason']]+=1
        if t['reason']=='native':
            assert 4<=len(t['used_weeks'])==len(set(t['used_weeks'])) and 6<=min(t['used_weeks'])<=max(t['used_weeks'])<w
            assert t['intensity']==round(t['revised_targets']*r['base']/t['projected_targets'],2)
        else:assert t['intensity']==r['raw']
    for side,ids in v['lists'].items():
        assert len(ids)==len({s['rows'][i]['p']for i in ids})==12
    if not grades:continue
    for r,t,outcome in zip(s['rows'],v['outputs'],grades[w],strict=True):
        if not r['provider']:
            key=(w,r['g'],r['p'])
            fallback.add(key)
            if outcome['state']=='unknown':unresolved[key].add(r['k'])
        if t['reason']=='native' and outcome['state']=='known':
            all_errors.append(abs(t['intensity']-outcome['y']))
            if 'p1'in t:brier.append((t['p1']-(outcome['y']>r['line']))**2)
    for part,side,n in [('under','under',12),('six','under',6),('over','over',12)]:
        c=Counter()
        for i in v['lists'][side][:n]:
            o=grades[w][i];line=s['rows'][i]['line']
            if o['state']!='known':c[o['state']]+=1
            else:
                assert o['y']!=line
                c['hit'if (o['y']>line)==(side=='over') else 'miss']+=1
        q=results[str(w)]['lists'][part]['intensity']
        assert all(q['own'][k]==c[k] for k in ('hit','miss','unknown','dnp','push'))
        if part=='six':assert q['tickets']=={('failed' if c['miss'] else 'all_hit' if c['hit']==6 else 'incomplete'):1}
print(dict(counts))
if grades:
    q=results['system']
    assert math.isclose(mean(all_errors),q['population']['native']['numerical']['intensity']['mae'],abs_tol=1e-12)
    assert math.isclose(mean(brier),q['probability']['paired']['p1']['brier'],abs_tol=1e-12)
    print('Verified numerical and Brier denominators',len(all_errors),len(brier))
    print('Fallback player-games, with unknown, unique unknown pairs, rec & rec_yd both unknown, games with unknown, external fallback count')
    print(len(fallback),len(unresolved),sum(map(len,unresolved.values())),sum({'rec','rec_yd'}<=v for v in unresolved.values()),len({j for _,j,_ in unresolved}),sum(r['external'] and not r['provider'] for s in ss for r in s['rows']))
    group=Counter()
    for s in ss:
        for r,o in zip(s['rows'],grades[s['w']],strict=True):
            if r['external']:group['provider' if r['provider'] else 'history',o['state']]+=1
    print('Offered',group)
    for name in ['raw','role','full']:
        print(name,[(sd,sum(not s['rows'][i]['provider'] for s in ss for i in s['lists'][name][sd]))for sd in ('over','under')])
