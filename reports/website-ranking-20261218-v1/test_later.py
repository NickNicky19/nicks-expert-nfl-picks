from later import *
s=reopen()
try:later(s[-1],DATA,'e1cb9176989c65da1b789bd3fc30bee60e7cf5096e7d4a39e1b4c16d7a9f4eed')
except AssertionError as e:assert str(e)=='NOT_ALL_GAMES_FINAL'
else:raise AssertionError('premature')
assert all('state' not in r for r in s[-1]['rows'])
z=later(s[-2],DATA,'2acb1aef41ea118250393f44261bbe853c06fb0df86379799773be8f358b0bc1')
assert z['results']['weeks']==[14]
print('Incomplete W15 refused, W14 native check passed')
