"""Additive candidate called only by the existing post-grade writer. No network."""
import datetime as dt, hashlib, json, os, subprocess
from pathlib import Path
utc=lambda:dt.datetime.now(dt.timezone.utc)
def require(ok,msg):
 if not ok:raise ValueError(msg)
def stamp(s):
 t=dt.datetime.fromisoformat(s)
 require(t.utcoffset()==dt.timedelta(0),'UTC required')
 return t
def encode(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False,ensure_ascii=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def save(p,b):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb')as f:f.write(b);f.flush();os.fsync(f.fileno())
 require(p.read_bytes()==b,'readback')
def read_issue(d):
 raw=(d/'issue.json').read_bytes()
 require((d/'issue.sha256').read_text()==sha(raw),'bad or interrupted issue')
 return json.loads(raw),sha(raw)
def capture(folder,origin,body,ranking,pointer,app,clock=utc):
 if (folder/'issue.json').exists():read_issue(folder);return 'frozen'
 start,end=map(stamp,[origin['start'],origin['deadline']])
 t=clock()
 if t<start:return 'early'
 if t>end:return 'missed'
 board=json.loads(body)
 for f in ('season','week'):
  require(origin[f]==board[f]==ranking[f],'scope')
 require(origin['season']>2026 and start<end,'protected')
 require(pointer['display_board_sha256']==ranking['display_board_sha256']==sha(body),'board mismatch')
 require(sha(app.read_bytes())==origin['app_sha256'],'engine drift')
 generated=stamp(board['generated_at'])
 require(generated<=stamp(ranking['prepared_at'])<=stamp(pointer['published_at'])<=t and (t-generated).total_seconds()<=3600,'age')
 require(board['games']and all(g['state']=='pre'and not g.get('completed')and stamp(g['kickoff'])>end for g in board['games']),'kickoff')
 require(board['execution_model']['model']=='sleeper-matchup-classic-verified-history-v3','version')
 require(sha(encode(ranking))==pointer['sha256'],'ranking')
 for side in ('over','under'):
  for pick in ranking['picks'][side]:
   require(pick['forecast_source']=='CURRENT_BASELINE' and pick['model_version']==board['execution_model']['model'] and stamp(pick['selected_at'])==stamp(ranking['prepared_at']),'non-Classic ranking')
 req=dict(board=board,ranking=ranking,cutoff=t.isoformat())
 engine=Path(__file__).with_name('astra_freeze.cjs')
 a=json.loads(subprocess.check_output(['node',engine,app],input=encode(req),timeout=20))
 done=clock()
 if done>end:return 'missed'
 require(t<=done and done-generated<=dt.timedelta(hours=1),'clock')
 playing={json.loads(k['id'])[1] for x in a['lists'] for k in x['all']}|{json.loads(k)[1] for x in a['requests'] for g in x['ordered'] for k in g}
 metadata=[{k:p[k] for k in ('game_id','id','team','opp')} for p in board['players'] if p['id']in playing]
 require(len(metadata)==len(playing),'duplicate identity')
 data=encode(dict(players=metadata,schema='astra-weekly-v1',status='research-only-witness-pending',origin=origin,cutoff=t.isoformat(),computed=done.isoformat(),board_sha256=sha(body),ranking_sha256=pointer['sha256'],generated=board['generated_at'],engine=sha(engine.read_bytes()),**a))
 save(folder/'issue.json',data)
 require(clock()<=end,'interrupted late capture')
 save(folder/'issue.sha256',sha(data).encode())
 return 'captured'
def group(states):
 if 'void' in states:return 'void'
 if all(s in ('hit','miss')for s in states):return 'all-correct' if 'miss' not in states else 'miss'
 return 'known-miss-incomplete' if 'miss' in states else 'incomplete'
def revise(folder,values,bindings,clock=utc):
 a,h=read_issue(folder)
 ids={r['id'] for x in a['lists'] for r in x['all']}|{k for x in a['requests']for g in x['ordered']for k in g}
 require(ids==values.keys(),'grade coverage')
 for k,(v,s)in values.items():
  require(s in ('hit','miss','push','dnp','unknown','pending','void'),'state')
  if v is None:require(s not in ('hit','miss','push'),'missing')
  else:
   *_,line,side=json.loads(k)
   require(type(v)in (float,int)and s==('push' if v==line else 'hit' if (v>line)==(side=='over')else 'miss'),'inconsistent outcome')
 results=[[group([values[k][1]for k in g])for g in r['ordered']]for r in a['requests']]
 prior=None
 for i,p in enumerate(sorted(folder.glob('*-grade.json')),1):
  raw=p.read_bytes();prev=json.loads(raw)
  require(p.name==f'{i:06}-grade.json'and prev.get('issue')==h and prev['parent']==prior and (folder/(p.name+'.sha256')).read_text()==sha(raw),'broken chain')
  prior=sha(raw)
 if prior and prev['values']==values:return 'unchanged'
 b=encode(dict(issue=h,parent=prior,values=values,groups=results,bindings=bindings,graded=clock().isoformat()))
 p=folder/f'{i+1 if prior else 1:06}-grade.json';save(p,b);save(folder/(p.name+'.sha256'),sha(b).encode())
 return 'appended'
def main():
 root=Path('output/data');policy=Path('config/astra-display-origins-v1.json')
 if not policy.exists():return 'disabled-no-approved-origins'
 import weekly_comparison_v1 as old
 import weekly_selected_rankings as selector
 origins=json.loads(policy.read_bytes())
 seen=set()
 for o in origins:
  y,w=o['season'],o['week']
  require(type(y)is int and y>2026 and type(w)is int and 1<=w<=18 and (y,w)not in seen,'protected or duplicate')
  seen.add((y,w))
 for o in origins:
  y,w=o['season'],o['week'];d=root/'astra-weekly-v1'/str(y)/f'w{w:02}'
  if utc()<stamp(o['start']):continue
  if not (d/'issue.json').exists():
   if utc()>stamp(o['deadline']):
    if not (d/'missed.json').exists():save(d/'missed.json',encode(dict(origin=o,observed=utc().isoformat(),state='missed')))
    continue
   require(not (d/'missed.json').exists(),'missed origin')
   pointer,ranking=selector.read_public(root)
   print(capture(d,o,(root/'week.json').read_bytes(),ranking,pointer,Path('output/app.js')))
   continue
  issue,_=read_issue(d)
  require(issue['origin']==o,'calendar drift')
  stats_path=Path(f'data/cache/stat-keys-presence-strict-v3/stats_{y}_{w:02}.json')
  if not stats_path.exists():continue
  stats_raw=stats_path.read_bytes();stats=json.loads(stats_raw)
  current=(root/'week.json').read_bytes()
  if json.loads(current)['week']!=w or json.loads(current)['season']!=y:
   historical=root/f'weeks/{y}_w{w:02}.json'
   if not historical.exists():continue
   current=historical.read_bytes()
  games=json.loads(current)
  require((games['season'],games['week'])==(y,w),'grade scope')
  ids={r['id'] for x in issue['lists'] for r in x['all']}|{k for x in issue['requests']for g in x['ordered']for k in g}
  vals={}
  for k in ids:
   event,pid,stat,book,line,side=json.loads(k)
   g,=[g for g in games['games']if g['id']==event]
   if g['state']!='post' or g.get('completed')is not True or utc()<=stamp(g['kickoff']):vals[k]=[None,'pending'];continue
   p,=[p for p in issue['players']if p['id']==pid and p['game_id']==event]
   entry=old.grade._bound_stats(games,p,stats.get(pid),game_id=event)
   v,s=old.grade._prop_result(dict(key=stat,line=line),side,entry)
   vals[k]=[v,'unknown' if s=='unresolved' else s]
  print(revise(d,vals,dict(stats=sha(stats_raw),games=sha(current),grader=sha(Path(old.grade.__file__).read_bytes()))))
 return 'done'
if __name__=='__main__':print(main())
