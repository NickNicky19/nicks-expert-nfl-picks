import json,requests,subprocess,datetime,hashlib,concurrent.futures
ref='42ec4e04dc96ed9aec63ee480c4f1bb3b079c148'
def git(p):return subprocess.check_output(['git','show',ref+':output/data/'+p])
ptr='weekly-selected-rankings.json'
link=json.loads(git(ptr))
def sha(body):return hashlib.sha256(body).hexdigest()
def get(p):
    r=requests.get('https://nicknicky19.github.io/nicks-expert-nfl-picks/data/'+p,timeout=25)
    r.raise_for_status()
    assert git(p)==r.content,p
    return {'path':p,'sha256':sha(r.content),'observed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'http_status':r.status_code}
with concurrent.futures.ThreadPoolExecutor(3)as workers:
    files=list(workers.map(get,['week.json',ptr,link['path']]))
a=json.loads(git(link['path']))
b=json.loads(git('week.json'))
assert sha(git(link['path']))==link['sha256'] and sha(git('week.json'))==a['display_board_sha256']==link['display_board_sha256']
print(json.dumps(dict(production=ref,files=files,week=b['week'],model=b['execution_model']['model'],strength=b['execution_model']['matchup_strength'],ranking_sha256=link['sha256'],counts={s:len(v)for s,v in a['picks'].items()},sources=sorted(set(i['forecast_source'] for v in a['picks'].values()for i in v)),scope='HTTP and Git byte parity. No browser render or new run.'),indent=2))
