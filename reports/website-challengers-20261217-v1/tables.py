"""Tabulate already-scored aggregates. No individual outcome publication."""
import json,gzip,math,csv,statistics
from pathlib import Path
R=Path(__file__).parent
data=json.loads(gzip.decompress((R/'adjudicated.json.gz').read_bytes()))
arms=['full','raw','half','pool','role','gate','cal']
def cell(c):
    return f"{c['hit']}–{c['miss']} / {c['unknown']} / {c['dnp']}"
def fmt(x):return '—' if x is None else f"{x:.4f}"
def table(f,cols,rows):
    print('| '+' | '.join(cols)+' |',file=f)
    print('|'+'---|'*len(cols),file=f)
    for row in rows:print('| '+' | '.join(map(str,row))+' |',file=f)
    print(file=f)
with (R/'MAE.csv').open('w') as f,(R/'SELECTION.csv').open('w') as g,(R/'OFFERS.csv').open('w') as h:
    m,s,o=(csv.writer(k,lineterminator='\n') for k in (f,g,h))
    metrics=['mae','rmse','bias','above','below','exact','changed_vs_full']
    counts=['hit','miss','rate','unknown','dnp','push','abstain','unavailable','total']
    m.writerow(['scope','category','population','arm','available','known','dnp','unknown',*metrics])
    o.writerow(['scope','category','arm','rule','side',*counts])
    s.writerow(['scope','arm','product','comparison','slots','overlap','all_hit','failed','incomplete','no_ticket',*counts])
    for label,d in data.items():
        for k,c in d['categories'].items():
            for base in ['all','provider','history','learned','offered','peer_supported']:
                x=c[base]
                for a in arms[:-1]:
                    m.writerow([label,k,base,a,x['available'],*[x['states'].get(i,0)for i in ('known','dnp','unknown')],*[x[a][i] for i in metrics]])
        for a in arms:
            x=d['arms'][a]
            for k,v in [('all',x)]+[(k,c[a])for k,c in d['categories'].items()]:
                for r in ['strict','ordinary']:
                    for side in ['all','over','under']:
                        o.writerow([label,k,a,r,side,*[v[r][side][i] for i in counts]])
            if 'six' not in x:continue
            for what in ('over','under','six'):
                b=x[what]
                for compare in ['own','matched','full_matched','full_ordinary_on_own']:
                    tickets=b['tickets'] if compare=='own' and what=='six' else {}
                    s.writerow([label,a,what,compare,b['capacity'],b['overlap'],*[tickets.get(i,0)if tickets else '' for i in ('all_hit','failed','incomplete','no_ticket')],*[b[compare][i]for i in counts]])
with (R/'TABLES.md').open('w') as f:
    print('# Frozen comparisons by period\n\nEach cell in the decision tables gives wins–losses / unknown / statistical DNP. Numerical values are MAE in category units. CAL has no point forecast. CAL strict uses all supported probabilities, and CAL ordinary is the 60% screen. Empty lists carry no accuracy claim. The ticket column gives all-hit / failed / incomplete / no ticket. Each panel is a separate view, not additional observations.\n',file=f)
    for tag in ['all_common','H1','legacy','8','strict_v2','late_v3','learned_window']+list(map(str,range(4,15))):
        d=data[tag];print('##',tag,'· Weeks',','.join(map(str,d['weeks'])),'\n',file=f)
        print(d['games'],'games,',d['expected'],'points,',d['offers'],'external offers. Probability support',d['probability']['supported'],', scored',d['probability']['all']['n'],', Brier',fmt(d['probability']['all']['prob']['brier']),'.\n',file=f)
        def rows():
            for a in arms:
                c=d['arms'][a];o=c['ordinary']
                yield [a,cell(c['strict']['all']),cell(o['over']),cell(o['under']),o['all']['abstain'],o['all']['unavailable']]
        table(f,['Arm','Strict','Ordinary O','Ordinary U','Abstained','Unavailable'],rows())
        if tag!='4':
            table(f,['Arm','Top O','Top U','First six U','Tickets'],([a,*[cell(d['arms'][a][p]['own']) for p in ['over','under','six']],'/'.join(str(d['arms'][a]['six']['tickets'].get(i,0)) for i in ['all_hit','failed','incomplete','no_ticket'])]for a in arms))
        table(f,['Category','Known / available']+arms[:-1],([k,str(c['all']['states'].get('known',0))+' / '+str(c['all']['available']),*[fmt(c['all'][a]['mae']) for a in arms[:-1]]]for k,c in d['categories'].items()))
    print('## Top-list uncertainty · W6–14\n\nPercentage-point differences in pooled decided rates with whole-week delete-one jackknife SE and the range of leave-one-week-out contrasts. Nine blocks, descriptive only.\n',file=f)
    comp=[]
    for a,b in [('role','pool'),('role','full'),('gate','raw'),('gate','full'),('half','full')]:
        for p in ('over','under','six'):
            armsdata=data['all_common']['arms'];x,y=armsdata[a][p],armsdata[b][p]
            q=[100*(x['omit_week'][str(i)]-y['omit_week'][str(i)])for i in range(6,15)]
            comp.append([a,b,p,fmt(100*(x['own']['rate']-y['own']['rate'])),fmt(math.sqrt(8*statistics.pvariance(q))),fmt(min(q)),fmt(max(q))])
    table(f,['Candidate','Control','Product','Delta','SE','Low','High'],comp)
path=R/'TABLES.md'
path.write_text('\n'.join(line.rstrip() for line in path.read_text().splitlines()).rstrip()+'\n')
with (R/'LISTS.csv').open('w') as f:
    out=csv.writer(f, lineterminator='\n')
    out.writerow(['week','input_time','lane','arm','side','rank','under_six_ticket','game','player_id','name','category','book','line','point','p_over_experimental','provider_base','also_full'])
    for snap in json.loads(gzip.decompress((R/'FORECASTS.json.gz').read_bytes())):
        for a,lists in snap['lists'].items():
            for side,values in lists.items():
                for rank,i in enumerate(values,1):
                    r=snap['rows'][i]
                    out.writerow([snap['w'],snap['at'],snap['lane'],a,side,rank,
                        side=='under' and len(values)>=6 and rank<=6,r['g'],r['p'],r['name'],r['k'],r['book'],r['line'],
                        r[a] if a!='cal' else '',r['prob'] if a=='cal' else '',r['provider'],i in snap['lists']['full'][side]])
