"""Export only aggregate records from the frozen study."""
from pathlib import Path
import csv,sys,gzip,json
base=Path(__file__).resolve().parent
out=Path(sys.argv[1])
res=json.loads(gzip.decompress((base/'RESULTS.json.gz').read_bytes()))
def render(q):
    return f"{q['hit']}–{q['miss']}"+''.join(f" {q[k]}{c}" for k,c in [('unknown','?'),('dnp','D'),('push','P')] if q[k])
arms=['full','role','error','defense','workload','peers']
weeks=list(map(str,range(6,15)))+['legacy','strict_v2','late_v3','strict','all']
titles=dict(legacy='6–8 fallback',strict_v2='9–12 v2',late_v3='13–14 v3',strict='9–14',all='6–14')
md=['# Weekly and pooled records','','Statistical wins–losses with ? unknown, D statistical DNP and P push. Ticket columns show all-hit / failed / incomplete / no ticket. The overlapping bottom five groups summarize the weekly rows. FULL, ROLE and ERROR are the controls. The three other methods change only the order of ERROR’s choices. See [the report](README.md) for definitions.']
rows=[];cats=[]
for side in ['under','over']:
    for depth in ['6','12','3','24','all','tickets']:
        md+=['',f"## {side.title()} · {depth}",'','|Week|'+'|'.join(arms)+'|','|---|'+'---:|'*6]
        for week in weeks:
            line=[titles.get(week,week)]
            for a in arms:
                doc=res[week]['records'][side]
                m=doc['6' if depth=='tickets' else depth][a]
                q=m['own'];t=m['tickets']
                if depth=='tickets':
                    line.append(' / '.join(str(t.get(k,0))for k in ['all_hit','failed','incomplete','no_ticket']))
                    continue
                line.append(render(q))
                d=m['vs_error'] or {};f=m['support']
                key=dict(weeks=titles.get(week,week),side=side,depth=depth,method=a)
                rows.append(dict(**key,eligible=doc['all'][a]['own']['total'],**q,games=m['distinct_games'],
                    **{s:f.get(s,0)if f else None for s in ['native','base_fallback','insufficient']},
                    **{s:t.get(s,0)if depth=='6'else None for s in ['all_hit','failed','incomplete','no_ticket']},
                    **{k:render(m[k])for k in ['error','common','added','removed','capacity_matched','error_matched']},
                    **{k:d.get(k)for k in ['difference','game_se','week_se','range_without_one_week']},
                    normalized_error=m['normalized_error']))
                for k,v in m['by_category'].items():cats.append(dict(**key,category=k,**v,selected_mae=m['selected_mae'].get(k)))
            md.append('|'+'|'.join(line)+'|')
for name,tab in [('DEPTH',rows),('CATEGORY',cats)]:
    with (out/(name+'.csv')).open('x')as f:
        writer=csv.DictWriter(f,list(tab[0]),lineterminator='\n')
        writer.writeheader();writer.writerows(tab)
with (out/'WEEKS.md').open('x')as f:f.write('\n'.join(md)+'\n')
print(len(rows),len(cats))
