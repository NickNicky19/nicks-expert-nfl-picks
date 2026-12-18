"""No network. Define a public reference panel and screen already identity-qualified private observations."""
import sys,json,gzip,hashlib,math
from pathlib import Path
from datetime import datetime
from collections import defaultdict
ROOT=Path(__file__).resolve().parent
sha=lambda x:hashlib.sha256(x).hexdigest()
def panel():
    b=(ROOT.parent/'website-challengers-20261217-v1/FORECASTS.json.gz').read_bytes()
    assert sha(b)=='fb75a066a27258530f499d4e8ece17cf00ed5acb1b65c9030fb7385703e2fc61'
    s,=[v for v in json.loads(gzip.decompress(b)) if v['w']==6]
    assert s['at']=='2026-10-15T23:45:00.000Z'
    assert s['source']['sha256']=='17e5dca0b067aad98ebe11ae7075347c06604bde3183d1fe5a99832d8cf3da8a'
    ids=[j for j,r in enumerate(s['rows']) if r['book']=='dk' and r['k']=='pass_cmp']
    assert sha(json.dumps(ids,separators=(',',':')).encode())=='2885872ad2d25796f102107121deb014d829029e2f64887362ce75e8be027e9a'
    assert len(ids)==27 and len(set(s['rows'][i]['g'] for i in ids))==14
    return dict(study='Website reference only, no SmartStake matches yet',board=s['source']['sha256'],
        cutoff=s['at'],season=2026,week=6,market_tier='unverified',original_quote_clock=None,
        rows=[dict(ordinal=i,**{f:s['rows'][i][f] for f in ['g','p','pos','team','opp','book','k','line']}) for i in ids])
def pairs(rows,cut,age):
    """Coverage-only after a separate source/alias/identity mapping. No stale price resurrection."""
    if type(age)!=int or age<0:raise ValueError('predeclared maximum age in milliseconds required')
    last=defaultdict(list)
    for r in rows:
        if type(r['seen_ms'])!=int:raise ValueError('timestamp')
        if r['seen_ms']>cut:continue
        key=(r['book_id'],r['selection_id'])
        if not all(key):raise ValueError('book or selection missing')
        if not last[key] or last[key][0]['seen_ms']<r['seen_ms']:last[key]=[r]
        elif r['seen_ms']==last[key][0]['seen_ms']:last[key].append(r)
    pool=defaultdict(lambda:defaultdict(set))
    for group in last.values():
        x=group[0]
        if any(y!=x for y in group):continue
        if x['identity_ok'] is not True or x['excluded_brand'] is not False or not x['brand']:continue
        if x['is_live'] is not False or x['deleted'] is not False or x['same_line'] is not True:continue
        if x['period']!='full_incl_ot' or type(x['alternate'])!=bool or x['side'] not in ('over','under'):continue
        price=x['price']
        if cut-x['seen_ms']>age or type(price) not in (float,int) or not math.isfinite(price) or price<=1:continue
        pool[x['ordinal'],x['book_id'],x['brand'],x['alternate'],x['line']][x['side']].add(price)
    return {k for k,d in pool.items() if len(d['over'])==len(d['under'])==1}
if __name__=='__main__':
    with open(sys.argv[1],'x')as f:print(json.dumps(panel(),indent=2),file=f)
