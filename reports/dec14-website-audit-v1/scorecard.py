"""Rebuild the displayed scorecard from the original evidence plus explicit deltas. No network."""
from collections import Counter
from pathlib import Path
import json, hashlib, statistics, math
D=Path(__file__).resolve().parent
def read(name):
    return json.loads((D/(name+'.json')).read_bytes())
def sha(name):
    return hashlib.sha256((D/name).read_bytes()).hexdigest()
def locate(obj, pointer):
    for part in pointer.split('/')[1:]:
        obj=obj[int(part)] if isinstance(obj,list) else obj[part]
    return obj
def wl(x):
    return f"{x['hit']}–{x['miss']}"
def summary(x):
    assert x['issued']==x['hit']+x['miss']+x['unknown']+x['pending_game']+x['dnp']+x['push']
    assert x['requested']==x['issued']+x['unfilled']
    return f"{wl(x)} / {x['dnp']} / {x['unknown']} / {x['pending_game']}"
e=read('FROZEN_RESULTS_V1')
d=read('FROZEN_DNP_DELTA_V2')
c=read('dec14_adjudicated_cases')
assert d['parent_results_sha256']==sha('FROZEN_RESULTS_V1.json')
assert d['source_sha256']==sha('aiyuk.json')
for path,digest in e['bodies'].items():
    assert sha(path)==digest
for shift in d['changed_counts']:
    t=locate(e,shift['pointer'])
    assert all(t[k]==v for k,v in shift['before'].items())
    assert sum(shift['before'].values())==sum(shift['after'].values())
    t.update(shift['after'])
for update in d['case_changes']:
    r=locate(c,update['pointer'])
    assert r['reference_index']==update['reference_index'] and r['player_id']=='6803' and r['game_id']=='401873113'
    for fld in update['fields']:
        parent,_,key=fld.rpartition('/')
        t=r[parent] if parent else r
        assert t[key]=='unknown'
        t[key]='dnp'
m=e['editions']['dec14_adjudicated']
l=read('RETAINED_GRADE_V1')
slots=read('RETAINED_SLOTS')
assert len(slots)==len({(r['week'],r['game_id'],r['player_id'],r['category']) for r in slots})==4477
assert all(r['original']==r['grade'] or r['original']=='unresolved' for r in slots)
print('# December 14 statistical scorecard')
print('\n## Retained editions, including pending leans\n')
print('|Week|Issued|Prior W–L|Missing after final, prior|Revised W–L|DNP|Still missing after final|Pending|Top O W–L|Top U W–L|')
print('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
for w in sorted(l['weeks'],key=lambda x:x['week']):
    week=w['week']
    z=read('summary')[str(week)]
    rows=[r for r in slots if r['week']==week]
    for v,key in [('original','original'),('revised','grade')]:
        assert Counter(z[v])==Counter(r[key] for r in rows)
    q=z['revised']
    assert w['leans']['issued']==len(rows)==z['issued']
    assert all(q[k]==w['leans'][k] for k in ('hit','miss','pending_game','dnp','push'))
    print(f"|{week}|{len(rows)}|{wl(z['original'])}|{z['original']['unresolved']}|{wl(q)}|{q['dnp']}|{q['unresolved']}|{q['pending_game']}|{wl(w['top_over'])}|{wl(w['top_under'])}|")
print('\nRetained Top lists are archived selections. Slot availability, statistical DNPs and pending outcomes follow.')
for side in ['top_over','top_under']:
    x=l['cumulative'][side]
    print(f"\n* {side} {wl(x)}, {x['issued']} issued, {x['dnp']} DNP, {x['pending_game']} pending and {x['unfilled']} unfilled.")
print('\n## Week 14 numerical points on matched outcomes\n')
print('Each strength used 1,345 provider and 286 history bases. Values within a cell are MAE / RMSE / mean signed error (prediction minus actual). Provider and fallback results remain distinct. Unknowns, pending and DNP count once per original point.\n')
def num(x):
    if not x['known']:
        return '—'
    return ' / '.join(format(x[k],'.3f') for k in ['mae','rmse','bias'])
for group in ['all','provider_projection','qualified_history_average']:
    print('### '+group.replace('_',' ')+'\n')
    print('|Category|Known / total|DNP / unknown / pending|None|Half|Full|')
    print('|---|---:|---:|---:|---:|---:|')
    for cat in m['arms'][0]['categories']:
        metrics=[]
        for arm,rows in zip(m['arms'],c['numerical']):
            r=[x for x in rows if x['category']==cat and (group=='all' or x['base_source']==group)]
            x=arm['categories'][cat]['numerical'][group]
            assert len(r)==x['available']
            assert all(sum(t['state']==s for t in r)==x[s] for s in ['known','dnp','unknown','pending_game'])
            diffs=[t['point']-t['actual'] for t in r if t['state']=='known']
            if diffs:
                scores=[statistics.fmean(map(abs,diffs)),math.sqrt(statistics.fmean(v*v for v in diffs)),statistics.fmean(diffs)]
                for score,key in zip(scores,['mae','rmse','bias']):
                    assert math.isclose(score,x[key],abs_tol=1e-10)
            metrics.append(num(x))
        print(f"|{cat}|{x['known']} / {len(r)}|{x['dnp']} / {x['unknown']} / {x['pending_game']}|"+'|'.join(metrics)+'|')
    print()
print('## Separate late Website studies\n')
print('Cells show W–L / DNP / unknown after final / pending game. No sportsbook settlement established. Full lists, exclusions, overlaps and the game bootstrap are in the linked JSON. Weeks are separate exposed observations.\n')
for week,study in [(14,m),(13,read('W13_LATE_RESULTS_V1')['editions']['subset_supplement'])]:
    print('### W'+str(week)+'\n')
    print('|α|Product|Over|Under|Combined|Abstained|')
    print('|---|---|---:|---:|---:|---:|')
    for arm in study['arms']:
        for product in ['strict','ordinary']:
            x=arm[product]
            assert x['abstained']+x['combined']['issued']==x['opportunities']
            print(f"|{arm['alpha']}|{product}|{summary(x['over'])}|{summary(x['under'])}|{summary(x['combined'])}|{x['abstained']}|")
    print('\n|α|Top Overs|Top Unders|First six Unders|All six|')
    print('|---|---:|---:|---:|---|')
    for arm in study['arms']:
        z=arm['lists']
        print(f"|{arm['alpha']}|{summary(z['over']['counts'])}|{summary(z['under']['counts'])}|{summary(z['first_six']['counts'])}|{z['first_six']['ticket']}|")
    if week == 14: print()
