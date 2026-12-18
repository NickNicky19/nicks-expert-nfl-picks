"""Rank original pregame offers, without loading any adjudication vector."""
import csv,sys
from pathlib import Path
DIR=Path(__file__).resolve().parent
sys.path.insert(0,str(DIR.parent/'website-workload-20261218-v1'))
from project import *
ORDER_HASH='243537b522aeb316057fda843dc6d87d95e06bd6644e3ef0247615da3540ce78'
METHODS=('full','role','raw','agree','error','spread')

def parents():
    payload=(ROOT/'SHADOW.json.gz').read_bytes()
    assert sha(payload)==ORDER_HASH
    obj=json.loads(gzip.decompress(payload))
    assert obj['parent']==FROZEN
    snaps=[s for s in read() if s['w']>=6]
    for s,v in zip(snaps,obj['boards'],strict=True):
        assert s['w']==v['week'] and s['source']['sha256']==v['input_sha']
        s['orders']={a:v['orders'][a] for a in METHODS[:3]}
        for a in METHODS[:3]:
            assert ranked(s['rows'],a)==s['orders'][a]
            for side_name in SIDES:
                assert s['orders'][a][side_name][:12]==s['lists'][a][side_name]
    return snaps

def errors(b,earlier):
    w=b['week']
    cats=co.defaultdict(list)
    people=co.defaultdict(list)
    players={p['id']:p for p in b['players'] if p['pos'] in ('QB','RB','TE','WR')}
    assert b['season']==2026
    logs={}
    for pid,p in players.items():
        weeks=[x['w'] for x in p['log']]
        assert len(weeks)==len(set(weeks))
        logs[pid]={j:s for j,s,orig in played(p,w)}
    for r in earlier:
        j=r['w']
        assert 6<=j<w
        if not r['external']:continue
        pid,k=r['p'],r['k']
        stat=logs.get(pid,{}).get(j)
        if not stat:continue
        p=players[pid]
        orig=stat['_presence']['original_row']
        if (p['team'],p['pos'],orig['opponent'])!=(r['team'],r['pos'],r['opp']):continue
        y=stat_value(k,stat)
        if y is None:continue
        err=abs(r['full']-y)
        cats[k].append((j,err))
        people[pid,k].append(err)
    valid={}
    for k,ls in cats.items():
        if len(ls)>=25 and len({j for j,_ in ls})>=3:
            e=mean(x for j,x in ls)
            if e>0:valid[k]=e
    return valid,people

def signal(r,s,cat,personal):
    k=r['k']
    mult=(1 if s=='over' else -1)
    scale=RULES[k]['scale']
    f=mult*(r['full']-r['line'])/scale
    alt=mult*(r['role']-r['line'])/scale
    assert f>=ranking.POLICY['minimum_score']
    assert r['n'] or f==alt
    samples=personal.get((r['p'],k),[])
    supported=len(samples)>=2 and k in cat
    reliability=(len(samples)+4)*cat[k]/(sum(samples)+4*cat[k]) if supported else 1
    return dict(full=f,agree=min(f,alt),error=f*reliability,prior_n=len(samples),error_supported=supported,peer_supported=bool(r['n']))

def spread(rows,ids):
    seen=co.Counter()
    batches=[]
    for i in ids[:12]:
        g=rows[i]['g']
        batches.append((seen[g],i))
        seen[g]+=1
    return [i for n,i in sorted(batches,key=lambda x:x[0])]+ids[12:]

def make(s,b,earlier):
    assert s['w']==b['week']
    assert all(g['state']=='pre' and st.clock(g['kickoff'])>st.clock(s['at']) for g in b['games'])
    cats,people=errors(b,earlier)
    rows=s['rows']
    orders={a:{} for a in METHODS}
    scores={}
    for sd in SIDES:
        for a in METHODS[:3]:orders[a][sd]=s['orders'][a][sd]
        ids=orders['full'][sd]
        assert len(ids)==len({rows[i]['p']for i in ids})
        q={i:signal(rows[i],sd,cats,people) for i in ids}
        scores[sd]=[q[i] for i in ids]
        for a in ('agree','error'):
            orders[a][sd]=sorted(ids,key=lambda i:-q[i][a])
        orders['spread'][sd]=spread(rows,ids)
        for a in METHODS[3:]:assert sorted(orders[a][sd])==sorted(ids)
        assert set(orders['spread'][sd][:12])==set(ids[:12])
        if s['w']<=8:assert orders['error'][sd]==ids
    return dict(w=s['w'],source=s['source']['sha256'],orders=orders,signals_in_full_order=scores)

def render(snaps,boards,path):
    with Path(path).open('x') as f:
        out=csv.writer(f,lineterminator='\n')
        out.writerow(['week','method','side','rank','game','player_id','name','category','book','line','point','full_rank','input_utc'])
        for s,v in zip(snaps,boards,strict=True):
            for a in METHODS:
                for sd in SIDES:
                    full={i:n for n,i in enumerate(v['orders']['full'][sd],1)}
                    for rank,i in enumerate(v['orders'][a][sd],1):
                        r=s['rows'][i]
                        out.writerow([s['w'],a,sd,rank,r['g'],r['p'],r['name'],r['k'],r['book'],r['line'],r[a if a in METHODS[:3] else 'full'],full.get(i,''),s['at']])
def main(path):
    snaps=parents()
    earlier=[];boards=[]
    for s in snaps:
        src=s['source']
        b=json.loads(git(src['revision'],src['path'],src['sha256']))
        v=make(s,b,earlier)
        boards.append(v)
        earlier.extend(s['rows'])
        print(s['w'],[(sd,len(q),sum(i['error_supported'] for i in q)) for sd,q in v['signals_in_full_order'].items()])
    data=gzip.compress(encode(dict(points=FROZEN,parent=ORDER_HASH,boards=boards)),mtime=0)
    with (Path(path)/'RANKS.json.gz').open('xb') as f:f.write(data)
    print(sha(data))
    render(snaps,boards,Path(path)/'ORDER.csv')
if __name__=='__main__':main(sys.argv[1])
