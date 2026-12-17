"""Read frozen lists, never rerank from outcomes. Public aggregates only."""
import argparse, statistics
from grade_inputs import *

def avg(v):
    return mean(v) if v else None

def settle(r,s):
    if s is None:return 'abstain'
    if r['state']!='known':return r['state']
    return st.grade.result(s,r['y'],r['line'])

def tally(states):
    c=co.Counter(states)
    n=c['hit']+c['miss']
    return dict(n=n,rate=c['hit']/n if n else None,total=sum(c.values()),
                **{k:c[k] for k in ('hit','miss','dnp','unknown','push','abstain','unavailable')})

def dec(r,a,strict):
    if a=='cal' and r['prob'] is None:return 'unavailable'
    return settle(r,side(r,a,strict))

def direction(ext,a,strict):
    z={'all':tally(dec(r,a,strict)for r in ext)}
    for s in SIDES:
        z[s]=tally(settle(r,s) for r in ext if side(r,a,strict)==s)
    return z

def paired_delta(pairs):
    # Each pair is (row, difference in loss) on fixed common observations.
    if not pairs:return None
    total=sum(x for r,x in pairs); n=len(pairs)
    out=dict(delta=total/n,n=n)
    for field,name in [('g','game'),('w','week')]:
        groups=co.defaultdict(list)
        for r,x in pairs:groups[r[field]].append(x)
        loo=[(total-sum(v))/(n-len(v))for v in groups.values() if len(v)<n]
        out[name+'s']=len(groups)
        if len(loo)>1:
            out[name+'_delete_one_se']=math.sqrt((len(loo)-1)*statistics.pvariance(loo))
            if field=='w':out['omit_week_range']=[min(loo),max(loo)]
    return out

def numerical(rows):
    known=[r for r in rows if r['state']=='known']
    out=dict(available=len(rows),states=co.Counter(r['state']for r in rows),peer_supported=sum(r['n']>0 for r in rows),
             gate_status=co.Counter(r['gate_status'] for r in rows))
    for a in POINTS:
        errors=[r[a]-r['y']for r in known]
        out[a]=dict(mae=avg([abs(e) for e in errors]),rmse=math.sqrt(mean(e*e for e in errors)) if errors else None,
            bias=avg(errors),above=sum(e>0 for e in errors),below=sum(e<0 for e in errors),exact=errors.count(0),
            changed_vs_full=sum(r[a]!=r['full']for r in rows))
    for a,b in [('role','pool'),('gate','raw')]+[(v,'full') for v in POINTS[1:]]:
        out[a+'-'+b]=paired_delta([(r,abs(r[a]-r['y'])-abs(r[b]-r['y'])) for r in known])
    return out

def loss(r,a):
    p={'prob':r['prob'],'prior':r['prior'],'flat':.5}[a]
    y=int(r['y']>r['line'])
    return (p-y)**2,-math.log(p if y else 1-p)

def probability(ext):
    avail=[r for r in ext if r['prob'] is not None]
    known=[r for r in avail if r['state']=='known']
    out=dict(expected=len(ext),supported=len(avail),states=co.Counter(r['state']for r in avail),bins={})
    for low,high in zip([.5,.55,.60,.70,.80,.90],[.55,.60,.70,.80,.90,1.01]):
        mask=[r for r in avail if low<=max(r['prob'],1-r['prob'])<high]
        out['bins'][low]=dict(predicted=avg([max(r['prob'],1-r['prob'])for r in mask if r['state']=='known']),
            realized=tally(dec(r,'cal',True)for r in mask))
    for group,subset in [('all',known),('with_prior',[r for r in known if r['prior']!=None])]:
        d=out[group]={'n':len(subset)}
        for a in ['prob','flat']+(['prior'] if group=='with_prior' else []):
            errors=[loss(r,a) for r in subset]
            d[a]=dict(brier=avg([v[0]for v in errors]),logloss=avg([v[1]for v in errors]))
            if a!='prob':d['diff_'+a]=paired_delta([(r,loss(r,'prob')[0]-loss(r,a)[0]) for r in subset])
    return out

