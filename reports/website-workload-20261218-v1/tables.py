"""Render public aggregate comparisons from the same score file."""
import json,gzip,csv
from pathlib import Path
D=Path(__file__).parent
d=json.loads(gzip.decompress((D/'RESULTS.json.gz').read_bytes()))
def record(c):return f"{c['hit']}–{c['miss']} / {c['unknown']} / {c['dnp']}"
def header(f,columns):
    print('| '+' | '.join(columns)+' |',file=f)
    print('|'+'---|'*len(columns),file=f)
def row(f,values):print('| '+' | '.join(map(str,values))+' |',file=f)
arms=['full','role','raw','volume']
ranks=['1-6','7-12','1-12','13-24','25+','13+','all_eligible']
with (D/'WEEKS.md').open('w') as f,(D/'ERROR.csv').open('w') as g,(D/'DEPTH.csv').open('w') as h:
    print('# Frozen list depth and full-board decisions\n\nRecords show wins–losses / unknown / statistical DNP. Statistical rates exclude unresolved cases. Tickets count all-hit weeks among complete six-leg lists. Ordinary includes every Website-margin decision, before Top gates. Ranks refer to eligible distinct players per side. The first 12 are the published-rule cutoff. Columns and time windows overlap. W6–8 use only raw fallback for the volume arm.\n',file=f)
    output=csv.writer(g,lineterminator='\n')
    keys=['expected','known','changed','mae','rmse','bias','above','below','equal']
    output.writerow(['scope','category','population','arm','unknown','dnp',*keys])
    bins=csv.writer(h,lineterminator='\n')
    cols=['total','hit','miss','unknown','dnp','push','rate']
    bins.writerow(['scope','arm','side','rank_band','category',*cols])
    for k in ['all','strict_source','strict_v2','verified_v3',*map(str,range(6,15))]:
        v=d[k]
        print('##',k,'· Weeks',', '.join(map(str,v['weeks'])),file=f)
        print(f"\n{v['points']} rows, {v['coverage'].get('native',0)} workload-supported, {v['offers']} external offers.\n",file=f)
        header(f,['Method','Top O','Top U','First 6 U','All-hit weeks','Ordinary O','Ordinary U','Abstain'])
        for a in arms:
            x=v['selection'][a];z=v['decisions'][a]['all']['ordinary']
            row(f,[a,*[record(x[t]['own']) for t in ['over','under','six']],str(x['six']['tickets'].get('all_hit',0))+'/'+str(len(v['weeks'])),record(z['over']),record(z['under']),z['all']['abstain']])
        for side in ('under','over'):
            print('\n###',side.title(),file=f);print(file=f)
            header(f,['Method',*ranks])
            for a in arms:
                depth=v['depth'][a][side]
                row(f,[a,*[record(depth[j]['record'])for j in ranks]])
                for j,c in depth.items():
                    for cat,m in [('all',c['record']),*c['by_category'].items()]:
                        bins.writerow([k,a,side,j,cat,*[m[q]for q in cols]])
        if k!="14":print(file=f)
        for cat,details in v['numeric'].items():
            for pop in ('native','all'):
                for a in arms:
                    x=details[pop][a]
                    output.writerow([k,cat,pop,a,*[x['states'].get(i,0)for i in ('unknown','dnp')],*[x.get(i) for i in keys]])
