"""Evaluate only immutable, precommitted orders with the parent settlement contract."""
from signals import *
import evaluate as parent
HASH='b47455a306853744be80c8d603d6b18b3f808d0c478704090501a85ad00e27fd'
ARMS6=CONTROLS+NEW
def reopen():
    h=(HERE_R/'ORDERS.json.gz').read_bytes()
    assert sha(h)==HASH
    payload=json.loads(gzip.decompress(h));assert payload['parent']==RANK_SHA
    snaps=inputs()
    for s,v in zip(snaps,payload['boards'],strict=True):
        assert s['w']==v['w']<15 and v['source']==s['source']['sha256']
        for a in CONTROLS:assert s['ranks']['orders'][a]==v['orders'][a]
        s['ranks']['orders'].update(v['orders'])
        s['quality']={sd:dict(zip(v['orders']['full'][sd],v['signals'][sd],strict=True))for sd in SIDES}
    return snaps

def compare(ss,a,sd,n):
    # Use the parent evaluator with ERROR occupying the comparator position.
    # Alias either index independently to permit FULL as a candidate.
    proxy=[]
    support=co.Counter();native=co.Counter()
    cats=co.defaultdict(list);norm=[];orig=[];games=set()
    for s in ss:
        order=s['ranks']['orders']
        candidate=order[a][sd];base=order['error'][sd]
        proxy.append(dict(s,ranks=dict(orders=dict(full={sd:base},challenger={sd:candidate}),
            signals_in_full_order={sd:[None]*len(base)})))
        for key,ids in [('candidate',candidate),('control',base)]:
            for i in ids[:n]:
                r=s['rows'][i]
                if key=='candidate':
                    games.add(r['g'])
                    if a in NEW:
                        state=s['quality'][sd][i][a]['state']
                        support[state]+=1
                        if state=='native':native[parent.settle(r,sd)]+=1
                if r['state']=='known':
                    k=r['k'];e=abs(r['role' if key=='candidate' and a=='role' else 'full']-r['y'])
                    if key=='candidate':cats[k].append(e)
                    (norm if key=='candidate' else orig).append((s['w'],r['g'],e/RULES[k]['scale']))
    v=parent.select_result(proxy,'challenger',sd,n)
    for name,replacement in [('vs_full','vs_error'),('full','error'),('full_matched','error_matched')]:
        v[replacement]=v.pop(name)
    if a in NEW:
        assert v['own']['total']==v['error']['total']==sum(support.values())
        if n is None:assert v['own']==v['error'] and not v['added']['total']
    v.update(support=support,signal_only=native,selected_mae={k:mean(x) for k,x in cats.items()},
        normalized_error=mean(x[-1]for x in norm) if norm else None,
        error_contrast=parent.contrast(norm,orig))
    assert v['distinct_games']==len(games)
    return v

def run(private,dest):
    snaps=reopen()
    # The parent verifies that the previously frozen final W15 snapshot stays ungraded.
    last=read()[-1]
    assert last["w"]==15 and snaps[-1]["w"]==14
    parent.labels(snaps+[last],private)
    panels={str(s['w']):[s]for s in snaps}
    panels.update(all=snaps,strict=snaps[3:],legacy=snaps[:3],strict_v2=snaps[3:7],late_v3=snaps[7:])
    old=json.loads(gzip.decompress((DIR/'RESULTS.json.gz').read_bytes()))
    results={}
    for label,ss in panels.items():
        result=results[label]=dict(weeks=[s['w']for s in ss],records={})
        for sd in SIDES:
            out=result['records'][sd]={}
            for k,n in parent.CUTS.items():
                v=out[k]={a:compare(ss,a,sd,n)for a in ARMS6}
                if label!='legacy':
                    for a in CONTROLS:
                        control=old[label]['ranking'][sd][k][a]
                        assert v[a]['own']==control['own'] and v[a]['tickets']==control['tickets']
                if label=='legacy':
                    for a in NEW:assert v[a]['own']==v['error']['own'] and not v[a]['added']['total']
    with Path(dest).open('xb') as f:f.write(gzip.compress(encode(results),mtime=0))
    print(len(results),'panels, verified all old control records and tickets, fallback parity and unchanged full-set grades')
if __name__=='__main__':run(*sys.argv[1:])
