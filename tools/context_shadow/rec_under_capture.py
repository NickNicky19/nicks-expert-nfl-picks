"""W16–18 Website research only. Run after deploy with the original reference."""
from pathlib import Path
import json
import os
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'pull')]
import weekly_comparison_v1 as weekly
from rec_under_policy import (KEYS, POINT, PRIOR_SHA, RULES, SIDES, log, make,
                              peer_inputs, ranking, role, select, st)
from weekly_comparison_v1 import instant, require, sha, stamp

VERSION='WEBSITE-REC-UNDER-20261218-v1'
MODEL='sleeper-matchup-classic-verified-history-v3'
CONFIG='a61abd89416a75026c7bbf9670015aa1b0708e452544c409e64e71340801085c'
POLICY='551ee07861774ba2c90ad0e8097136c359807f92843dde5cd4b96ecffbe958ed'
DATES={16:'2026-12-23',17:'2026-12-30',18:'2027-01-06'}

def folder(w):
    return f'output/data/weekly-comparison-v1/2026/w{w:02d}/'

def bound(root,w):
    packet,data=weekly.read(root,folder(w)+'REFERENCE.json')
    cfg,config_hash=weekly.registration(root)
    require(config_hash==packet['registration_sha256']==CONFIG and packet['owner']=='Website'
            and packet['season']==2026 and packet['week']==w,'REFERENCE')
    def load(field):
        entry=packet[field]
        name=entry['path']
        require(name==folder(w)+field.upper()+'-'+entry['sha256']+'.json','BINDING_PATH')
        obj,b=weekly.read(root,name)
        require(sha(b)==entry['sha256'],'BINDING_DIGEST')
        return obj
    b=load('board')
    q=load('ranking')
    require(b['season']==2026 and b['week']==w and b['execution_model']==packet['execution_model']
            and b['execution_model']['model']==MODEL and b['execution_model']['matchup_strength']==1,'MODEL')
    require(weekly.origin_for(b,cfg)==packet['origin'] and not q['frozen_proofs']
            and q['display_board_sha256']==packet['board']['sha256']
            and q['policy_sha256']==packet['ranking']['policy_sha256']==POLICY
            and q['policy']==ranking.policy_for(b)==ranking.PRESENCE_POLICY
            and q['website_source_sha']==packet['website_source_sha']
            and q['picks']==packet['selection']
            and all(i['forecast_source']=='CURRENT_BASELINE' and i['model_version']==MODEL
                    for sd in SIDES for i in q['picks'][sd]),'RANKING')
    at=instant(packet['comparison_packet_issued_at'])
    require(instant(packet['input_available_not_after'])==at and
            instant(b['generated_at'])<=instant(q['prepared_at'])<=at and
            (at-instant(b['generated_at'])).total_seconds()<=cfg['maximum_board_age_seconds'],'AGE')
    require(packet['rows']==weekly.reference_rows(b,at),'OFFER_BINDINGS')
    return packet,b,sha(data)

def history(root,w):
    raw=(Path(__file__).parent/'rec_under_prior.json').read_bytes()
    require(sha(raw)==PRIOR_SHA,'HISTORY')
    old=[dict(zip(KEYS,v,strict=True),provider=True,external=True,k='rec') for v in json.loads(raw) if v[0]<w]
    sources={}
    for j in range(16,w):
        if not (root/folder(j)/'REFERENCE.json').exists():
            sources[j]='MISSING'
            continue
        batch=[]
        try:
            p,b,h=bound(root,j)
            if any(g['state']!='pre' or instant(g['kickoff'])<=instant(p['comparison_packet_issued_at']) for g in b['games']):
                sources[j]='NOT_COMPLETE_PREGAME'
                continue
            sources[j]=h
            for who in b['players']:
                if who['pos'] not in ('QB','RB','WR','TE'):continue
                for v in who['props']:
                    if v['key']=='rec' and v['source']=='model' and v['line_from'] in ('dk','sleeper'):
                        base,_=st.exact_base(v,2026)
                        require(v['line']%1==.5 and base==v['proj'],'PRIOR_OFFER')
                        batch.append(dict(w=j,p=who['id'],team=who['team'],pos=who['pos'],opp=who['opp'],
                                        k='rec',base=base,provider=True,external=True))
            require(len({r['p'] for r in batch})==len(batch),'DUPLICATE_PRIOR')
        except (ValueError,KeyError,TypeError,OSError,AssertionError) as err:
            # A partial prior may never leak rows or suppress the current reference.
            sources[j]='UNUSABLE_PRIOR_'+type(err).__name__
            continue
        old.extend(batch)
    return old,sources

