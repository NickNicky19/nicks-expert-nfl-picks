"""Frozen SHADOW ranking only. Built by website-reception-unders-20261218-v1/assemble.py.
Original forecast.py, project.py and pre.py selections from 4b8f181d082d5837518f7ae4e29cc60976045b3c.
Only these filtered W6–15 prior provider offers enter the calibration history. No grades.
"""
import collections as co
import math
from statistics import mean
import matchup_strength_study_v1 as st
import weekly_selected_rankings as ranking
from scoring import stat_value

RULES = ranking.POLICY['categories']
POINT = ('full','role','raw')
SIDES = ('over','under')
PRESENCE = 'nfl-data-presence-strict-v3'
PRIOR_SHA = "46acc8993ba2253eddafff6d3becf542a6a9032170b0514ab0156e342fbcd9d3"
KEYS = ['w', 'g', 'p', 'team', 'opp', 'pos', 'base', 'line', 'book']


def workload(category,stats):
    keys=(['pass_att'] if category.startswith('pass') else ['rush_att','rec_tgt'] if category=='rush_rec_yd'
          else ['rush_att'] if category.startswith('rush') else ['rec_tgt'])
    v=[stat_value(k,stats) for k in keys]
    return None if None in v else sum(v)


def log(p,w):
    out={}
    for x in p.get('log',[]):
        j=x['w']
        assert 1<=j<w and j not in out
        s=x.get('st') or {}
        meta=s.get('_presence') or {}
        o=meta.get('original_row',{})
        if meta:
            ctx=meta['source_context']
            assert ctx['season']==2026 and ctx['week']==j and meta['kind']=='actual'
            assert str(o['player_id'])==p['id']
            if o.get('opponent')!=x.get('opp'):continue
        n,t=x.get('snp'),x.get('tsnp')
        frac=n/t if ranking.number(n) and ranking.number(t) and 0<=n<=t and t>0 else None
        if not ((frac or 0)>0 or o.get('stats',{}).get('gp')==1):continue
        out[j]=(x.get('opp'),o.get('team'),s,frac)
    return out


def profile(hist,k,omit=None):
    pairs=[(workload(k,s),f) for j,(_,_,s,f) in hist.items() if j!=omit and f is not None]
    known=[(n,f) for n,f in pairs if n is not None]
    if known:return mean(n for n,_ in known),mean(f for _,f in known)


def peer_inputs(players,history):
    bank=co.defaultdict(list)
    own={}
    for p in players:
        hist=history[p['id']]
        for prop in p['props']:
            k=prop['key']
            if k not in RULES:continue
            values={w:stat_value(k,s) for w,(_,_,s,_) in hist.items()}
            # Original, prior-week, identity-bound component history only.
            if prop.get('history_view_version')=='verified-history-admission-v1-event-membership':
                for h in prop['values']:
                    if h['s']==2026 and h['w'] in hist and h['opp']==hist[h['w']][0] and ranking.number(h['v']):
                        assert values[h['w']] in (None,h['v'])
                        values[h['w']]=h['v']
            v={w:y for w,y in values.items() if y is not None}
            own[p['id'],k]=(profile(hist,k),mean(v.values()) if v else None)
            if len(v)<2:continue
            for j,y in v.items():
                a=mean(t for l,t in v.items() if l!=j)
                prof=profile(hist,k,j)
                if a>0 and prof:bank[hist[j][0],p['pos'],k].append((j,y,a,*prof))
    return own,bank


def role(base,full,k,own,peers):
    prof,avg=own
    lo,hi=(avg/2,avg*2) if avg else (RULES[k]['minimum_line'],math.inf)
    matches=[v for v in peers if lo<=v[2]<=hi] if prof else []
    n=len(matches)
    if not n:return full,full,0,0
    volume,snap=prof
    weights=[math.exp(-abs(math.log((1+vol)/(1+volume)))-2*abs(f-snap)) for _,_,_,vol,f in matches]
    def point(ws):
        ratio=sum(r[1]*a for r,a in zip(matches,ws))/sum(r[2]*a for r,a in zip(matches,ws))
        factor=round(min(1.25,max(.75,1+(ratio-1)*n/(n+8))),3)
        return round(base*factor,2)
    return point([1]*n),point(weights),n,len({r[0] for r in matches})


def sign(x):return 'over' if x>0 else 'under' if x<0 else None


def side(r,a,strict=False):
    if a=='cal':
        p=r['prob']
        return None if p is None or (not strict and .4<p<.6) else sign(p-.5)
    v=r[a]-r['line']
    return sign(v) if strict or abs(v)>RULES[r['k']]['lean'] else None


def select(rows,a):
    result={}
    for s in SIDES:
        candidates=[]
        for i,r in enumerate(rows):
            if not r['external'] or not r['eligible'] or side(r,a)!=s:continue
            point=r['raw' if a=='cal' else a]
            line=r['line'];rule=RULES[r['k']]
            if not ranking.POLICY['projection_line_ratio'][0]<=point/line<=ranking.POLICY['projection_line_ratio'][1]:continue
            if a=='cal' and side(r,'raw')!=s:continue
            score=(point-line)/rule['scale']
            if abs(score)<ranking.POLICY['minimum_score']:continue
            order=ranking.order(dict(score=score,game_id=r['g'],player_id=r['p'],key=r['k']))
            prob= -abs(r['prob']-.5) if a=='cal' else 0
            candidates.append(((prob,*order),i))
        taken={}
        for _,i in sorted(candidates):
            taken.setdefault(rows[i]['p'],i)
        result[s]=list(taken.values())[:ranking.POLICY['top_n']]
    return result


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
