"""Counterfactual snapshots. No scoring ledger, current outcomes or network."""
import collections as co
import bisect, gzip, hashlib, json, math, os, subprocess, sys
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent
sys.path.insert(0, str(Path.cwd() / "tools"))
import matchup_strength_study_v1 as st
import weekly_selected_rankings as ranking
from scoring import stat_value

DATA = '42ec4e04dc96ed9aec63ee480c4f1bb3b079c148'
NATIVE = '13a63adf9630b4d0f4b83bdcbfcb061771a87861'
NATIVE_PATH = 'reports/matchup-strength-2026-w1-w12-v1/native/'
RULES = ranking.POLICY['categories']
POINTS = ['full','raw','half','pool','role','gate']
ARMS = POINTS + ['cal']
SIDES = ('over','under')
sha = lambda b: hashlib.sha256(b).hexdigest()
encode = lambda obj: json.dumps(obj, sort_keys=True, separators=(',',':'),allow_nan=False).encode()
def git(ref, path, expected=None):
    raw=subprocess.check_output(['git','show',ref+':'+path],env=dict(os.environ,GIT_NO_LAZY_FETCH='1'))
    assert not expected or sha(raw)==expected, path
    return raw

def origins():
    boards=json.loads(git(NATIVE,NATIVE_PATH+'boards.json','475ef3da39697ef6a7e060c08821153c68bdd035a7df72969b8359d3b8025429'))
    for row in boards:
        if row['tier']=='ORIGINAL_INPUT' and (row['week'],row['lane']) in [(4,'NATIVE_LAST_BEFORE_GAME'),(5,'OLDER_PRE_SLATE')]:
            yield row['week'],row['source'],row['decision_at'],row['games'],None,row['lane']
    h1=json.loads(gzip.decompress((REPORTS/'probability-first-website-v1/H1_WEBSITE_REFERENCE.json.gz').read_bytes()))
    for r in h1:
        yield r['week'],r['source'],r['decision_at'],None,r['ordered'],'COMMON'
    for w in (13,14,15):
        r=json.loads(git(DATA,f'output/data/weekly-comparison-v1/2026/w{w}/REFERENCE.json'))
        assert r['lane']=='LATE_ORIGIN_SHADOW'
        yield w,dict(r['board'],revision=DATA),r['comparison_packet_issued_at'],None,r['selection'],r['lane']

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
def bucket(r):
    return (r['k'],bisect.bisect_right([-1,-.35,0,.35,1],(r['raw']-r['line'])/RULES[r['k']]['scale']))
def cell(r):return r['k'],sign(r['full']-r['raw'])

def learn(previous,history,players,w):
    losses,events,all_events=co.defaultdict(list),co.defaultdict(list),co.defaultdict(list)
    if w>=9:
        for r in previous:
            j=r['w']
            assert 6<=j<w
            p=players.get(r['p'])
            h=history.get(r['p'],{}).get(j)
            y=None
            if (p and h and p['pos']==r['pos'] and h[0]==r['opp'] and h[1]==r['team']
                    and h[2].get('_presence',{}).get('kind')=='actual'):
                y=stat_value(r['k'],h[2])
            if r['external']:
                value=None if y is None else int(y>r['line'])
                events[bucket(r)].append((j,value))
                all_events[r['k']].append((j,value))
            if y is not None and r['provider'] and r['raw']!=r['full']:
                losses[cell(r)].append((j,abs(r['full']-y)-abs(r['raw']-y)))
    return losses,events,all_events

def estimate(sample):
    good=[(w,t) for w,t in sample if t is not None]
    if len(good)>=20 and len(good)>=.6*len(sample) and len({w for w,_ in good})>=3:
        return (sum(t for _,t in good)+5)/(len(good)+10)

def attach(r,training):
    losses,bins,total=training
    L=losses.get(cell(r),[])
    supported=len(L)>=25 and len({j for j,_ in L})>=3
    r['gate_status']=('history' if not r['provider'] else 'equal' if r['full']==r['raw'] else
                      'insufficient' if not supported else 'retain' if mean(v for _,v in L)<0 else 'remove')
    r['gate']=r['full'] if r['gate_status'] in ('retain','history') else r['raw']
    r['gate_n']=len(L)
    if r['external']:
        sample=bins.get(bucket(r),[])
        r.update(prob=estimate(sample),prior=estimate(total.get(r['k'],[])),cal_n=sum(t is not None for _,t in sample),cal_possible=len(sample))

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

def snapshot(b,previous,when,games,expected):
    w=b['week']; assert b['season']==2026
    assert all(g['state']=='pre' and st.clock(g['kickoff'])>st.clock(when) for g in b['games'] if not games or g['id'] in games)
    players={p['id']:p for p in b['players'] if p['pos'] in ('QB','RB','TE','WR')}
    assert len(players)==sum(p['pos'] in ('QB','RB','TE','WR') for p in b['players'])
    hist={i:log(p,w) for i,p in players.items()}
    own,bank=peer_inputs(players.values(),hist)
    learned=learn(previous,hist,players,w)
    rows=[]
    for p in players.values():
        if games and p['game_id'] not in games:continue
        for q in p['props']:
            k=q['key']
            if k not in RULES:continue
            base,_=st.exact_base(q,2026)
            assert st.alpha_forecast(base,q['mf'],1)==q['adj']
            raw=st.alpha_forecast(base,q['mf'],0)
            pool,weighted,n,ng=role(base,q['adj'],k,own[p['id'],k],bank[p['opp'],p['pos'],k])
            line=q['line']
            ext=q['line_from'] in ('dk','sleeper')
            if ext:assert line%1==.5
            r=dict(w=w,g=p['game_id'],p=p['id'],pos=p['pos'],team=p['team'],opp=p['opp'],k=k,
                name=p['name'],book=q['line_from'],line=line,external=ext,provider=q['source']=='model',
                raw=raw,base=base,full=q['adj'],half=st.alpha_forecast(base,q['mf'],.5),
                pool=pool,role=weighted,n=n,games=ng,
                eligible=ext and ranking.eligible(p) and line>=RULES[k]['minimum_line']
                and type(q.get('over'))==type(q.get('n'))==int and 0<=q['over']<=q['n'])
            attach(r,learned)
            rows.append(r)
    lists={a:select(rows,a) for a in ARMS} if w!=4 else {}
    if expected:
        for s in SIDES:
            got=[tuple(rows[i][k] for k in ('g','p','k','book','line','full')) for i in lists['full'][s]]
            want=[tuple(x[k] for k in ('game_id','player_id','key','line_from','line','adj')) for x in expected[s]]
            assert got==want,(w,s,got,want)
    return rows,lists

def run(out):
    previous=[]; snapshots=[]
    for w,source,when,games,expected,lane in origins():
        board=json.loads(git(source['revision'],source['path'],source['sha256']))
        assert w==board['week']
        rows,lists=snapshot(board,previous,when,games,expected)
        print(w,lane,len(rows),sum(r['external'] for r in rows),sum(bool(r['n']) for r in rows),sum(r.get('prob')!=None for r in rows),flush=True)
        snapshots.append(dict(w=w,lane=lane,at=when,source=source,rows=rows,lists=lists))
        if w>=6: previous.extend(rows)
    assert len(previous)==len({(r['w'],r['g'],r['p'],r['k']) for r in previous})
    raw=gzip.compress(encode(snapshots),mtime=0)
    with Path(out).open('xb') as h:h.write(raw)
    print(sha(raw))

if __name__=='__main__':run(sys.argv[1])
