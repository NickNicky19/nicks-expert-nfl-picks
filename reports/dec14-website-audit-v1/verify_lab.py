from pathlib import Path
import sys, json
root=Path(__file__).resolve().parent
lab=Path(sys.argv[1])
fixture=json.loads((root/'LAB_PARSER_TEST.json').read_bytes())
import ast, types, json, hashlib, math, collections
from datetime import datetime, timezone
from dataclasses import dataclass
# Pinned definitions manually inspected. No import side effects or network. No Lab writes.
sources=types.SimpleNamespace()
methods={'evaluate':['instant'],'sources':['git_blob'],'export_history':['normalized','identify','observed_stats','number','participation'],
         'store':['finite','native_actual'],'outcome_feed':['digest','Week','parse_week','OutcomeBook']}
for name, methods_for_source in methods.items():
    src=Path(lab,name+'.py').read_bytes()
    if hashlib.sha256(src).hexdigest()!=fixture["code"][name+'.py']: raise ValueError("Not the approved Lab source")
    code=src.decode()
    parsed=ast.parse(code)
    parsed.body=[node for node in parsed.body if isinstance(node,(ast.FunctionDef,ast.ClassDef)) and node.name in methods_for_source]
    assert len(parsed.body)==len(methods_for_source)
    exec(compile(parsed, name, 'exec'))
sources.git_blob=git_blob
b=(root/'GAME_OUTCOMES_V1.json').read_bytes()
data=json.loads(b)
rec={'git_blob':git_blob(b),'sha256':digest(b),'bytes':len(b),'file_revision':'LOCAL_CHECK_ONLY','season':2026,'week':14,'source_committed_at':data['source_committed_at'],'state':'FILE_PRESENT'}
batch=parse_week(rec,b)
assert len(batch.games)==15 and len(batch.players)==661
book=OutcomeBook({(2026,14):[batch]})
cases=json.loads((root/'dec14_native_cases.json').read_bytes())['numerical'][2]
states=collections.Counter()
conflicts=[]
for r in cases:
    a=book.lookup(2026,14,r['game_id'],r['player_id'],r['category'],batch.games[r['game_id']]['kickoff'])
    states[(a['state'],r['state'])]+=1
    if a['actual']!=r['actual']:
        conflicts.append((r,a))
print(states,len(conflicts),conflicts[:1])
for x,expected in [(b+b' ','Outcome bytes disagree'),(b[:-1],'Outcome bytes disagree')]:
    try: parse_week(rec,x)
    except ValueError as e: assert str(e).startswith(expected)
    else:raise AssertionError
print('Readback, all event/player resolutions, tampered/truncated bytes tests complete; source clock is local test basis only, no publication asserted.')
print(rec)
import sys
sys.path.insert(0,str(Path.cwd()/'tools'))
from dec14_frozen import lab_readback
receipt=lab_readback(types.SimpleNamespace(parse_week=parse_week,OutcomeBook=OutcomeBook),b,cases,
 file_revision='LOCAL_CHECK_ONLY',source_committed_at=data['source_committed_at'])
bind={name+'.py':digest(Path(lab,name+'.py').read_bytes()) for name in methods}
receipt.update(methods=methods, code=bind, byte_integrity_negatives=['truncation','trailing space'],
  source_clock='Native source revision, fixture only', ingestion='Requires explicit Lab sidecar path support. No Multisport adoption asserted.',
  method='Only reviewed pinned definition bodies mounted locally. No source acquisition or history publication by the Lab parser.')
assert receipt==fixture, 'changed Lab parity'
