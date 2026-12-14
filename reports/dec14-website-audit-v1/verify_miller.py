from pathlib import Path
import csv,json,re,hashlib,gzip,subprocess,zipfile,time,resource
import sys
p=Path(sys.argv[1])
old=Path(sys.argv[2])
sha=lambda b:hashlib.sha256(b).hexdigest()
read=lambda x:json.loads(x.read_bytes())
start=time.monotonic();sources={}
for d,names in [(p,['roster','transactions','log']),(old,['roster_weekly','snaps','weekly'])]:
 for n in names:
  b=(d/n).read_bytes(); lock=read(d/(n+'.lock'));assert len(b)==lock['bytes'] and sha(b)==lock['sha256'];sources[n]=lock
def rows(n):return list(csv.DictReader(gzip.open(old/n,'rt')))
slug='8dbbea51dd4b71428e2e1f770751980100880762'
apath='output/data/archive/2026_w09.json'
a=subprocess.check_output(['git','show',slug+':'+apath]); assert sha(a)=='4425c117670b8e7c9c02b7d70ccb9b1a6b2e1e882adf3f3cbecb3c1cfa9c9348'
archive=json.loads(a)
checks=['output/data/weeks/2026_w09.json','data/cache/stat-keys-presence-strict-v3/stats_2026_09.json']
gid='401873039';pid='9757';eid='4599739'
game,=[g for g in read(Path(checks[0]))['games'] if g['id']==gid]
assert game['completed'] is True and game['state']=='post' and game['home']=='NO' and game['away']=='CLE' and game['kickoff']=='2026-11-08T18:00Z'
assert pid not in read(Path(checks[1]))
player,=[r for r in archive['players']if r['id']==pid and r['game_id']==gid]
assert player['pos']=='RB' and player['team']=='NO' and player['opp']=='CLE' and player['name']=='Kendre Miller' and not player['late']
props=[r for r in player['props']if r['lean']]
assert [(r['key'],r['line'],r['lean'],r['line_from'])for r in props]==[('rush_yd',36.5,'under','dk'),('rush_rec_yd',46.5,'under','dk')]
r,=[r for r in rows('roster_weekly')if r['week']=='9' and r['sleeper_id']==pid]
binding={k:r[k]for k in ['gsis_id','pfr_id','sleeper_id','espn_id','status','status_description_abbr','week','game_type','team','season','full_name','position']}
assert [r[k] for k in binding]==['00-0038551','MillKe01',pid,eid,'CUT','W03','9','REG','NO','2026','Kendre Miller','RB']
assert not any(v['week']=='9' and v['player_id']==r['gsis_id']for v in rows('weekly'))
assert not any(v['week']=='9' and v['pfr_player_id']==r['pfr_id']for v in rows('snaps'))
team=read(p/'roster');log=read(p/'log')
assert team['$ref'].split('?')[0].endswith('/events/'+gid+'/competitions/'+gid+'/competitors/18/roster') and not any(str(v['playerId'])==eid for v in team['entries'])
assert gid not in log['events'] and not any(v['week']==9 for v in log['events'].values())
assert f'/athletes/{eid}/gamelog?season=2026' in sources['log']['url']
tx=(p/'transactions').read_text()
matches=[v for v in re.findall(r'<tr\b.*?</tr>',tx,re.S)if 'Kendre Miller' in v]
transaction,=matches
assert '<td class="nfl-c-transactions-report__date">11/07</td>' in transaction and '/team/players-roster/kendre-miller/' in transaction and 'waived RB Kendre Miller' in re.sub('<[^>]+>','',transaction)
assert sources['transactions']['url']=='https://www.neworleanssaints.com/team/transactions/2026'
out=dict(revision='dec14-miller-early-edition-dnp-v1',scope='Original W9 prestart archive only. Statistical participation grading. Not production features, an Under hit, an operator void or a claim that the waiver was known before the saved forecast.',
 event={k:game[k]for k in ('id','kickoff','home','away','home_score','away_score','state','detail','completed')},
 identity=binding,
 original=dict(commit=slug,path=apath,saved_at=archive['saved_at'],sha256=sha(a),quote_clock='unknown'),
 source_head='c7708345b171184cc67788d40654d5c0f97aef48',inputs={n:sha(Path(n).read_bytes()) for n in checks},
 evidence=dict(dispositive='New Orleans Saints 2026 transaction register explicitly waived linked RB Kendre Miller on November 7 before kickoff November 8. No intervening return shown.',transaction_date='2026-11-07',time_of_day=None,transaction_html_row_sha256=sha(transaction.encode()),transaction_player_slug='kendre-miller',corroboration='Exact weekly NO roster CUT/W03. No contrary participation in event ESPN team entry, game log, native cache, weekly stats or snaps. Missing rows alone are insufficient.'),
 cases=[dict(season=2026,week=9,game_id=gid,player_id=pid,category=t['key'],line=t['line'],side=t['lean'],line_from=t['line_from'],adj=t['adj'],state='dnp',actual=None,venue_settlement='UNKNOWN')for t in props],sources=sources)
body=(json.dumps(out,indent=2,sort_keys=True)+'\n').encode()
assert body==Path(__file__).with_name("miller.json").read_bytes()
print(sha(body),len(body))
