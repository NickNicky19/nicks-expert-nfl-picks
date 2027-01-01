"""Run inside the existing writer only. Attach approved display editions atomically."""
from astra_weekly import *
def pack(root,origins):
 result=[]
 for o in origins:
  y,w=o['season'],o['week']
  require(y>2026 and 1<=w<=18,'scope')
  d=root/str(y)/f'w{w:02}'
  if (d/'missed.json').exists():
   require(not (d/'issue.json').exists() and json.loads((d/'missed.json').read_bytes())['origin']==o,'missed conflict')
   result.append(dict(season=y,week=w,state='missed'));continue
  if not d.exists():
   result.append(dict(season=y,week=w,state='missing' if utc()>stamp(o['deadline']) else 'waiting'));continue
  issue,h=read_issue(d)
  require(issue['origin']==o and issue['schema']=='astra-weekly-v1','origin')
  parent=None;versions=[]
  for i,p in enumerate(sorted(d.glob('*-grade.json')),1):
   raw=p.read_bytes();g=json.loads(raw)
   require(p.name==f'{i:06}-grade.json' and g['issue']==h and g['parent']==parent and sha(raw)==(d/(p.name+'.sha256')).read_text(),'chain')
   parent=sha(raw);versions.append(dict(hash=parent,graded=g['graded'],values=g['values'],groups=g['groups']))
  result.append(dict(season=y,week=w,state='research',hash=h,versions=versions,**{k:issue[k]for k in ('computed','cutoff','lists','requests','players','board_sha256')}))
 require(len(result)==len({(r['season'],r['week']) for r in result}),'duplicate')
 return dict(schema='astra-score-1',weeks=result)
if __name__=='__main__':
 import tempfile
 p=Path('config/astra-display-origins-v1.json')
 if p.exists():
  root=Path('output/data/astra-weekly-v1')
  raw=encode(pack(root,json.loads(p.read_bytes())))
  root.mkdir(exist_ok=True,parents=True)
  with tempfile.NamedTemporaryFile(dir=root,delete=False)as tmp:tmp.write(raw)
  os.replace(tmp.name,root/'index.json')
