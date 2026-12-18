"""Only read the aligned grade vector after verifying both forecast commitments."""
import csv
from project import *
from score import paired_delta, settle, dec, tally, numerical, direction, own
import statistics
HASH='243537b522aeb316057fda843dc6d87d95e06bd6644e3ef0247615da3540ce78'
OUTCOMES='f7a36e6b31c7026ae4b7caef0bd48e8258d560f445d65af72a833be51aa1f6a0'
def load():
    raw=(ROOT/'SHADOW.json.gz').read_bytes()
    assert sha(raw)==HASH
    v=json.loads(gzip.decompress(raw));assert v['parent']==FROZEN
    s=[j for j in read() if j['w']>=6]
    for a,b in zip(s,v['boards'],strict=True):
        assert a['w']==b['week'] and a['source']['sha256']==b['input_sha']
        for r,i in zip(a['rows'],b['outputs'],strict=True):
            assert not r.keys()&i.keys() and not {'y','state'}&i.keys()
            r.update(i)
        a['orders']=b['orders']
        a['lists']['volume']={sd:v[:12] for sd,v in a['orders']['volume'].items()}
    return s

def labels(snaps,path):
    body=Path(path).read_bytes();assert sha(body)==OUTCOMES
    previous=read()
    assert previous[-1]['w']==15
    for source,grades in zip(previous[:-1],json.loads(gzip.decompress(body)),strict=True):
        assert len(source['rows'])==len(grades)
        if source['w']<6:continue
        s=snaps[source['w']-6];assert s['w']==source['w']
        for r,o,g in zip(s['rows'],source['rows'],grades,strict=True):
            assert all(r[k]==v for k,v in o.items())
            assert set(g)=={'state','y'} and g['state'] in ('dnp','unknown','known') and (g['state']=='known')==(g['y'] is not None)
            r.update(g)
    assert not any('state' in r for r in snaps[-1]['rows'])

def points(rows,arm):
    pairs=[(r,r[arm]-r['y'])for r in rows if r['state']=='known']
    q=dict(expected=len(rows),known=len(pairs),states=co.Counter(r['state']for r in rows),changed=sum(r[arm]!=r['raw']for r in rows))
    if pairs:
        q.update(mae=mean(abs(x)for _,x in pairs),rmse=math.sqrt(mean(x*x for _,x in pairs)),bias=mean(x for _,x in pairs),
            above=sum(x>0 for _,x in pairs),below=sum(x<0 for _,x in pairs),equal=sum(x==0 for _,x in pairs))
    return q

def numerics(rows):
    out={a:points(rows,a) for a in ARMS4}
    for a in ARMS4[:-1]:
        out['volume-'+a]=paired_delta([(r,abs(r['volume']-r['y'])-abs(r[a]-r['y']))for r in rows if r['state']=='known'])
    return out

def proba(ext):
    rows=[r for r in ext if 'p0'in r]
    good=[r for r in rows if r['state']=='known']
    def loss(r,k):
        p=.5 if k=='flat' else r[k]
        truth=r['y']>r['line']
        return (p-int(truth))**2,-math.log(min(1-1e-12,max(1e-12,p if truth else 1-p)))
    def decision(r,k,screen):
        p=r[k]
        return settle(r,sign(p-.5) if not screen or p>=.6 or p<=.4 else None)
    d=dict(expected=sum(r['k']=='rec' for r in ext),support=len(rows),states=co.Counter(r['state']for r in rows))
    for k in ['p0','p1']:
        d[k]=dict(all=tally(decision(r,k,False)for r in rows),screen=tally(decision(r,k,True)for r in rows))
        for side in SIDES:
            d[k][side]=tally(decision(r,k,True)for r in rows if (r[k]>=.6 if side=='over' else r[k]<=.4))
    for field,mask,arms in [('paired',good,['p0','p1','flat']),('cal_match',[r for r in good if r['prob'] is not None],['p0','p1','flat','prob'])]:
        c=d[field]={'n':len(mask)}
        if not mask:continue
        for k in arms:
            c[k]=dict(brier=mean(loss(r,k)[0]for r in mask),logloss=mean(loss(r,k)[1]for r in mask))
            if k!='p1':c['p1-'+k]=paired_delta([(r,loss(r,'p1')[0]-loss(r,k)[0])for r in mask])
    return d

