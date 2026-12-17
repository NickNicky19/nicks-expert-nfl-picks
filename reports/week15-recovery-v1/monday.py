"""Incremental statistical evidence for the previously pending event alone."""
import sys,json,collections
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/'tools'))
import dec14_outcomes as a
import dec14_frozen as f
read=lambda p:json.loads(Path(p).read_bytes())
base=Path(sys.argv[1]); new=Path(sys.argv[2]); orig=Path('output/data/archive/2026_w14.json')
g='401873123'
arc=read(orig)
sp='data/cache/stat-keys-presence-strict-v3/stats_2026_14.json'
gp='output/data/weeks/2026_w14.json'
stats=read(new/sp)
game,=[r for r in read(new/gp)['games']if r['id']==g]
s=a.Sources(base);assert s.is_final(game,14)
records={}; traces={}
urls={}
old=s.load
def tracked(k,u):
 if not (base/k).exists():urls[k]=u
 return old(k,u)
s.load=tracked
packet,board,_=f.forecasts()
target={(r['player_id'],r['native_category'])for r in packet['rows'] if r['game_id']==g}
for cohort in [arc,board]:
 for p in cohort['players']:
  if p['game_id']!=g: continue
  for r in p['props']:
   if not (r.get('lean') if cohort is arc else (p['id'],r['key']) in target):continue
   row,trace=a.resolve(s,cohort,game,p,r['key'],stats.get(p['id']),{})
   k=f.key(row)
   if k in records:assert row==records[k]
   records[k]=row
   if trace:traces[row['trace_sha256']]=trace
   if cohort is arc and row['source']!='native':print('new retained',p['name'],r['key'],r['line'],row['actual'],row['source'],row['reason'])
print(collections.Counter(v['reason']for v in records.values()))

if urls: print('needs', list(urls)); (base/'missing.json').write_text(json.dumps(urls))
out=dict(schema='website-w14-monday-final-admission-20261217-v1',scope='Only the previously pending game, statistical grading only. No venue settlement, feature input, reranking or forecast changes.',case_policy=a.VERSION,archive=a.sha(orig.read_bytes()),source_locks=s.locks,final_input_sha256=a.sha((new/gp).read_bytes()),native_sha256=a.sha((new/sp).read_bytes()),records=list(records.values()),traces=traces)
if len(sys.argv)>3:
 with open(sys.argv[3],'x') as h:json.dump(out,h,sort_keys=True)
