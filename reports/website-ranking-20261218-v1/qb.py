"""Pregame grouping of published player projection identities. No outcome reads."""
from rank import *
def ids(b):
    bank={t:set() for p in b['players'] if (t:=p.get('team'))}
    for p in b['players']:
        if p['pos']!='QB' or not p['team']:continue
        proj=p.get('proj') or {}
        v=proj.get('pass_att')
        if not ranking.number(v) or v<=0:continue
        if '_presence' in proj:
            assert proj['_presence']['kind']=='projection' and proj['_presence']['original_components']['pass_att']==v
        bank[p['team']].add(p['id'])
    return {k:next(iter(v)) if len(v)==1 else None for k,v in bank.items()}
def groups(before,current):
    return {t:('unknown' if not p or not before.get(t) else 'stable' if p==before[t] else 'change') for t,p in current.items()}
def main(dest):
    before={};out=[]
    for w,s in enumerate(read()[3:],6):
        assert s['w']==w
        src=s['source'];b=json.loads(git(src['revision'],src['path'],src['sha256']))
        now=ids(b);v=groups(before,now)
        out.append(dict(w=w,board=src['sha256'],teams=now,group=v))
        print(w,co.Counter(v.values()),co.Counter(v[r['team']]for r in s['rows'] if r['k']=='rec'))
        before=now
    with Path(dest).open('xb') as f:f.write(encode(out))
if __name__=='__main__':main(sys.argv[1])
