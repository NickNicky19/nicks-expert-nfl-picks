"""Exercise W14 native grade, then check the distinct field-adjudicated revision."""
from future_grade import *
p,b,h=cap.bound(cap.ROOT,14)
v=cap.derive(cap.ROOT,p,b)
v.update(reference=h)
native=joined(v,'20f2f70fcaefccf947c3704583ff2880e74725fd','9cb7c4c46554490869ce06adc04155c702c04ed0c1a1de7e83c8681c9bec4d84')
assert native['offer_states']==dict(known=129,unknown=22)
assert native['mixed']['role']==tally(['hit','unknown'])
print('W14 native',native['offer_states'],native['6']['role']['own'])
base=Path(__file__).parent
cases=json.loads(git('8be0c56202be136e7a418de17786f08511988701','reports/week15-recovery-v1/frozen_cases.json'))
supp={(r['game_id'],r['player_id']):r for r in cases['numerical'][2] if r['category']=='rec'}
edits=co.Counter()
for r in v['rows']:
    extra=supp.pop((r['g'],r['p']))
    assert r['full']==extra['point']
    edits[(r['state'],extra['state'])]+=1
    if r['state']=='known':assert r['y']==extra['actual']
    r.update(state=extra['state'],y=extra['actual'])
assert not supp
print('Independent W14 revision comparison',edits)
q=report([v])
a=json.loads(gzip.decompress((base/'RESULTS.json.gz').read_bytes()))['14']
for field in ('6','12','coverage','mixed','offer_states'):
    assert encode(q[field])==encode(a[field]),field
assert q['probability']['all']==a['probability']['all']
assert q['probability']['matched_cal']['n']==0
print('W14 supplemental statistical and selection parity passed, no legacy CAL in companion')
