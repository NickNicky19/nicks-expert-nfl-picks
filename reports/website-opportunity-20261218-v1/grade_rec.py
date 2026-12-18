"""Only the pinned pregrade points enter the existing Website statistical scorer."""
from forecast_rec import *
import analyze as old
from score import paired_delta,direction,tally,dec,settle,own
import csv
sys.path.insert(0,str(HERE_O.parent/'website-ranking-20261218-v1'))
from evaluate import contrast
HASH='1dab9b3268f075e3939c1981656894ee0285d9d0aa8e8adfd83adf6a8e01f30f'
ARMS5=ARMS4+(NAME,)
def open_inputs():
    body=(HERE_O/'POINTS.json.gz').read_bytes()
    assert sha(body)==HASH
    v=json.loads(gzip.decompress(body));assert v['parent']==FROZEN
    snaps=old.load()
    for s,t in zip(snaps[:-1],v['boards'],strict=True):
        assert s['w']==t['w'] and s['source']['sha256']==t['source']
        for r,x in zip(s['rows'],t['outputs'],strict=True):
            # The older VOLUME probability tails are on a different sample.
            r.pop('p0',None);r.pop('p1',None)
            assert not r.keys()&x.keys() and not {'y','state'}&x.keys()
            r.update(x)
            if r['reason']!='native':assert r[NAME]==r['raw']
            else:assert r['k']=='rec' and r['provider'] and max(r['used_weeks'])<s['w']
        assert select(s['rows'],NAME)==t['lists']
        s['lists'][NAME]=t['lists']
    return snaps

def summary(ss):
    rec=[r for s in ss for r in s['rows']if r['k']=='rec']
    scopes=dict(all=rec,native=[r for r in rec if r['reason']=='native'],
                provider=[r for r in rec if r['provider']],history=[r for r in rec if not r['provider']])
    out=dict(weeks=[s['w']for s in ss],support=co.Counter(r['reason']for r in rec),population={},lists={})
    for label,rows in scopes.items():
        ext=[r for r in rows if r['external']]
        known=[r for r in rows if r['state']=='known']
        z=out['population'][label]=dict(offers=len(ext),games=len(set(r['g']for r in rows)),players=len(set(r['p']for r in rows)),
            outcome=co.Counter(r['state']for r in rows),offer_outcome=co.Counter(r['state']for r in ext),
            numerical={a:old.points(rows,a)for a in ARMS5},mae_contrast={},decisions={})
        for a in ARMS4:
            z['mae_contrast'][a]=paired_delta([(r,abs(r[NAME]-r['y'])-abs(r[a]-r['y']))for r in known])
        for mode in ('ordinary','strict'):
            flag=mode=='strict';chosen=[r for r in ext if side(r,NAME,flag)]
            q=z['decisions'][mode]={a:direction(ext,a,flag) for a in ARMS5}
            for a in ARMS4:
                q[a]['on_candidate']=tally(dec(r,a,flag)for r in chosen)
                q[a]['disagreements']=sum(side(r,NAME,flag)!=side(r,a,flag) for r in ext)
                q[a]['paired']=paired_delta([(r,int(dec(r,NAME,flag)=='hit')-int(dec(r,a,flag)=='hit'))for r in chosen if r['state']=='known' and side(r,a,flag)])
    out['probability']=old.proba([r for r in rec if r['external']])
    for label,sd,n in [('under','under',12),('over','over',12),('six','under',6)]:
        q=out['lists'][label]={a:own(ss,a,sd,n) for a in ARMS5}
        for a in ARMS4:
            changes={'added':[],'removed':[],'common':[],'control_ordinary':[]}
            left=[];right=[]
            for s in ss:
                ids=s['lists'][NAME][sd][:n];other=s['lists'][a][sd][:n];rows=s['rows']
                for i in ids:
                    changes['added' if i not in other else 'common'].append(settle(rows[i],sd))
                    changes['control_ordinary'].append(dec(rows[i],a,False))
                changes['removed'].extend(settle(rows[i],sd)for i in other if i not in ids)
                for L,dst in ((ids,left),(other,right)):
                    dst.extend((s['w'],rows[i]['g'],int(settle(rows[i],sd)=='hit'))for i in L if rows[i]['state']=='known')
            q[a]['candidate_comparison']={k:tally(vals) for k,vals in changes.items()}
            q[a]['candidate_comparison']['delta']=contrast(left,right)
    return out
def run(approved,dest):
    if not __debug__:raise ValueError('Assertions required')
    snaps=open_inputs();assert snaps[-1]['w']==15
    ss=snaps[:-1];path=Path(dest)
    with (path/'LISTS.csv').open('x')as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow('week arm side rank first_six game player name category book line point source_sha'.split())
        for s in ss:
            for a in ARMS5:
                for sd in SIDES:
                    for j,i in enumerate(s['lists'][a][sd],1):
                        r=s['rows'][i]
                        writer.writerow([s['w'],a,sd,j,int(sd=='under' and j<=6),r['g'],r['p'],r['name'],r['k'],r['book'],r['line'],r[a],s['source']['sha256']])
    old.labels(snaps,approved)
    panels={str(s['w']):[s]for s in ss}
    panels.update(system=ss,warmup=ss[:4],strict_v2=ss[3:7],late_v3=ss[7:],supported_weeks=ss[4:])
    results={label:summary(sets)for label,sets in panels.items()}
    base=json.loads(gzip.decompress((ROOT/'RESULTS.json.gz').read_bytes()))
    for label,v in results.items():
        alias={'system':'all','late_v3':'verified_v3'}.get(label,label)
        if alias in base:
            for a in ARMS4:
                assert v['population']['all']['numerical'][a]==base[alias]['numeric']['rec']['all'][a]
                for k in ('over','under','six'):
                    assert v['lists'][k][a]['own']==base[alias]['selection'][a][k]['own']
    with (path/'RESULTS.json.gz').open('xb')as f:f.write(gzip.compress(encode(results),mtime=0))
    print(len(results),'panels with parent control checks')
if __name__=='__main__':run(*sys.argv[1:])
