"""Offline build of the standalone pregame companion. No runtime reporting checkout."""
import ast,gzip,hashlib,json,sys
from pathlib import Path
base=Path(__file__).resolve().parent
parent=base.parent/'website-challengers-20261217-v1'
work=base.parent/'website-workload-20261218-v1'
dest=Path(sys.argv[1])
f=(parent/'FORECASTS.json.gz').read_bytes()
assert hashlib.sha256(f).hexdigest()=='fb75a066a27258530f499d4e8ece17cf00ed5acb1b65c9030fb7385703e2fc61'
keys='w g p team opp pos base line book'.split()
items=[[r[k]for k in keys] for s in json.loads(gzip.decompress(f)) if 6<=s['w']<=15 for r in s['rows']
       if r['k']=='rec' and r['provider'] and r['external']]
raw=json.dumps(items,separators=(',',':')).encode()
(dest/'rec_under_prior.json').write_bytes(raw)
code='''"""Frozen SHADOW ranking only. Built by website-reception-unders-20261218-v1/assemble.py.
Original forecast.py, project.py and pre.py selections from 4b8f181d082d5837518f7ae4e29cc60976045b3c.
Only these filtered W6–15 prior provider offers enter the calibration history. No grades.
"""
import collections as co
import math
from statistics import mean
import matchup_strength_study_v1 as st
import weekly_selected_rankings as ranking
from scoring import stat_value

RULES = ranking.POLICY['categories']
POINT = ('full','role','raw')
SIDES = ('over','under')
PRESENCE = 'nfl-data-presence-strict-v3'
'''
code+=f'PRIOR_SHA = "{hashlib.sha256(raw).hexdigest()}"\nKEYS = {keys!r}\n'
for path,names in [(parent/'forecast.py','workload log profile peer_inputs role sign side select'),
                   (work/'project.py','played ranked'),(base/'pre.py','residual prior_errors probability orders make')]:
    src=path.read_text()
    for name in names.split():
        node=next(n for n in ast.parse(src).body if getattr(n,'name',None)==name)
        code+='\n\n'+ast.get_source_segment(src,node)+'\n'
(dest/'rec_under_policy.py').write_text(code)
