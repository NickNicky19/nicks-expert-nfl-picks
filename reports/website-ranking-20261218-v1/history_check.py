"""Post-freeze check only. The public prior-game index is never read by rank.py."""
from rank import *
from evaluate import reopen
def main():
    verified=json.loads(git(DATA,'output/data/verified-int-v1/index-v2.json','89d755d633f6d3e939b997c2ee7cf638c56be8f3f2ad263e0506d3fce58c1164'))
    approved={(x['week'],x['game_id'],x['player_id'],x['team'],x['opponent']) for x in verified['cases']if x['verified_value']==0}
    previous=[]
    for s in reopen():
        w=s['w'];src=s['source'];b=json.loads(git(src['revision'],src['path'],src['sha256']))
        ps={p['id']:p for p in b['players'] if p['pos'] in ('QB','RB','TE','WR')}
        logs={(p['id'],h['w']):h for p in ps.values()for h in p['log']}
        pool=co.defaultdict(list);per=co.defaultdict(list)
        additions=0
        for r in previous:
            pid,j,k=r['p'],r['w'],r['k']
            h=logs.get((pid,j))
            if not h or not r['external']:continue
            a=h.get('st')or {};meta=a.get('_presence',{});o=meta.get('original_row',{})
            if not o or o.get('team')!=r['team'] or ps[pid]['team']!=r['team'] or ps[pid]['pos']!=r['pos']:continue
            if h['opp']!=r['opp'] or o.get('opponent')!=r['opp']:continue
            fields=o['stats']
            if fields.get('gp')!=1 and not (fields.get('off_snp',0)>0 and h['snp']<=h['tsnp']):continue
            assert str(o['player_id'])==pid and meta['source_context']['week']==j<w
            parts=['rush_yd','rec_yd'] if k=='rush_rec_yd' else [k]
            if any(a.get(f) is None for f in parts):continue
            for f in parts:
                if a[f]!=fields.get(f):
                    assert w>=13 and k=='pass_int' and a[f]==0 and fields.get(f) is None
                    assert (j,r['g'],pid,r['team'],r['opp']) in approved
                    additions+=1
            err=abs(sum(a[f] for f in parts)-r['full'])
            pool[k].append((j,err));per[pid,k].append(err)
        rank=s['ranks']
        for sd in SIDES:
            for i,q in zip(rank['orders']['full'][sd],rank['signals_in_full_order'][sd],strict=True):
                r=s['rows'][i];k=r['k'];ls=pool[k];hist=per[r['p'],k]
                assert len(hist)==q['prior_n']
                valid=len(ls)>=25 and len(set(t for t,x in ls))>=3 and len(hist)>=2
                assert valid==q['error_supported']
                score=abs(r['full']-r['line'])/RULES[k]['scale']
                if valid:
                    prior=sum(x for t,x in ls)/len(ls)
                    score*=prior/((sum(hist)+4*prior)/(4+len(hist)))
                assert abs(q['error']-score)<1e-12
        print(w,sum(map(len,pool.values())),len(pool['pass_int']),additions)
        previous.extend(s['rows'])
if __name__=='__main__':main()