def gradeset(ss):
    rows=[r for s in ss for r in s['rows']]
    offered=[r for r in rows if r['external']]
    native=[r for r in rows if r['support']=='native']
    d=dict(weeks=[s['w'] for s in ss],points=len(rows),players=len(set(r['p']for r in rows)),player_games=len(set((r['p'],r['g'])for r in rows)),
           offers=len(offered),offered_players=len(set(r['p'] for r in offered)),offered_player_games=len(set((r['p'],r['g'])for r in offered)),
           coverage=co.Counter(r['support']for r in rows),outcomes=co.Counter(r['state'] for r in rows),
           native_outcomes=co.Counter(r['state']for r in native),probability=proba(offered),numeric={},decisions={},selection={},depth={})
    for k in RULES:
        d['numeric'][k]={name:numerics([r for r in subset if r['k']==k])for name,subset in [('all',rows),('native',native)]}
    for a in ARMS4:
        d['decisions'][a]={}
        for key in ['all','native',*RULES]:
            mask=[r for r in offered if key=='all'or (r['support']=='native' if key=='native' else r['k']==key)]
            out=d['decisions'][a][key]={}
            for mode in ('strict','ordinary'):
                flag=mode=='strict'
                val=out[mode]=direction(mask,a,flag)
                chosen=[r for r in mask if side(r,a,flag)]
                for base in ('full','raw'):
                    overlap=[r for r in chosen if r['state']=='known' and side(r,base,flag)]
                    val[base+'_on_chosen']=tally(dec(r,base,flag) for r in chosen)
                    val['delta_'+base]=paired_delta([(r,int(dec(r,a,flag)=='hit')-int(dec(r,base,flag)=='hit'))for r in overlap])
        d['selection'][a]=dict(over=own(ss,a,'over',12),under=own(ss,a,'under',12),six=own(ss,a,'under',6))
        for sd in SIDES:
            z=d['depth'].setdefault(a,{})[sd]={}
            for label,lo,hi in [('1-6',0,6),('7-12',6,12),('1-12',0,12),('13-24',12,24),('25+',24,None),('13+',12,None),('all_eligible',0,None)]:
                pool=[s['rows'][i]for s in ss for i in s['orders'][a][sd][lo:hi]]
                c=z[label]=dict(record=tally(settle(r,sd) for r in pool),native=sum(r['support']=='native' for r in pool),
                  role_supported=sum(r['n']>0 for r in pool),players=len(set(r['p']for r in pool)),games=len(set(r['g'] for r in pool)),
                  by_category={k:tally(settle(r,sd) for r in pool if r['k']==k) for k in RULES})
                if label=='1-12':assert c['record']==d['selection'][a][sd]['own']
    return d

def dump(snaps,out):
    with (out/'ORDER.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['week','arm','side','rank','game','player','name','category','book','line','point','basis','source_board'])
        for s in snaps:
            for a in ARMS4:
                for sd in SIDES:
                    for n,i in enumerate(s['orders'][a][sd],1):
                        r=s['rows'][i]
                        basis=r['support'] if a=='volume' else ('weighted' if r['n'] else 'full_fallback')if a=='role' else ('provider' if r['provider']else'history')
                        w.writerow([s['w'],a,sd,n,r['g'],r['p'],r['name'],r['k'],r['book'],r['line'],r[a],basis,s['source']['sha256']])
def main(path,folder):
    snaps=load()
    out=Path(folder);out.mkdir()
    dump(snaps,out)
    labels(snaps,path)
    scopes={str(s['w']):[s]for s in snaps[:-1]}
    scopes.update(all=snaps[:-1],strict_source=snaps[3:-1],strict_v2=snaps[3:7],verified_v3=snaps[7:-1])
    result={k:gradeset(v)for k,v in scopes.items()}
    original=json.loads(gzip.decompress((PARENT/'adjudicated.json.gz').read_bytes()))
    for k,v in result.items():
        older={'all':'all_common','strict_source':'learned_window','verified_v3':'late_v3'}.get(k,k)
        assert v['weeks']==original[older]['weeks'] and v['points']==original[older]['expected']
        for a in ARMS4[:-1]:
            for label,val in v['selection'][a].items():assert val['own']==original[older]['arms'][a][label]['own']
    (out/'RESULTS.json.gz').write_bytes(gzip.compress(encode(result),mtime=0))
    print(len(scopes),'scope checks, parent parity passed')
if __name__=='__main__':main(*sys.argv[1:])