def own(snaps,a,s,k):
    ctrl=[];own=[];matches=[];same=[];overlap=0;weeks=[];tickets=co.Counter()
    for snap in snaps:
        if not snap['lists']:continue
        L=snap['lists'][a][s][:k]; F=snap['lists']['full'][s][:k]; n=min(len(L),len(F))
        bits=[settle(snap['rows'][i],s) for i in L]
        own.extend(bits)
        same.extend(dec(snap['rows'][i],'full',False) for i in L)
        overlap+=len(set(L)&set(F))
        c=[settle(snap['rows'][i],s) for i in F[:n]]
        ctrl.extend(c);matches.extend(bits[:n])
        if k==6:
            ticket=('no_ticket' if len(bits)<6 else 'failed' if 'miss' in bits else
                    'all_hit' if set(bits)=={'hit'} else 'incomplete')
            tickets[ticket]+=1
        weeks.append((snap['w'],bits))
    return dict(own=tally(own),capacity=k*len(weeks),overlap=overlap,matched=tally(matches),
        full_matched=tally(ctrl),full_ordinary_on_own=tally(same),tickets=tickets,
        omit_week={str(w):tally(x for j,l in weeks if j!=w for x in l)['rate']for w,_ in weeks} if len(weeks)>1 else {})

def metrics(snaps,detail=True):
    rows=[r for snap in snaps for r in snap['rows']]
    ext=[r for r in rows if r['external']]
    out=dict(weeks=sorted(set(r['w'] for r in rows)),games=len(set(r['g']for r in rows)),expected=len(rows),
             counts=co.Counter(r['state']for r in rows),offers=len(ext),offered_status=co.Counter(r['state'] for r in ext),
             supported=sum(bool(r['n'])for r in rows),gate_status=co.Counter(r['gate_status']for r in rows),
             probability=probability(ext),categories={},arms={})
    for k in RULES:
        mask=[r for r in rows if r['k']==k]; offers=[r for r in mask if r['external']]
        cat=out['categories'][k]=dict(all=numerical(mask),provider=numerical([r for r in mask if r['provider']]),
             history=numerical([r for r in mask if not r['provider']]),offered=numerical(offers),
             peer_supported=numerical([r for r in mask if r['n']]),learned=numerical([r for r in mask if r['gate_status'] in ('retain','remove')]),
             probability=probability(offers))
        for a in ARMS:
            cat[a]=dict(strict=direction(offers,a,True),ordinary=direction(offers,a,False))
    for a in ARMS:
        arm=out['arms'][a]=dict(strict=direction(ext,a,True),ordinary=direction(ext,a,False))
        if snaps[0]['w']!=4:
            arm.update(over=own(snaps,a,'over',12),under=own(snaps,a,'under',12),six=own(snaps,a,'under',6))
        for strict in [True,False]:
            name='strict' if strict else 'ordinary'
            own_rows=[r for r in ext if side(r,a,strict)]
            compare=arm[name]
            for b in set(['full','pool' if a=='role' else 'raw']):
                both=[r for r in own_rows if side(r,b,strict) and r['state']=='known']
                diff=[r for r in both if side(r,b,strict)!=side(r,a,strict)]
                compare['vs_'+b]=dict(control_on_own=tally(dec(r,b,strict)for r in own_rows),
                    flips=tally(dec(r,a,strict)for r in diff),
                    both_hit_delta=paired_delta([(r,int(dec(r,a,strict)=='hit')-int(dec(r,b,strict)=='hit')) for r in both]))
    return out

def main(inp,folder):
    snaps=load()
    grades(inp,snaps)
    out=Path(folder);out.mkdir()
    sets={str(w):[w] for w in range(4,15)}
    sets.update(H1=range(6,13),strict_v2=range(9,13),legacy=[6,7],late_v3=[13,14],
                all_common=range(6,15),learned_window=range(9,15))
    private=[[dict(state=r['state'],y=r['y']) for r in s['rows']] for s in snaps if s['w']<15]
    (out/'private.json.gz').write_bytes(gzip.compress(encode(private),mtime=0))
    for edition in ['adjudicated','native_H1']:
        results={k:metrics([s for s in snaps if s['w']in weeks]) for k,weeks in sets.items() if edition=='adjudicated' or k=='H1'}
        (out/(edition+'.json.gz')).write_bytes(gzip.compress(encode(results),mtime=0))
        for s in snaps:
            if s['w'] in range(6,13):
                for r in s['rows']:r['state'],r['y']=r['native']

if __name__=='__main__':main(*sys.argv[1:])
