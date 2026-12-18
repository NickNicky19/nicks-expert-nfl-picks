"""Statistical review only after forecast publication. No individual grades exported."""
from pre import *
from analyze import OUTCOMES,points
from score import tally,direction,settle,dec,paired_delta,own,avg
sys.path.insert(0,str(HERE.parent/'website-ranking-20261218-v1'))
from evaluate import contrast
FROZEN_REC='354d6f40a40bbeee1a5c38c5b8cbae824cf15f37d27e88ce580b404bca4d8499'
HIST='74bc2c517e4d6e78ebe658bd1d19e35d981a1c701aafa8e692edc8bdf5ab48fb'

def load_panels(path):
    data=(Path(__file__).resolve().parent/'ORDERS.json.gz').read_bytes()
    assert sha(data)==FROZEN_REC
    obj=json.loads(gzip.decompress(data))
    blob=Path(path).read_bytes()
    assert sha(blob)==OUTCOMES
    src=read()
    maps={}
    for s,labels in zip(src[:-1],json.loads(gzip.decompress(blob)),strict=True):
        assert len(s['rows'])==len(labels)
        maps[s['source']['sha256']]=(s,labels)
    for s in obj['main']:
        orig,labels=maps[s['source']['sha256']]
        for r in s['rows']:
            i=r['index']
            assert all(r[k]==v for k,v in orig['rows'][i].items())
            y=labels[i]
            assert set(y)=={'state','y'} and y['state'] in ('known','unknown','dnp') and (y['y'] is not None)==(y['state']=='known')
            r.update(y)
    native={}
    for v in json.loads(gzip.decompress(git(NATIVE,NATIVE_PATH+'graded-cases.json.gz',HIST))):
        if v['tier']=='ORIGINAL_INPUT' and v['lane']=='NATIVE_LAST_BEFORE_GAME' and v['k']=='rec' and v['week'] in (4,5):
            k=(v['week'],v['g'],v['p'])
            assert k not in native
            native[k]=v
    for s in obj['early']:
        for r in s['rows']:
            v=native.pop((s['w'],r['g'],r['p']))
            assert all(v[k]==r[k] for k in ('team','pos','opp','line','book')) and v['original']==r['full']
            y=v['actual']
            r.update(y=y,state='known' if y is not None else 'dnp' if v['participation']=='dnp' else 'unknown')
    assert not native
    return obj['main'],obj['early']

def distribution(ext):
    supported=[r for r in ext if r['u'] is not None]
    known=[r for r in supported if r['state']=='known']
    z=dict(available=len(supported),coverage=co.Counter(r['state'] for r in supported),bins=[])
    for low,high in zip([0,.4,.5,.6,.7,.8,.9],[.4,.5,.6,.7,.8,.9,1]):
        v=[r for r in known if low<=r['u']<high]
        z['bins'].append(dict(low=low,n=len(v),expected=avg([r['u']for r in v]),under=tally(settle(r,'under')for r in v)))
    for name,mask in [('all',known),('matched_cal',[r for r in known if r.get('prob') is not None])]:
        q=z[name]=dict(n=len(mask))
        for a in ('cdf','flat','cal'):
            if a=='cal' and name=='all':continue
            b=[];logs=[]
            for r in mask:
                p=r['u'] if a=='cdf' else .5 if a=='flat' else 1-r['prob']
                y=int(r['y']<r['line'])
                b.append((p-y)**2);logs.append(-math.log(p if y else 1-p))
            q[a]=dict(brier=avg(b),logloss=avg(logs))
            if a=='cdf':base=b
            else:q[a]['cdf_minus_control']=paired_delta([(r,x-y)for r,x,y in zip(mask,base,b,strict=True)])
    return z

def lists(ss,n,a):
    d=own(ss,a,'under',n)
    left=[];right=[];both=[];added=[];removed=[];delta=[];ids=[];bases=co.Counter()
    for s in ss:
        rows=s['rows']
        i=s['lists'][a]['under'][:n];j=s['lists']['full']['under'][:n]
        assert len(i)==len(set(i)) and len(i)<=n
        ids.extend(rows[t]for t in i)
        for k,z in ((i,left),(j,right)):
            for t in k:
                r=rows[t];b=settle(r,'under')
                if b in ('hit','miss'):z.append((r['w'],r['g'],int(b=='hit')))
        for k,z in ((set(i)&set(j),both),(set(i)-set(j),added),(set(j)-set(i),removed)):
            z.extend(settle(rows[t],'under') for t in k)
        rates=[tally(settle(rows[t],'under') for t in seq)['rate'] for seq in (i,j)]
        if None not in rates:delta.append(rates[0]-rates[1])
    d.update(shared=tally(both),added=tally(added),removed=tally(removed),vs_full=contrast(left,right),
        equal_week_delta=avg(delta),paired_weeks=len(delta),players=len({r['p']for r in ids}),games=len({r['g']for r in ids}),
        providers=sum(r['provider'] for r in ids),role_fallback=sum(not r['n']for r in ids),
        eligible=sum(s['eligible'][a] for s in ss))
    return d

def report(ss):
    rows=[r for s in ss for r in s['rows']]
    ext=[r for r in rows if r['external']]
    z=dict(weeks=sorted({r['w']for r in rows}),games=len({r['g']for r in rows}),offers=len(ext),
        offer_states=co.Counter(r['state']for r in ext),coverage={},probability=distribution(ext))
    for label,panel in [('all',rows),('provider',[r for r in rows if r['provider']]),('history',[r for r in rows if not r['provider']])]:
        lines=[r for r in panel if r['external']]
        v=z['coverage'][label]=dict(offers=len(lines),role_native=sum(r['n']>0 for r in panel),points={},ordinary={},strict={})
        for a in POINT:
            v['points'][a]=points(panel,a)
            for mode in ('ordinary','strict'):v[mode][a]=direction(lines,a,mode=='strict')
            v['points'][a]['mae_minus_raw']=paired_delta([(r,abs(r[a]-r['y'])-abs(r['raw']-r['y']))for r in panel if r['state']=='known'])
    if all(s.get('lists') for s in ss):
        z['mixed']={a:tally(settle(s['rows'][i],'under') for s in ss for rank,i in s['mixed'][a]) for a in POINT}
        for n in (6,12):z[str(n)]={a:lists(ss,n,a) for a in METHODS}
    return z

def collect(path):
    main,early=load_panels(path)
    groups={str(s['w']):[s] for s in main}
    groups.update(all=main[1:],warm=main[4:],strict_v2=main[4:8],late_v3=main[8:])
    for w in (4,5):
        g=[s for s in early if s['w']==w]
        groups[f'last{w}']=g
        if w==5:groups['later5']=g[1:]
        for s in g:groups[s['at']]=[s]
    out={k:report(v) for k,v in groups.items()}
    assert out['all']['mixed']['role']['hit']==20 and out['all']['mixed']['full']['hit']==18
    return out
if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    v=collect(sys.argv[1])
    with Path(sys.argv[2]).open('xb')as f:f.write(gzip.compress(encode(v),mtime=0))
    for label in ['5','all','warm','late_v3','last4','last5','later5']:
        x=v[label];q=x['coverage']['all']
        print(label,x['offers'],x['offer_states'],[(a,q['points'][a]['mae'],q['ordinary'][a]['under']['hit'],q['ordinary'][a]['under']['miss']) for a in POINT])
        for k in ('6','12'):
            if k in x:print(k,[(a,d['own']['hit'],d['own']['miss'],d['own']['unknown'],d['own']['dnp'],d['tickets'])for a,d in x[k].items()])
    print(v['all']['probability'])
