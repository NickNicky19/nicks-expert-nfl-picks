"""Reformat public aggregates. CSV columns preserve denominators and grade states."""
from pathlib import Path
import gzip,json,csv
D=Path(__file__).parent
R=json.loads(gzip.decompress((D/'RESULTS.json.gz').read_bytes()))
A=('full','role','raw','agree','error','spread')
def cell(x):
    c=x['own']
    return f"{c['hit']}–{c['miss']} / {c['unknown']} / {c['dnp']}"
def show(out,vals):
    print('| '+' | '.join(str(x) for x in vals)+' |',file=out)
with (D/'WEEKS.md').open('w') as h,(D/'DEPTH.csv').open('w') as g,(D/'RECEPTIONS.csv').open('w') as r:
    w=csv.writer(g,lineterminator='\n');rec=csv.writer(r,lineterminator='\n')
    stats=('total','hit','miss','unknown','push','dnp','rate')
    rec.writerow(['scope','qb','team_weeks','history_fallback','arm','provider_available','known','unknown','DNP','MAE','RMSE','bias','prob_known','Brier_p0','Brier_p1'])
    w.writerow(['scope','side','top','arm','games','supported','fallback','common_bets','add_w','add_l','remove_w','remove_l','all_hit_6','failed_6','incomplete_6','no_ticket',*stats,'delta_full','game_se','week_se','omit_low','omit_high'])
    print('# Weekly and cumulative records\n\nEach cell shows wins–losses / unresolved / statistical DNP. Rates and matched comparisons are in DEPTH.csv. The last column counts all-hit six-leg weeks. FULL uses the historical Website order. ROLE and RAW are earlier controls. AGREE, ERROR and SPREAD preserve every FULL player-line choice before the cutoff. W6–8 are pure FULL fallback for ERROR. Weeks overlap across panels.\n',file=h)
    for scope in ['all','strict','strict_v2','late_v3',*map(str,range(6,15))]:
        block=R[scope]
        print('##',scope,'· Weeks',', '.join(map(str,block['weeks'])),file=h)
        for sd in ['under','over']:
            d=block['ranking'][sd]
            print('\n###',sd.title(),file=h); print(file=h)
            show(h,['Method','Top 3','Top 6','Top 12','Top 24','All ranked','All-hit weeks'])
            show(h,['---']*7)
            for a in A:
                t=d['6'][a]['tickets']
                show(h,[a.upper(),*[cell(d[k][a])for k in ['3','6','12','24','all']],str(t.get('all_hit',0))+'/'+str(len(block['weeks']))])
                for cut,arms in d.items():
                    x=arms[a];q=x['vs_full'] or {};s=x['support'];count=x['own']
                    w.writerow([scope,sd,cut,a,x['distinct_games'],s.get('supported',0)if s else '',s.get('fallback',0)if s else '',x['common']['total'],x['added']['hit'],x['added']['miss'],x['removed']['hit'],x['removed']['miss'],*[t.get(key,0)if cut=='6' else '' for key in ('all_hit','failed','incomplete','no_ticket')],*[count[key]for key in stats],q.get('difference'),q.get('game_se'),q.get('week_se'),*q.get('range_without_one_week',['',''])])
        if scope!='14':print(file=h)
        for grp in ['change','stable','unknown']:
            v=block['receptions'][grp];p=v['probabilities']['paired']
            for a,c in v['points'].items():
                rec.writerow([scope,grp,v['team_weeks'],v['history'],a,c['expected'],c['known'],c['states'].get('unknown',0),c['states'].get('dnp',0),c.get('mae'),c.get('rmse'),c.get('bias'),p['n'],*[p.get(m,{}).get('brier')for m in ('p0','p1')]])
