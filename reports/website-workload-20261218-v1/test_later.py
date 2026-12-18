from later import *
s=load()
try:grade(s[-1],DATA,'e1cb9176989c65da1b789bd3fc30bee60e7cf5096e7d4a39e1b4c16d7a9f4eed')
except AssertionError as e:assert str(e)=='NOT_ALL_GAMES_FINAL'
else:raise AssertionError('Incomplete board admitted')
assert all('y' not in r for r in s[-1]['rows'])
paths=subprocess.check_output(['git','ls-tree','-r','--name-only',DATA,'output/data/weekly-comparison-v1/2026/w14']).decode().splitlines()
for path in paths:
    if '/GRADE-' not in path:continue
    if len(json.loads(git(DATA,path))['input_bindings']['qualified_final_games'])<15:continue
    r=grade(s[-2],DATA,path.split('/GRADE-')[1][:-5])
    assert r['results']['outcomes']==dict(known=768,unknown=863)
    print('W15 refused, W14 native regression passed',path)
    break
else:raise AssertionError('Missing W14 all-final')