def derive(root,p,b):
    w=p['week']
    prior,sources=history(root,w)
    players=[t for t in b['players'] if t['pos'] in ('WR','TE','QB','RB')]
    hist={t['id']:log(t,w) for t in players}
    require(len(hist)==len(players),'PLAYER_ID')
    own,bank=peer_inputs(players,hist)
    rows=[]
    for t in players:
        for v in t['props']:
            k=v['key']
            if k not in RULES:continue
            base,_=st.exact_base(v,2026)
            require(st.alpha_forecast(base,v['mf'],1)==v['adj'],'POINT')
            _,weighted,n,ng=role(base,v['adj'],k,own[t['id'],k],bank[t['opp'],t['pos'],k])
            line=v['line']
            ext=v['line_from'] in ('dk','sleeper')
            require(not ext or line%1==.5,'HALF_LINE')
            rows.append(dict(w=w,p=t['id'],g=t['game_id'],team=t['team'],pos=t['pos'],opp=t['opp'],k=k,
                book=v['line_from'],line=line,provider=v['source']=='model',external=ext,base=base,
                full=v['adj'],role=weighted,raw=st.alpha_forecast(base,v['mf'],0),n=n,games=ng,
                eligible=ext and ranking.eligible(t) and line>=RULES[k]['minimum_line']
                and type(v.get('over'))==type(v.get('n'))==int and 0<=v['over']<=v['n']))
    lists={a:select(rows,a) for a in POINT}
    for sd in SIDES:
        require([(rows[i]['g'],rows[i]['p'],rows[i]['k'],rows[i]['book'],rows[i]['line'],rows[i]['full'])
                 for i in lists['full'][sd]]==
                [(x['game_id'],x['player_id'],x['key'],x['line_from'],x['line'],x['adj'])
                 for x in p['selection'][sd]],'CONTROL_ORDER')
    s=dict(rows=rows,lists=lists,source=p['board'],w=w,lane=p['lane'],at=p['comparison_packet_issued_at'])
    out=make(s,b,prior)
    out['mixed_under']={a:[rows[i] for i in l['under']] for a,l in lists.items()}
    out['first_six']={a:dict(indices=v['under'][:6],state='SIX' if len(v['under'])>=6 else 'NO_TICKET')
                      for a,v in out['lists'].items()}
    out.update(prior=PRIOR_SHA,prior_references=sources)
    return out

def lane(p,now):
    day=DATES[p['week']]
    o=p['origin']
    start,cut,end,kick=[instant(o[k]) for k in ('preparation_start_utc','input_cutoff_utc','issuance_deadline_utc','earliest_kickoff_utc')]
    require([start,cut,end]==[instant(day+'T'+t+'Z') for t in ('14:06:00','14:30:00','16:00:00')],'WINDOW')
    at=instant(p['comparison_packet_issued_at'])
    require(start<=at<=now<kick and end<kick and p['lane'] in ('PENDING_PRIMARY_SERVER_PROOF','LATE_ORIGIN_SHADOW'),'PRE_SLATE')
    return 'PENDING_BOTH_SERVER_PROOFS' if at<=cut and now<=end and p['lane']=='PENDING_PRIMARY_SERVER_PROOF' else 'LATE_ORIGIN_SHADOW'

def capture(temp,dest):
    if not __debug__:raise RuntimeError('Assertions required')
    cpu=time.process_time()
    start=time.monotonic()
    c=json.loads((temp/'weekly-comparison-capture.json').read_bytes())
    if c['state'] not in ('PENDING_PRIMARY_SERVER_PROOF','LATE_ORIGIN_SHADOW'):return
    w=c['origin']['week']
    if w not in DATES:return
    p,b,digest=bound(ROOT,w)
    require(c['packet_path']==folder(w)+'REFERENCE.json' and digest==c['packet_sha256'] and
            c['state']==p['lane'] and c['origin']==p['origin'],'FRESH_CAPTURE')
    lane(p,weekly.live_now())
    out=derive(ROOT,p,b)
    issued=weekly.live_now()
    out.update(version=VERSION,state=lane(p,issued),origin=p['origin'],reference=digest,
               workflow_run=os.environ['GITHUB_RUN_ID'],attempt=os.environ['GITHUB_RUN_ATTEMPT'],
               issued_at=stamp(issued),production=False,
               source_code={f:sha((Path(__file__).parent/f).read_bytes()) for f in ('rec_under_capture.py','rec_under_policy.py')},
               cpu_before_write=time.process_time()-cpu,wall_before_write=time.monotonic()-start)
    payload=weekly.canonical(out)
    weekly.immutable_body(dest,'REC-UNDER-'+sha(payload)+'.json',payload)

if __name__=='__main__':
    capture(Path(os.environ['RUNNER_TEMP']),Path(sys.argv[1]))
