"""Three prospective-style historical ranking calculations. No outcome-file imports."""
from pathlib import Path
import statistics,sys
HERE_R=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE_R.parent/'website-ranking-20261218-v1'))
from rank import *
RANK_SHA='8c0a8a35909ec28abde7f92954e3c334ac28d54eed1e9a0e83003cf077c368b7'
NEW=('defense','workload','peers')
CONTROLS=('error','full','role')
def inputs():
    data=(DIR/'RANKS.json.gz').read_bytes()
    assert sha(data)==RANK_SHA
    prior=json.loads(gzip.decompress(data))
    assert prior['points']==FROZEN and prior['parent']==ORDER_HASH
    old=[s for s in read() if 6<=s['w']<=14]
    oldranks=[v for v in prior['boards'] if 6<=v['w']<=14]
    assert [s['w']for s in old]==list(range(6,15))
    for s,v in zip(old,oldranks,strict=True):
        assert s['w']==v['w'] and s['source']['sha256']==v['source']
        s['ranks']=v
    return old

def scale(sum_local,n,ref):
    assert n>0 and ref>0 and sum_local>=0
    return (n+4)*ref/(sum_local+4*ref)

def defense_factor(r,observations):
    bygame=co.defaultdict(list)
    count=0
    for pid,opp,j,e in observations:
        if pid!=r['p']:
            bygame[opp,j].append(e)
            count+=1
    blocks={g:mean(v) for g,v in bygame.items()}
    loc=[t for (opp,j),t in blocks.items() if opp==r['opp']]
    diag=dict(prior_games=len(loc),reference_games=len(blocks),reference_rows=count)
    if count<25 or len(loc)<3 or not mean(blocks.values()):return None,diag
    ref=mean(blocks.values())
    return scale(sum(loc),len(loc),ref),dict(diag,reference=ref,local=mean(loc))

def dispersion(records,k):
    counts=[workload(k,s) for _,s,_ in records]
    known=[math.log1p(v) for v in counts if v is not None]
    if len(known)>=4:return len(known),statistics.stdev(known)
    return len(known),None

def workload_factor(r,profiles):
    pid=r['p'];n,x=profiles[pid]
    comparison=[s for i,(m,s) in profiles.items() if i!=pid and s is not None]
    diag=dict(known=n,others=len(comparison))
    if x is None or len(comparison)<8 or not mean(comparison):return None,diag
    ref=mean(comparison)
    return scale(x*(n-1),n-1,ref),dict(diag,reference=ref,local=x)

def peer_factor(r,target,peers):
    def point(pool):
        return role(r['base'],r['full'],r['k'],target,pool)
    pooled,y,n,g=point(peers)
    assert (pooled,y,n,g)==(r['pool'],r['role'],r['n'],r['games'])
    info=dict(weeks=g,player_games=n)
    if g<3:return None,info
    deltas=[]
    for w in sorted(set(j[0] for j in peers)):
        _,v,m,ng=point([p for p in peers if p[0]!=w])
        if m<n:
            assert ng==g-1
            deltas.append(abs(y-v))
    assert len(deltas)==g
    max_delta=max(deltas)
    return max(0,1-max_delta/abs(r['full']-r['line'])),dict(info,max_movement=max_delta)

