"""Offline statistical join only. This cannot authenticate an artifact's publication time."""
from measure import *
import re
sys.path.insert(0,str(Path.cwd()/'tools/context_shadow'))
import rec_under_capture as cap

def joined(v,commit,digest):
    w=v['w']
    assert re.fullmatch('[0-9a-f]{40}',commit) and re.fullmatch('[0-9a-f]{64}',digest)
    p,b,h=cap.bound(cap.ROOT,w)
    assert v['reference']==h
    # This is an independent parity check only. Grade the unchanged packet indices.
    check=cap.derive(cap.ROOT,p,b)
    assert all(encode(check[k])==encode(v[k]) for k in check)
    path=cap.folder(w)
    grade=json.loads(git(commit,path+'GRADE-'+digest+'.json',digest))
    inputs=grade['input_bindings']
    assert h==inputs['packet_sha256'] and sha(git(commit,path+'REFERENCE.json'))==h
    assert inputs['grader_code_sha256']==sha(Path(st.grade.__file__).read_bytes())
    def get(key):
        return json.loads(git(commit,inputs[key+'_path'],inputs[key+'_sha256']))
    games=get('final_games');stats=get('native_stats')
    assert (games['season'],games['week'])==(2026,w)
    ids={g['id'] for g in games['games'] if g['completed'] and g['state']=='post'}
    assert ids==set(inputs['qualified_final_games'])=={g['id']for g in b['games']}
    ref=cap.weekly.grade_reference(p,b,stats,ids)
    for k in ('numerical','ordinary_margin','strict_direction','first_six','full_selection'):
        assert grade[k]==ref[k]
    players={(a['game_id'],a['id']):a for a in b['players']}
    for r in v['rows']:
        assert not {'state','y'}&r.keys()
        player=players[r['g'],r['p']]
        entry=st.grade._bound_stats(b,player,stats.get(r['p']),game_id=r['g'])
        y,state=st.grade._prop_result(dict(key='rec',line=r['line']),'over',entry)
        r.update(y=y,state='known' if y is not None else 'dnp' if state=='dnp' else 'unknown')
    return report([v])

def main(member,commit,digest,destination):
    file=Path(member)
    raw=file.read_bytes()
    assert file.name=='REC-UNDER-'+sha(raw)+'.json'
    v=json.loads(raw)
    assert v['version']==VERSION and v['w'] in cap.DATES and v['production'] is False
    for f in ('rec_under_policy.py','rec_under_capture.py'):
        assert v['source_code'][f]==sha((Path(cap.__file__).parent/f).read_bytes())
    p,_,_=cap.bound(cap.ROOT,v['w'])
    assert v['origin']==p['origin'] and v['state']==cap.lane(p,cap.instant(v['issued_at']))
    item=dict(member=sha(raw),grade=digest,commit=commit,reference=v['reference'],
              status='STATISTICAL_ONLY_REQUIRES_SEPARATE_ISSUANCE_AUDIT',results=joined(v,commit,digest))
    with Path(destination).open('xb') as f:f.write(encode(item))
if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    main(*sys.argv[1:])
