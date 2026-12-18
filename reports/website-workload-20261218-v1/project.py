"""Pre-outcome local Website shadow. Run with the parent study and pinned checkout."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
PARENT=ROOT.parent/'website-challengers-20261217-v1'
sys.path.insert(0,str(PARENT))
from forecast import *
ARMS4=('full','role','raw','volume')
PRESENCE='nfl-data-presence-strict-v3'
FROZEN='fb75a066a27258530f499d4e8ece17cf00ed5acb1b65c9030fb7385703e2fc61'
def read():
    body=(PARENT/'FORECASTS.json.gz').read_bytes()
    assert sha(body)==FROZEN
    return json.loads(gzip.decompress(body))

def played(p,w):
    history=log(p,w)
    result=[]
    for j,(opp,team,s,f) in sorted(history.items(),reverse=True):
        meta=s.get('_presence',{})
        if (not team or team!=p['team'] or not opp or opp==team or
            meta.get('version')!=PRESENCE or meta.get('source_context',{}).get('adapter')!='sleeper-week-stats-v1'):
            continue
        orig=meta['original_row']['stats']
        if not (orig.get('gp')==1 or (orig.get('off_snp',0) or 0)>0):continue
        result.append((j,s,orig))
    return result

def shift(v,values):
    recent=values[:2]
    older=[x for x in values[2:] if x is not None]
    if len(recent)<2 or None in recent or len(older)<2:return None
    return v+min(v/4,max(-v/4,(mean(recent)-mean(older))/4))

def tail(targets,vol,prob,line):
    """Scaled empirical target law, linear rounding mixture, exact catch tail."""
    def one(n):
        return sum(math.comb(n,j)*prob**j*(1-prob)**(n-j) for j in range(int(line)+1,n+1))
    avg=mean(targets)
    pieces=[]
    for t in targets:
        z=t*vol/avg;n=math.floor(z);frac=z-n
        pieces.append((1-frac)*one(n)+frac*one(n+1))
    p=mean(pieces)
    assert -1e-12<=p<=1+1e-12
    return max(0,min(1,p))

def project(r,player,hist):
    def fallback(reason):return dict(volume=r['raw'],support=reason)
    if not r['provider']:return fallback('history_base')
    proj=player.get('proj') or {}
    meta=proj.get('_presence',{})
    if meta.get('version')!=PRESENCE or meta.get('kind')!='projection':return fallback('non_strict')
    def component(k):
        v=stat_value(k,proj,projection=True)
        if v is not None and v==meta['original_components'].get(k) and k in meta['present_fields']:return v
    if len(hist)<4 or hist[1][0]<r['w']-4:return fallback('short_or_stale')
    keys=['rush_yd','rec_yd'] if r['k']=='rush_rec_yd' else [r['k']]
    bases=[component(k) for k in keys]
    if None in bases or abs(sum(bases)-r['base'])>1e-8:return fallback('base_mismatch')
    points=0;info={};ps={}
    for k,b in zip(keys,bases):
        col='pass_att' if k.startswith('pass') else 'rush_att' if k.startswith('rush') else 'rec_tgt'
        v=component(col)
        if v is None or v<=0:return fallback('no_projection')
        counts=[]
        for week,s,orig in hist:
            t=stat_value(col,s)
            if t is not None:assert t==orig[col] and t>=0 and t==int(t)
            counts.append(t)
        new=shift(v,counts)
        if new is None:return fallback('missing_counts')
        old=[i for i in counts[2:] if i is not None]
        info[col]=dict(v=v,updated=new,recent=counts[:2],weeks=[j for j,s,o in hist[:2]],older=mean(old),n=len(old))
        points+=b*new/v
        if k=='rec' and r['external'] and 0<=b<=v and sum(old+counts[:2])>0:
            ps=dict(p0=tail(old+counts[:2],v,b/v,r['line']),p1=tail(old+counts[:2],new,b/v,r['line']))
    return dict(volume=round(points,2),support='native',workload=info,**ps)

def ranked(rows,arm):
    # Uncap in memory only. Preserve native selection and tie semantics, then check prefix parity.
    cfg=ranking.POLICY
    saved=cfg['top_n']
    try:
        cfg['top_n']=len(rows)
        lists=select(rows,arm)
    finally:cfg['top_n']=saved
    assert saved==12 and all(len({rows[i]['p']for i in ids})==len(ids) for ids in lists.values())
    return lists

def make(s,b):
    w=s['w'];assert b['season']==2026 and b['week']==w
    assert all(g['state']=='pre' and st.clock(g['kickoff'])>st.clock(s['at']) for g in b['games'])
    players={p['id']:p for p in b['players'] if p['pos'] in ('QB','RB','WR','TE')}
    hist={pid:played(p,w) for pid,p in players.items()}
    outputs=[]
    for r in s['rows']:
        p=players[r['p']]
        assert (p['team'],p['pos'],p['game_id'],p['opp'])==(r['team'],r['pos'],r['g'],r['opp'])
        item=project(r,p,hist[r['p']])
        outputs.append(item)
    rows=[dict(r,**t) for r,t in zip(s['rows'],outputs,strict=True)]
    orders={a:ranked(rows,a) for a in ARMS4}
    for a in ARMS4[:-1]:
        assert all(orders[a][side][:12]==s['lists'][a][side] for side in SIDES)
    return dict(week=w,input_sha=s['source']['sha256'],outputs=outputs,orders=orders)
def main(file):
    runs=[]
    for s in read():
        if s['w']<6:continue
        src=s['source'];b=json.loads(git(src['revision'],src['path'],src['sha256']))
        v=make(s,b)
        print(v['week'],len(v['outputs']),co.Counter(t['support'] for t in v['outputs']),sum('p1' in t for t in v['outputs']))
        runs.append(v)
    frozen=gzip.compress(encode(dict(parent=FROZEN,boards=runs)),mtime=0)
    with Path(file).open('xb') as f:f.write(frozen)
    print(sha(frozen))
if __name__=='__main__':main(sys.argv[1])
