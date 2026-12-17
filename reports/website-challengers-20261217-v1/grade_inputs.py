"""Statistical outcome adapter, run only after immutable forecast freeze."""
import zipfile
from forecast import *

def key(r):
    return r['w'],r['g'],r['p'],r['k']

def late13():
    import dec14_frozen as f
    audit=REPORTS/'dec14-website-audit-v1'
    r=json.loads((audit/'W13_LATE_RESULTS_V1.json').read_bytes())
    bindings=r['input_bindings']
    stats=json.loads(git(f.CURRENT,bindings['native_stats_path'],bindings['native_stats_sha256']))
    packet=json.loads(git(DATA,'output/data/weekly-comparison-v1/2026/w13/REFERENCE.json',r['reference_sha256']))
    board=json.loads(git(DATA,r['board']['path'],r['board']['sha256']))
    players={p['id']:p for p in board['players']}
    data=json.loads(git('6572a421ae96d20f07b236173ea3ef7046a59efe','pull/dec14_adjudication_v1.json',f.ADMISSION))
    sup={f.key(v):v for v in data['cases'] if v['week']==13 and v['trace_sha256'] in r['matched_trace_sha256']}
    assert len(sup)==len(r['matched_trace_sha256'])
    out={}
    for v in packet['rows']:
        if v['native_category'] not in RULES:continue
        k=(v['game_id'],v['player_id'],v['native_category'])
        original=f.outcome(v,board,players[v['player_id']],stats,set(bindings['qualified_final_games']),{})
        out[(13,*k)]=(v['forecast_value'],*f.overlay(original,sup.get(k)))
    return out

def grades(v3,snapshots):
    body=Path(v3).read_bytes()
    assert sha(body)=='db8bba9c692cdd6a4879651e25d1f739812069ab5fd15e661ce79c82dff841dc'
    with zipfile.ZipFile(v3) as z:
        extra={(v['week'],v['event'],v['player'],v['category']):v for v in json.loads(z.read('adjudications.json'))}
    assert len(extra)==8664
    orig=git(NATIVE,NATIVE_PATH+'graded-cases.json.gz','74bc2c517e4d6e78ebe658bd1d19e35d981a1c701aafa8e692edc8bdf5ab48fb')
    native={}
    for v in json.loads(gzip.decompress(orig)):
        w=v['week']
        if v['tier']!='ORIGINAL_INPUT' or v['lane']!={4:'NATIVE_LAST_BEFORE_GAME',5:'OLDER_PRE_SLATE'}.get(w,'COMMON'):continue
        k=w,v['g'],v['p'],v['k']
        assert k not in native
        native[k]=v
    late=late13()
    w14=json.loads((REPORTS/'week15-recovery-v1/frozen_cases.json').read_bytes())
    late.update({(14,a['game_id'],a['player_id'],a['category']):(a['point'],a['state'],a['actual']) for a in w14['numerical'][2]})
    checked=co.Counter()
    for snap in snapshots:
        for r in snap['rows']:
            k=key(r)
            if k[0]>=15:continue
            if k[0] in (13,14):
                point,status,y=late.pop(k)
                assert point==r['full']
            else:
                old=native.pop(k)
                assert (old['original'],old['book'],old['line'],old['team'],old['pos'],old['opp'])==(r['full'],r['book'],r['line'],r['team'],r['pos'],r['opp']),k
                y=old['actual']
                status='known' if y is not None else 'dnp' if old['participation']=='dnp' else 'unknown'
                r['native']=status,y
                if r['provider'] and k[0]>=6:
                    e=extra.pop(k)
                    assert e['original']==y
                    if e['website_status'].startswith('ADMIT'):
                        assert y is None
                        y=e['lab_value']
                        status='known' if y is not None else 'dnp'
                        assert status=='known' or e['lab_state']=='dnp'
                    checked[status]+=1
            assert status in ('known','dnp','unknown') and (status=='known')==(y is not None)
            r.update(state=status,y=y)
    assert not extra and not native and not late
    assert checked==dict(known=7159,dnp=20,unknown=1485)
    print(checked)

def load():
    raw=(HERE/'FORECASTS.json.gz').read_bytes()
    assert sha(raw)=='fb75a066a27258530f499d4e8ece17cf00ed5acb1b65c9030fb7385703e2fc61'
    return json.loads(gzip.decompress(raw))

if __name__=='__main__':grades(sys.argv[1],load())
