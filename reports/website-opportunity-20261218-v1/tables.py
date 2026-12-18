"""Human-readable comparative results from aggregate cells only."""
from pathlib import Path
import gzip,json,sys
r=json.loads(gzip.decompress((Path(__file__).parent/'RESULTS.json.gz').read_bytes()))
arms=['full','role','raw','volume','intensity']
def record(d):
    return str(d['hit'])+'–'+str(d['miss'])+''.join(' '+str(d[k])+suffix for k,suffix in [('unknown','?'),('dnp','D'),('push','P'),('abstain','A')]if d[k])
def score(q):return f"{q['mae']:.4f}" if 'mae'in q else '—'
weeks=[str(w)for w in range(6,15)]+['warmup','strict_v2','late_v3','supported_weeks','system']
out=['# Weekly and pooled reception results','','D statistical nonparticipation, ? unknown, P statistical push, A abstention. Dashes indicate unsupported forecasts. Overlapping summaries use W6–9 warmup, W9–12 strict v2, W13–14 late v3, W10–14 supported weeks and W6–14 system. Counts use exact saved pre-slate lines. See [lists](LISTS.csv) for order and identities.']
def header(name,unit):
    out.extend(['','## '+name,'','|Week|'+unit+'|'+'|'.join(arms)+'|','|---|---:|'+'---:|'*5])
def line(w,unit,cells):out.append('|'+str(w)+'|'+str(unit)+'|'+'|'.join(cells)+'|')
for label in ['native','all','provider','history']:
    header('MAE · '+label,'Known / available')
    for w in weeks:
        p=r[w]['population'][label]['numerical']
        line(w,str(p['raw']['known'])+' / '+str(p['raw']['expected']),[score(p[a]) for a in arms])
for label in ['native','all']:
    for mode in ['ordinary','strict']:
        for side in ['over','under','all']:
            header('Receptions · '+label+' · '+mode+' · '+side,'Offers')
            for w in weeks:
                p=r[w]['population'][label]
                line(w,p['offers'],[record(p['decisions'][mode][a][side])for a in arms])
for name in ['over','under','six','tickets']:
    header('Cross-category · '+name,'Weeks')
    for w in weeks:
        p=r[w]['lists']['six' if name=='tickets'else name]
        line(w,len(r[w]['weeks']),[record(p[a]['own'])if name!='tickets'else str(p[a]['tickets'].get('all_hit',0))+' perfect'for a in arms])
with open(sys.argv[1],'x')as f:print('\n'.join(out),file=f)
