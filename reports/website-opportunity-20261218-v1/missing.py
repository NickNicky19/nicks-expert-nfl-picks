"""No grading changes. Deterministic private request subset, only aggregate counts for publication."""
from pathlib import Path
import sys,collections,json,gzip,hashlib
here=Path(__file__).resolve().parent
def load(p,expected):
    b=Path(p).read_bytes()
    if hashlib.sha256(b).hexdigest()!=expected:raise ValueError('binding mismatch')
    return json.loads(gzip.decompress(b))
def summarize(private,dest):
    boards=load(here.parent/'website-challengers-20261217-v1/FORECASTS.json.gz','fb75a066a27258530f499d4e8ece17cf00ed5acb1b65c9030fb7385703e2fc61')
    grades=load(private,'f7a36e6b31c7026ae4b7caef0bd48e8258d560f445d65af72a833be51aa1f6a0')
    counts=collections.Counter();missing=[];eligible=collections.Counter()
    for b,g in zip(boards[:-1],grades,strict=True):
        if b['w']<6:continue
        for i,(r,y) in enumerate(zip(b['rows'],g,strict=True)):
            source='provider' if r['provider']else 'history'
            counts[b['w'],source,'offer' if r['external']else 'internal',y['state']]+=1
            if not r['external'] or y['state']!='unknown':continue
            missing.append([b['w'],b['source']['sha256'],i,r['g'],r['p'],r['k'],r['book'],r['line']])
            eligible[r['k']]+=1
    assert len(missing)==164 and len({tuple(r[:3])for r in missing})==164
    data=json.dumps(missing,separators=(',',':')).encode()
    def union(fields):return len({tuple(r[i]for i in fields)for r in missing})
    report=dict(rows=len(missing),player_games=union([3,4]),games=union([3]),categories=eligible,
        scope='Original external offers with unknown statistics, all methods and sides together. No regrading.',
        subset_sha256=hashlib.sha256(data).hexdigest(),cells=[[*k,n] for k,n in sorted(counts.items())],
        fields=['week','forecast_source','threshold','state','rows'])
    with Path(dest).open('x')as f:print(json.dumps(report,indent=2),file=f)
    print(report['categories'],report['games'],report['player_games'])
if __name__=='__main__':summarize(*sys.argv[1:])
