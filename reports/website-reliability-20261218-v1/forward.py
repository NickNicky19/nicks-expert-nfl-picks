"""Read-only W16 shadow preparation. No dispatch, persistence claim or Website writes."""
import re
from signals import *
import rank as prior
import weekly_comparison_v1 as weekly
VERSION='WEBSITE-PEER-STABILITY-FORWARD-20261218-v1'
CONFIG='a61abd89416a75026c7bbf9670015aa1b0708e452544c409e64e71340801085c'
POLICY='551ee07861774ba2c90ad0e8097136c359807f92843dde5cd4b96ecffbe958ed'
MODEL='sleeper-matchup-classic-verified-history-v3'
def source(ref,w):
    assert re.fullmatch('[0-9a-f]{40}',ref)
    folder=f'output/data/weekly-comparison-v1/2026/w{w:02d}/'
    raw=git(ref,folder+'REFERENCE.json')
    p=json.loads(raw)
    assert p['registration_sha256']==CONFIG and p['owner']=='Website' and p['week']==w and p['season']==2026
    cfg=json.loads(git(ref,'config/weekly-comparison-v1.json',CONFIG))
    def binding(key):
        item=p[key]
        assert item['path']==folder+key.upper()+'-'+item['sha256']+'.json'
        return json.loads(git(ref,item['path'],item['sha256']))
    b=binding('board');q=binding('ranking')
    assert p['execution_model']==b['execution_model'] and b['execution_model']['model']==MODEL
    assert b['execution_model']['matchup_strength']==1 and p['origin']==weekly.origin_for(b,cfg)
    assert p['ranking']['policy_sha256']==q['policy_sha256']==POLICY and q["policy"]==ranking.policy_for(b)==ranking.PRESENCE_POLICY
    assert q['picks']==p['selection'] and q['display_board_sha256']==p['board']['sha256']
    assert p['website_source_sha']==q['website_source_sha'] and not q['frozen_proofs']
    at=weekly.instant(p['input_available_not_after'])
    assert at==weekly.instant(p['comparison_packet_issued_at'])
    assert weekly.instant(b['generated_at'])<=weekly.instant(q['prepared_at'])<=at
    assert (at-weekly.instant(b['generated_at'])).total_seconds()<=cfg['maximum_board_age_seconds']
    assert all(i['forecast_source']=='CURRENT_BASELINE' and i['model_version']==MODEL for sd in SIDES for i in q['picks'][sd])
    return b,p,sha(raw)
def derive(b,p):
    w=p['week']
    earlier=[r for v in read() if 6<=v['w']<w for r in v['rows']]
    assert set(r['w']for r in earlier)==set(range(6,w))
    at=p['comparison_packet_issued_at']
    rows,lists=snapshot(b,earlier,at,None,p['selection'])
    matches={(r['game_id'],r['player_id'],r['native_category']):r for r in p['rows']if r['native_category'] in RULES}
    assert len(matches)==len(rows)==sum(i['native_category']in RULES for i in p['rows'])
    for r in rows:
        item=matches.pop((r['g'],r['p'],r['k']))
        assert (item['team'],item['opponent'],item['position'],item['line_from'],item['line'],item['forecast_value'])==(r['team'],r['opp'],r['pos'],r['book'],r['line'],r['full'])
    s=dict(w=w,source=p['board'],rows=rows,orders={a:ranked(rows,a)for a in ('full','raw','role')},at=at)
    base=prior.make(s,b,earlier)
    players={p['id']:p for p in b['players']if p['pos']in ('QB','RB','WR','TE')}
    own,bank=peer_inputs(players.values(),{i:log(p,w)for i,p in players.items()})
    orders={a:base['orders'][a] for a in CONTROLS};orders['peers']={}
    support={}
    for sd in SIDES:
        ids=orders['full'][sd];d={}
        for i,t in zip(ids,base['signals_in_full_order'][sd],strict=True):
            r=rows[i];x=t['error'];k=r['k']
            if not t['error_supported']:d[i]=dict(score=x,state='base_fallback')
            else:
                weight,info=peer_factor(r,own[r['p'],k],bank[r['opp'],r['pos'],k])
                d[i]=dict(score=x if weight is None else x*weight,state='insufficient' if weight is None else 'native',**info)
        orders['peers'][sd]=sorted(ids,key=lambda i:-d[i]['score'])
        support[sd]=[d[i]for i in ids]
    return dict(orders=orders,signals=support,identity_fields=['g','p','k','book','line','full','role'],
                identities=[[r[k]for k in ('g','p','k','book','line','full','role')]for r in rows])
def window(p,now):
    assert p['week']==16 and p['season']==2026
    origin=p['origin']
    start,cut,deadline,first=(weekly.instant(origin[k])for k in ('preparation_start_utc','input_cutoff_utc','issuance_deadline_utc','earliest_kickoff_utc'))
    assert cut==weekly.instant('2026-12-23T14:30:00Z') and deadline==weekly.instant('2026-12-23T16:00:00Z')
    assert start<=weekly.instant(p['input_available_not_after'])<=cut<deadline<first
    assert p['lane']=='PENDING_PRIMARY_SERVER_PROOF' and weekly.instant(p['comparison_packet_issued_at'])<=now<=deadline
def prepare(ref,destination):
    if not __debug__:raise ValueError('Assertions required')
    b,p,digest=source(ref,16)
    window(p,weekly.live_now())
    data=derive(b,p);finished=weekly.live_now();window(p,finished)
    obj=dict(version=VERSION,state='PREPARED_ONLY_REQUIRES_EXTERNAL_PERSISTENCE_PROOFS',revision=ref,
             reference_sha256=digest,prepared=weekly.stamp(finished),origin=p['origin'],board=p['board'],
             comparison_packet_issued_at=p['comparison_packet_issued_at'],parent=RANK_SHA,ranking=data)
    path=Path(destination).resolve()
    for root in (Path.cwd().resolve(),HERE_R.parents[1]):
        if path.is_relative_to(root):raise ValueError('Fresh external review destination required')
    with path.open('xb')as f:f.write(encode(obj))
    assert path.read_bytes()==encode(obj)
    print('PREPARED_ONLY',sha(path.read_bytes()))
if __name__=='__main__':prepare(*sys.argv[1:])
