"""Run from 6572a421 with the locked December 14 supplement. Supply new board and stats from the same captured origin."""
import json,sys,hashlib,collections
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/'tools'))
import dec14_frozen as f
read=lambda p:json.loads(Path(p).read_bytes())
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
src=Path(sys.argv[1]); docs=Path(sys.argv[2]); dest=Path(sys.argv[3])
packet,board,arms=f.forecasts()
w=read(dest/'input_bindings.json')
assert w['packet_sha256']==f.REFERENCE
for name in ['final_games','native_stats']:
 assert sha(src/w[name+'_path'])==w[name+'_sha256']
games={r['id']:r for r in read(src/w['final_games_path'])['games']}
assert sorted(games)==w['qualified_final_games'] and all(r['completed'] is True and r['state']=='post' for r in games.values())
stats=read(src/w['native_stats_path'])
supp=Path('pull/dec14_adjudication_v1.json')
assert sha(supp)==f.ADMISSION
extra=f.panel_index(read(supp))
assert sha(docs/'aiyuk.json')=='c570d24c1cd35cf094d1d17867e6b4d1007233379b2c9c19775a7bfe888a5f5a'
for r in read(docs/'aiyuk.json')['cases']:
 assert f.key(r) not in extra
 extra[f.key(r)]=r
archive=Path('output/data/archive/2026_w14.json')
assert sha(archive)==sha(src/archive)
more=read(dest/'monday.json')
assert more['native_sha256']==w['native_stats_sha256'] and more['final_input_sha256']==w['final_games_sha256'] and more['archive']==sha(archive)
added=f.panel_index(dict(purpose='STATISTICAL_GRADING_ONLY',source_head=f.CURRENT,revision=more['case_policy'],
    cases=[p for p in more['records'] if p.get('trace_sha256')],traces=more['traces'],sources=more['source_locks']))
assert len(added)==85 and not extra.keys() & added.keys()
supplement=f.w.grade.supplemental_outcomes()
for k,row in added.items():
 assert k[0]=='401873123' and (2026,14,*k) not in supplement
 extra[k]=row
 supplement[(2026,14,*k)]=row
retained=f.w.grade.grade_week(read(archive),stats,set(games),supplements=supplement)
assert not retained['adjudication']['conflicts']
print('Retained incl adjudication',[(name, {k:v for k,v in retained[name].items() if isinstance(v,int)})for name in ['top_over','top_under','leans']])
print('Monday game',games['401873123']['home_score'],games['401873123']['away_score'])
results,cases=f.compare(packet,board,arms,stats,set(games),extra=extra)
print(results['numerical_coverage'],results['anytime_td'])
for a in results['arms']:
 print(a['alpha'],[(p,a[p]['combined']['hit'],a[p]['combined']['miss'],a[p]['combined']['unknown'],a[p]['combined']['dnp'])for p in ['strict','ordinary']],[(t,r['counts']['hit'],r['counts']['miss'],r['counts']['unknown'])for t,r in a['lists'].items()])
o=dict(state='ANALYSIS_ONLY_ORIGINALS_PRESERVED',monday_sha256=sha(dest/"monday.json"),input_bindings=w,retained=retained,late=results,games=f.game_summary(board["games"],games),case_stats_sha=sha(supp),DNP=sha(docs/'aiyuk.json'))
with (dest/'frozen_cases.json').open('x') as out:json.dump(cases,out,sort_keys=True,separators=(',',':'))
with (dest/'verified.json').open('x') as out:json.dump(o,out,sort_keys=True)
