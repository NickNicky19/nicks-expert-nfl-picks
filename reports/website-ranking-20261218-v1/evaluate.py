"""Read only fixed ordered indices and admitted labels. Never train or rerank."""
from rank import *
from analyze import load,labels,settle,tally,points,proba
import statistics
CUTS={'3':3,'6':6,'12':12,'24':24,'all':None}
HASH='8c0a8a35909ec28abde7f92954e3c334ac28d54eed1e9a0e83003cf077c368b7'
def reopen():
    body=(DIR/'RANKS.json.gz').read_bytes()
    assert sha(body)==HASH
    f=json.loads(gzip.decompress(body))
    assert f['parent']==ORDER_HASH and f['points']==FROZEN
    qs=(DIR/'QB.json').read_bytes()
    assert sha(qs)=='92df211e7e6c9671d393dcf0ac6d661044e08222c0cf251c2b8bd794005712d7'
    snaps=load()
    for s,v,q in zip(snaps,f['boards'],json.loads(qs),strict=True):
        assert s['w']==v['w']==q['w'] and s['source']['sha256']==v['source']==q['board']
        for a in METHODS[:3]:assert s['orders'][a]==v['orders'][a]
        s['ranks']=v
        s['qb']=q['group']
    return snaps

def ticket(bits):
    if len(bits)<6:return 'no_ticket'
    if 'miss'in bits:return 'failed'
    return 'all_hit' if all(i=='hit'for i in bits) else 'incomplete'

def contrast(left,right):
    # Same block is deleted from both methods, including shared bets.
    def avg(a):
        return sum(v for _,_,v in a)/len(a)
    if not left or not right:return None
    z=dict(difference=avg(left)-avg(right))
    for j,k in enumerate(('week','game')):
        groups={t[j]for t in left+right}
        loo=[]
        for block in sorted(groups):
            a=[t for t in left if t[j]!=block]
            b=[t for t in right if t[j]!=block]
            if a and b:loo.append(avg(a)-avg(b))
        z[k+'s']=len(groups)
        if len(loo)==len(groups) and len(loo)>=2:
            z[k+'_se']=math.sqrt((len(loo)-1)*statistics.pvariance(loo))
            if j==0:z['range_without_one_week']=[min(loo),max(loo)]
    return z

def select_result(snaps,arm,sd,n):
    own=[];base=[];common=[];added=[];removed=[];matched=[];matched_base=[]
    cats=co.defaultdict(list);ticks=co.Counter();flags=co.Counter()
    picked=[];held=[]
    for s in snaps:
        w=s['w'];rows=s['rows'];rs=s['ranks'];f=rs['orders']['full'][sd]
        L=rs['orders'][arm][sd][:n];B=f[:n]
        if arm in METHODS[3:]:assert len(B)==len(L)
        if n==12 and arm=='spread':assert set(B)==set(L)
        idx=set(B);chosen=set(L)
        flags_by_row=dict(zip(f,rs['signals_in_full_order'][sd],strict=True))
        def grade(i):return settle(rows[i],sd)
        bits=[grade(i) for i in L]
        if n==6:ticks[ticket(bits)]+=1
        own+=bits;base.extend(grade(i)for i in B)
        capacity=min(len(B),len(L))
        matched.extend(bits[:capacity]);matched_base.extend(grade(i)for i in B[:capacity])
        added.extend(grade(i)for i in L if i not in idx)
        removed.extend(grade(i)for i in B if i not in chosen)
        common.extend(grade(i)for i in B if i in chosen)
        for i in L:
            cats[rows[i]['k']].append(grade(i))
            if arm in ('agree','error'):
                flags['supported' if flags_by_row[i]['peer_supported' if arm=='agree' else 'error_supported'] else 'fallback']+=1
        for slots,dest in [(L,picked),(B,held)]:
            dest.extend((w,rows[i]['g'],int(grade(i)=='hit')) for i in slots if grade(i) in ('hit','miss'))
    return dict(own=tally(own),full=tally(base),capacity_matched=tally(matched),full_matched=tally(matched_base),
                common=tally(common),added=tally(added),removed=tally(removed),tickets=ticks,support=flags,
                by_category={k:tally(cats[k])for k in RULES},vs_full=contrast(picked,held),
                distinct_games=sum(len({s['rows'][i]['g'] for i in s['ranks']['orders'][arm][sd][:n]})for s in snaps))
def reception(snaps):
    out={};observed={}
    eligible=[s for s in snaps if s['w']>=7]
    for g in ['change','stable','unknown']:
        rows=[r for s in eligible for r in s['rows']if r['k']=='rec' and s['qb'][r['team']]==g]
        keep=[r for r in rows if r['provider']]
        observed[g]=[(r['w'],r['g'],abs(r['raw']-r['y'])) for r in keep if r['state']=='known']
        out[g]=dict(team_weeks=sum(v==g for s in eligible for v in s['qb'].values()),history=len(rows)-len(keep),
            points={a:points(keep,a)for a in METHODS[:3]},probabilities=proba([r for r in keep if r['external']]))
    out['change_minus_stable']=contrast(observed['change'],observed['stable'])
    return out
def report(snaps):
    d=dict(weeks=[s['w']for s in snaps],receptions=reception(snaps),ranking={})
    for sd in SIDES:
        side_results=d['ranking'][sd]={}
        for cut,n in CUTS.items():
            v=side_results[cut]={a:select_result(snaps,a,sd,n)for a in METHODS}
            if cut=='all':assert all(v[a]['own']==v['full']['own']for a in METHODS[3:])
            if cut=='12':assert v['spread']['own']==v['full']['own']
    return d
def main(source,out):
    snaps=reopen()
    labels(snaps,source)
    assert not any('state' in r for r in snaps[-1]['rows'])
    historical=snaps[:-1]
    scopes={str(s['w']):[s]for s in historical}
    scopes.update(all=historical,strict=historical[3:],strict_v2=historical[3:7],late_v3=historical[7:])
    results={k:report(v)for k,v in scopes.items()}
    original=json.loads(gzip.decompress((ROOT/'RESULTS.json.gz').read_bytes()))
    for k,v in results.items():
        reference=original[{'strict':'strict_source','late_v3':'verified_v3'}.get(k,k)]
        for sd in SIDES:
            for cut,m in [('6','1-6'),('12','1-12'),('all','all_eligible')]:
                for a in METHODS[:3]:
                    assert v['ranking'][sd][cut][a]['own']==reference['depth'][a][sd][m]['record']
    with Path(out).open('xb') as f:f.write(gzip.compress(encode(results),mtime=0))
    print('Control parity and invariants passed',len(results),'scopes')
if __name__=='__main__':main(*sys.argv[1:])
