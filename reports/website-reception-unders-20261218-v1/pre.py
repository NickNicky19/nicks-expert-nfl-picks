"""Pregrade, no outcome ledgers. Requires matching Website tools on PYTHONPATH."""
from pathlib import Path
import csv,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'website-workload-20261218-v1'))
from project import *
VERSION='WEBSITE-REC-UNDER-20261218-v1'
POINT=('full','role','raw')
METHODS=POINT+('agree','cdf')

def residual(r,y):
    return (y-r['base'])/math.sqrt(max(1,r['base']))

def prior_errors(board,prior):
    w=board['week']
    refs={(r['w'],r['p']):r for r in prior}
    assert len(refs)==len(prior) and all(6<=r['w']<w and r['k']=='rec' for r in prior)
    errors=[]
    for p in board['players']:
        if p['pos'] not in ('WR','TE','RB','QB'):continue
        for j,s,o in played(p,w):
            r=refs.get((j,p['id']))
            if not r or not r['provider'] or not r['external']:continue
            orig=s['_presence']['original_row']
            if (r['pos'],r['team'],r['opp'])!=(p['pos'],p['team'],orig['opponent']):continue
            y=stat_value('rec',s)
            if y is None:continue
            assert j<w and y==o['rec'] and y>=0 and y==int(y)
            errors.append((j,residual(r,y)))
    return errors

def probability(r,errors):
    if not r['external'] or not r['provider'] or len(errors)<25 or len({w for w,x in errors})<3:return None
    z=residual(r,r['line'])
    return (1+sum((x<z)+.5*(x==z) for w,x in errors))/(len(errors)+2)

def orders(rows):
    assert len({r['p']for r in rows})==len(rows)
    pools={a:ranked(rows,a)['under'] for a in POINT}
    both=set.intersection(*(set(x) for x in pools.values()))
    def order(i):
        r=rows[i]
        return ranking.order(dict(score=(r['line']-max(r[a]for a in POINT))/RULES['rec']['scale'],
                                  game_id=r['g'],player_id=r['p'],key='rec'))
    pools['agree']=sorted((i for i in both if rows[i]['n'] and rows[i]['provider']),key=order)
    pools['cdf']=sorted((i for i in pools['raw'] if (rows[i]['u'] or 0)>=.60),key=lambda i:-rows[i]['u'])
    return {a:{'under':v[:12]} for a,v in pools.items()},{a:len(v) for a,v in pools.items()}

def make(s,board,prior):
    assert s['w']==board['week'] and board['season']==2026
    pre={g['id'] for g in board['games'] if g['state']=='pre' and st.clock(g['kickoff'])>st.clock(s['at'])}
    assert all(r['g'] in pre and r['w']==s['w'] and 'state' not in r and 'y' not in r for r in s['rows'])
    errors=prior_errors(board,prior) if prior else []
    rec=[dict(r,index=i,u=probability(r,errors)) for i,r in enumerate(s['rows']) if r['k']=='rec']
    assert all(r['book'] in ('dk','sleeper') and r['line']%1==.5 for r in rec if r['external'])
    out=dict(w=s['w'],at=s['at'],source=s['source'],lane=s['lane'],rows=rec,
             training=co.Counter(str(j) for j,x in errors))
    if s['lists']:
        out['lists'],out['eligible']=orders(rec)
        at={r['index']:i for i,r in enumerate(rec)}
        out['mixed']={}
        for a in POINT:
            chosen=s['lists'][a]['under']
            assert chosen==select(s['rows'],a)['under']
            out['mixed'][a]=[[j,at[i]] for j,i in enumerate(chosen,1) if i in at]
    return out

def build():
    idx=json.loads(git(NATIVE,NATIVE_PATH+'boards.json','475ef3da39697ef6a7e060c08821153c68bdd035a7df72969b8359d3b8025429'))
    early=[]; main=[]; prior=[]
    for v in idx:
        if v['tier']!='ORIGINAL_INPUT' or v['lane']!='NATIVE_LAST_BEFORE_GAME' or v['week']!=5:continue
        a=v['source'];b=json.loads(git(a['revision'],a['path'],a['sha256']))
        rows,_=snapshot(b,[],v['decision_at'],v['games'],None)
        assert {r['g']for r in rows}==set(v['games'])
        early.append(make(dict(w=5,source=a,at=v['decision_at'],rows=rows,lists={},lane=v['lane']),b,[]))
    for s in read():
        w=s['w']
        if w>=15:continue
        a=s['source'];b=json.loads(git(a['revision'],a['path'],a['sha256']))
        out=make(s,b,prior)
        (early if w==4 else main).append(out)
        if w>=6:prior.extend(r for r in s['rows'] if r['k']=='rec')
    assert [s['w']for s in main]==list(range(5,15))
    assert len(early)==8 and len({r['g']for s in early for r in s['rows']})==17
    return dict(protocol=VERSION,parent=FROZEN,main=main,early=early)

def freeze(folder):
    assert __debug__
    v=build()
    with (folder/'ORDERS.json.gz').open('xb') as f:f.write(gzip.compress(encode(v),mtime=0))
    with (folder/'LISTS.csv').open('x') as f:
        wr=csv.writer(f,lineterminator='\n')
        wr.writerow('week lane at_utc policy rank first_six event player name team opponent book under base full role raw peer_n p_under_research'.split())
        for s in v['main']:
            for a,items in s['lists'].items():
                for rank,i in enumerate(items['under'],1):
                    r=s['rows'][i]
                    wr.writerow([s['w'],s['lane'],s['at'],a,rank,rank<=6]+[r[k] for k in ('g','p','name','team','opp','book','line','base','full','role','raw','n','u')])
    print([(s['w'],len(s['rows']),sum(r['external']for r in s['rows']),s['training']) for s in v['early']+v['main']])
if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    freeze(Path(sys.argv[1]))
