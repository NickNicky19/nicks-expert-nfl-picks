"""Frozen pregame comparison only. No grade imports or acquisition."""
from pathlib import Path
import sys
HERE_O=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE_O.parent/'website-workload-20261218-v1'))
from project import *
NAME='intensity'

def component(p,k,strict=True):
    proj=p.get('proj') or {}
    v=stat_value(k,proj,projection=True)
    meta=proj.get('_presence')
    if strict or meta:
        if not meta or meta.get('version')!=PRESENCE or meta.get('kind')!='projection':return None
        if k not in meta['present_fields'] or meta['original_components'].get(k)!=v:return None
    return v

def unique_qbs(players,rows):
    heads=co.defaultdict(list)
    saved={(r['g'],r['p']):r for r in rows if r['k']=='pass_att' and r['provider']}
    for p in players.values():
        if p['pos']!='QB':continue
        value=component(p,'pass_att',False)
        if value is None or value<=0:continue
        r=saved.get((p['game_id'],p['id']))
        key=p['game_id'],p['team'],p['opp']
        if r:
            assert r['base']==value and (r['g'],r['team'],r['opp'])==key
        heads[key].append((p['id'],value) if r else None)
    return {k:v[0] for k,v in heads.items() if len(v)==1 and v[0]}

def estimate(t,c,A,pairs):
    assert 0<=c<=t and t>0 and A>0 and all(x>=0 and a>0 for x,a in pairs)
    v=A*(sum(x for x,a in pairs)+4*t)/(sum(a for x,a in pairs)+4*A)
    return round(v*c/t,2),v

def predict(r,p,current,earlier):
    def fallback(reason):return dict(intensity=r['raw'],reason=reason)
    if r['k']!='rec':return fallback('unchanged')
    if not r['provider']:return fallback('history')
    t,c=component(p,'rec_tgt'),component(p,'rec')
    if t is None or c is None or not (t>0 and 0<=c<=t and c==r['base']):return fallback('components')
    q=current.get((r['g'],r['team'],r['opp']))
    if not q:return fallback('qb')
    history=[]
    for j,s,o in played(p,r['w']):
        assert 1<=j<r['w']
        rec=earlier.get((j,r['p']))
        if not rec:continue
        old,proxy=rec
        if not proxy or not (old['w']==j and old['p']==r['p'] and old['pos']==r['pos']
            and old['team']==r['team'] and old['opp']==s['_presence']['original_row']['opponent']):continue
        x=stat_value('rec_tgt',s)
        if x is None:continue
        assert x==o['rec_tgt'] and int(x)==x and x>=0
        history.append((j,old['g'],proxy[0],x,proxy[1]))
    if len(history)<4 or history[1][0]<r['w']-4:return fallback('history_support')
    counts=[x for _,_,_,x,a in history]
    point,v=estimate(t,c,q[1],[(x,a) for _,_,_,x,a in history])
    z=dict(intensity=point,reason='native',used_weeks=[h[0]for h in history],
           proxy=q[0],A=q[1],projected_targets=t,revised_targets=v,catch_rate=c/t)
    if r['external'] and sum(counts)>0:
        assert r['line']%1==.5
        z.update(p0=tail(counts,t,c/t,r['line']),p1=tail(counts,v,c/t,r['line']))
    return z

def step(s,b,prior):
    w=s['w'];assert b['season']==2026 and b['week']==w and 6<=w<=14
    assert all(j<w for j,i in prior)
    assert all(g['state']=='pre' and st.clock(g['kickoff'])>st.clock(s['at']) for g in b['games'])
    players={p['id']:p for p in b['players']}
    assert len(players)==len(b['players'])
    qb=unique_qbs(players,s['rows']);items=[];new={}
    for r in s['rows']:
        pid=r['p'];p=players[pid]
        assert r['w']==w and (p['game_id'],p['pos'],p['team'],p['opp'])==(r['g'],r['pos'],r['team'],r['opp'])
        items.append(predict(r,p,qb,prior))
        if r['k']=='rec':
            assert (w,pid) not in new
            new[w,pid]=(r,qb.get((r['g'],r['team'],r['opp'])))
    rows=[dict(r,**d)for r,d in zip(s['rows'],items,strict=True)]
    assert select(rows,'raw')==s['lists']['raw']
    prior.update(new)
    return dict(w=w,source=s['source']['sha256'],outputs=items,lists=select(rows,NAME))

def generate(name):
    if not __debug__:raise ValueError('Assertions required')
    prior={};out=[]
    for s in read():
        if not 6<=s['w']<=14:continue
        src=s['source']
        v=step(s,json.loads(git(src['revision'],src['path'],src['sha256'])),prior)
        print(s['w'],co.Counter(i['reason'] for i in v['outputs']))
        out.append(v)
    assert [s['w']for s in out]==list(range(6,15))
    body=gzip.compress(encode(dict(parent=FROZEN,boards=out)),mtime=0)
    with Path(name).open('xb')as f:f.write(body)
    print(sha(body),len(body))
if __name__=='__main__':generate(sys.argv[1])