def signals(s,b,earlier):
    w=s['w'];prior=s['ranks'];rows=s['rows']
    assert b['season']==2026 and b['week']==w and 6<=w<=14
    assert all(x['state']=='pre' and st.clock(x['kickoff'])>st.clock(s['at']) for x in b['games'])
    players={p['id']:p for p in b['players'] if p['pos'] in ('WR','RB','TE','QB')}
    logs={i:log(p,w) for i,p in players.items()}
    records={i:played(p,w) for i,p in players.items()}
    own,bank=peer_inputs(players.values(),logs)
    history={(i,j):v for i,L in records.items() for j,v,o in L}
    seen=co.defaultdict(list);game={}
    for r in earlier:
        pid,j,k=r['p'],r['w'],r['k']
        assert 6<=j<w
        if not r['external'] or (pid,j) not in history:continue
        p=players[pid];stat=history[pid,j];orig=stat['_presence']['original_row']
        if (p['pos'],p['team'],orig.get('opponent'))!=(r['pos'],r['team'],r['opp']):continue
        y=stat_value(k,stat)
        if y is not None:
            assert game.setdefault((r['opp'],j),r['g'])==r['g']
            seen[k].append((pid,r['opp'],j,abs(y-r['full'])))
    profiles=co.defaultdict(dict)
    for r in rows:
        pid,k=r['p'],r['k']
        profiles[r['pos'],k][pid]=dispersion(records[pid],k)
    orders={a:prior['orders'][a] for a in CONTROLS}
    for a in NEW:orders[a]={}
    evidence={}
    for sd in SIDES:
        base=orders['full'][sd];details={}
        for i,t in zip(base,prior['signals_in_full_order'][sd],strict=True):
            r=rows[i];k=r['k'];pid=r['p']
            assert r['external'] and side(r,'full')==sd
            assert len([v for v in seen[k] if v[0]==pid])==t['prior_n']
            q=details[i]=dict(error=t['error'])
            if not t['error_supported']:
                for a in NEW:q[a]=dict(score=t['error'],state='base_fallback')
                continue
            values={'defense':defense_factor(r,seen[k]),
                    'workload':workload_factor(r,profiles[r['pos'],k]),
                    'peers':peer_factor(r,own[pid,k],bank[r['opp'],r['pos'],k])}
            for a,(weight,diagnostic) in values.items():
                score=t['error'] if weight is None else weight*t['error']
                assert math.isfinite(score) and score>=0
                q[a]=dict(score=score,state='insufficient' if weight is None else 'native',**diagnostic)
        assert sorted(base,key=lambda i:-details[i]['error'])==orders['error'][sd]
        for a in NEW:
            ranked_ids=sorted(base,key=lambda i:-details[i][a]['score'])
            assert len(ranked_ids)==len(set(rows[i]['p'] for i in ranked_ids))
            if w<=8:assert ranked_ids==orders['error'][sd]
            orders[a][sd]=ranked_ids
        evidence[sd]=[details[i]for i in base]
    return dict(w=w,source=s['source']['sha256'],orders=orders,signals=evidence)

def run(dest):
    snaps=inputs();out=[];earlier=[]
    for s in snaps:
        src=s['source'];b=json.loads(git(src['revision'],src['path'],src['sha256']))
        obj=signals(s,b,earlier)
        out.append(obj);earlier.extend(s['rows'])
        print(s['w'],[(a,sum(t[a]['state']=='native' for t in obj['signals']['under']))for a in NEW])
    body=gzip.compress(encode(dict(parent=RANK_SHA,boards=out)),mtime=0)
    with (Path(dest)/'ORDERS.json.gz').open('xb') as f:f.write(body)
    print(sha(body))
    with (Path(dest)/'ORDER.csv').open('x') as f:
        tab=csv.writer(f,lineterminator='\n')
        tab.writerow(['week','arm','side','rank','game','player','name','category','book','line','point','error_rank','status','score','source_board'])
        for s,v in zip(snaps,out,strict=True):
            for sd in SIDES:
                order=v['orders'];relative={i:j for j,i in enumerate(order['error'][sd],1)}
                evidence=dict(zip(order['full'][sd],v['signals'][sd],strict=True))
                for a in (*CONTROLS,*NEW):
                    for j,i in enumerate(order[a][sd],1):
                        r=s['rows'][i];q=evidence[i][a] if a in NEW else {}
                        tab.writerow([v['w'],a,sd,j,r['g'],r['p'],r['name'],r['k'],r['book'],r['line'],
                            r['role' if a=='role' else 'full'],relative.get(i,''),q.get('state','control'),q.get('score',''),v['source']])
if __name__=='__main__':run(sys.argv[1])
