"""Offline audit of the unaltered late W14 arms. No fitting or policy selection."""
import json, collections, math, statistics, hashlib
from pathlib import Path
root = Path(__file__).parent
def load(name):
    return json.loads((root/name).read_bytes())

summary = load("completed.json")
assert summary["monday_sha256"] == hashlib.sha256((root/"monday.json").read_bytes()).hexdigest()
assert summary["input_bindings"] == load("input_bindings.json")
assert len(summary["input_bindings"]["qualified_final_games"]) == 15
assert not summary["retained"]["adjudication"]["conflicts"]
cases = load("frozen_cases.json")
arms = cases["numerical"]
assert len(arms) == 3 and all(len(a) == 1631 for a in arms)
def key(r):
    return tuple(r[k] for k in ("game_id","player_id","category","reference_index","line_from","line","base_source","state","actual"))
assert len({key(r)[:3] for r in arms[0]}) == 1631
for rows in zip(*arms, strict=True):
    assert len({key(r) for r in rows}) == 1
for i, a in enumerate(arms):
    s = summary['late']['arms'][i]
    assert s['alpha'] == (0, .5, 1)[i]
    for lane in ('strict','ordinary'):
        outcomes = collections.Counter(r[lane]['result'] for r in a if lane in r)
        assert sum(outcomes.values()) == 585 and outcomes['abstain'] == s[lane]['abstained']
        assert all(outcomes[k] == s[lane]['combined'][k] for k in ('hit','miss','dnp','push','unknown'))
    for r in a:
        assert (r['line_from'] in ('dk','sleeper')) == ('strict' in r)
        if 'strict' in r:
            assert r['base_source'] == 'provider_projection'
            delta = r['point']-r['line']
            assert r['strict']['result'] == ('abstain' if delta == 0 else 'dnp' if r['state']=='dnp' else
                'push' if r['actual']==r['line'] else 'hit' if (r['actual']-r['line'])*delta > 0 else 'miss')
    for cat, section in s['categories'].items():
        known = [r for r in a if r['category']==cat and r['state']=='known']
        assert math.isclose(statistics.mean(abs(r['point']-r['actual']) for r in known),section['numerical']['all']['mae'])
    for side in ('under','over','first_six'):
        listing=s['lists'][side]
        assert len(listing['rows']) == (6 if side=='first_six' else 12)
        assert len({r['player_id'] for r in listing['rows']}) == len(listing['rows'])
        for result in ('hit','miss','push','dnp','unknown'):
            assert listing['counts'][result]==sum(r['result']==result for r in listing['rows'])
    assert s['lists']['first_six']['rows'] == s['lists']['under']['rows'][:6]
for i in [0,1]:
    print('versus full', i/2,collections.Counter((u['strict']['result'],v['strict']['result']) for u,v in zip(
        arms[i],arms[2],strict=True) if 'strict' in u and u['strict']['side']!=v['strict']['side']))
events=[r for r in cases['event'] if r['available'] and r['state']=='known']
assert math.isclose(statistics.mean((r['p']-r['actual'])**2 for r in events), summary['late']['anytime_td']['brier'])
print('Scored TDs',collections.Counter(r['actual'] for r in events))
print('Attempts fallback fraction of squared error',
    sum((r['point']-r['actual'])**2 for r in arms[2] if r['category']=='pass_att' and r['state']=='known' and r['base_source']=='qualified_history_average') /
    sum((r['point']-r['actual'])**2 for r in arms[2] if r['category']=='pass_att' and r['state']=='known'))
print('Category | Decided outcomes | MAE no/half/full | Strict hits no/half/full')
for cat in sorted({r['category'] for r in arms[2]}):
    sub=[[r for r in arm if r['category']==cat and 'strict' in r and r['state']=='known'] for arm in arms]
    print('|',cat,'|',len(sub[0]),'|',' / '.join(f"{statistics.mean(abs(r['point']-r['actual']) for r in a):.3f}" for a in sub),'|',
          ' / '.join(str(sum(r['strict']['result']=='hit' for r in a)) for a in sub),'|')
