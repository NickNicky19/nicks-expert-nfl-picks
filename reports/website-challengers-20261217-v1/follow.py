"""Read one published all-final W15 grade revision. Never refresh, replace or rank picks."""
import re
from score import *

def bind(snap, packet, board, stats, finals):
    from weekly_comparison_v1 import grade_reference
    w=snap['w']
    assert w==packet['week']==board['week'] and board['season']==packet['season']==2026
    assert snap['source']['sha256']==packet['board']['sha256']
    assert finals=={g['id']for g in board['games']},'NOT_ALL_GAMES_FINAL'
    original=grade_reference(packet,board,stats,finals)
    players={(p['id'],p['game_id']):p for p in board['players']}
    frozen={(p['player_id'],p['game_id'],p['native_category']):p for p in packet['rows'] if p['native_category'] in RULES}
    assert len(frozen)==len(snap['rows'])
    for r in snap['rows']:
        f=frozen.pop((r['p'],r['g'],r['k']))
        assert (f['line'],f['line_from'],f['forecast_value'])==(r['line'],r['book'],r['full'])
        p=players[r['p'],r['g']]
        entry=st.grade._bound_stats(board,p,stats.get(p['id']),game_id=r['g'])
        y,state=st.grade._prop_result(dict(key=r['k'],line=r['line']),'over',entry)
        r.update(y=y,state='known' if y is not None else 'dnp' if state=='dnp' else 'unknown')
    return original

def read_grade(snap,commit,digest):
    assert re.fullmatch('[a-f0-9]{40}',commit) and re.fullmatch('[a-f0-9]{64}',digest)
    prefix=f"output/data/weekly-comparison-v1/2026/w{snap['w']:02d}/"
    grade=json.loads(git(commit,prefix+'GRADE-'+digest+'.json',digest))
    b=grade['input_bindings']
    assert sha(Path(st.grade.__file__).read_bytes())==b['grader_code_sha256'],'REOPEN_MATCHING_PUBLISHED_GRADER'
    packet=json.loads(git(commit,prefix+'REFERENCE.json',b['packet_sha256']))
    board=json.loads(git(commit,packet['board']['path'],packet['board']['sha256']))
    assert b['packet_sha256']==sha(git(DATA,prefix+'REFERENCE.json'))
    def source(name):return json.loads(git(commit,b[name+'_path'],b[name+'_sha256']))
    final=source('final_games')
    assert (final['season'],final['week'])==(2026,snap['w'])
    ids={g['id'] for g in final['games'] if g['completed'] and g['state']=='post'}
    assert ids==set(b['qualified_final_games'])
    check=bind(snap,packet,board,source('native_stats'),ids)
    for k in ('numerical','ordinary_margin','strict_direction','first_six','full_selection'):
        assert check[k]==grade[k],k
    return dict(origin=snap['source'],grade_sha256=digest,revision=commit,scope='native statistical only',results=metrics([snap]))

if __name__=='__main__':
    s=load()[-1];assert s['w']==15
    results=read_grade(s,sys.argv[1],sys.argv[2])
    with Path(sys.argv[3]).open('xb') as f:f.write(encode(results))
