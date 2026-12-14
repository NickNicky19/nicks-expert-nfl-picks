"""Python 3.11. Run with the immutable files in ABC_INPUTS.json under their keys in one directory.
python website_abc_metadata.py /path/to/input-directory > ABC_CROSSWALK.json
Only compact public metadata enters the result. No fits, row-level forecasts or credentials.
"""
import csv, hashlib, json, sys
from collections import Counter, defaultdict
from pathlib import Path

data=Path(sys.argv[1])
refs=json.loads(Path(__file__).with_name("ABC_INPUTS.json").read_text())
for key, ref in refs.items():
    assert hashlib.sha256((data/key).read_bytes()).hexdigest()==ref["sha256"], key

def records(key):
    with (data/key).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def body(key):
    return json.loads((data/key).read_bytes())

def index(key):
    rows=records(key)
    by_id={r["record_id"]:r for r in rows}
    assert len(by_id)==len(rows)==4964
    return by_id

scores=index("ALL_METHOD_SCORES.csv")
years=index("METHOD_YEAR_INVENTORY.csv")
assert years.keys()==scores.keys()
ledger=body("A-ledger.json")
d=ledger["label_dictionaries"]
manifest={r['source_id']:r for r in records('b_manifest.csv')}
sources=defaultdict(list)
blank_seasons=defaultdict(list)
for k, y in years.items():
    s=scores[k]
    assert all(y[f]==s[f] for f in ['target','product_id','evaluation_panel_id'])
    assert y['procedure_id']==(s['procedure_id'] or s['procedure_label'])
    src=s['source_id']
    if not y['source_id']:
        assert y["evaluation_seasons"]=="[2026]" and y["evaluation_weeks"]=="[7]"
        assert s["season"]=="2026" and s["week"]=="7"
        sources[src].append(k)
    else:
        assert y["source_id"]==src
    if y["evaluation_seasons"]=="[]":
        assert src in ('S001','S003')
        assert ledger['sources'][src]['sha256']==manifest[src]['sha256']
        x=ledger['records'][int(k.removeprefix("UAG-"))-1]
        ptr="/".join(d['pointer_tokens'][p] for p in d['pointer'][x[8]])
        assert (src,s['source_pointer'],s['target'],s['procedure_label'],s['product_id'],s['evaluation_panel_id'],s['period'])==(
            d['source'][x[7]],ptr,d['target'][x[1]],d['method'][x[2]],d['product'][x[3]],d['panel'][x[0]],d['period'][x[4]])
        blank_seasons[src,s['evaluation_panel_id']].append(k)

# Date references concern aggregate evaluation panels only. Neither a fit manifest nor a season-by-season result.
def panel(s):
    if s.startswith('W6_'): return [2026], 'all.md', [6]
    if 'development' in s: return [2022,2023], 'prob.md' if s.startswith('INITIAL_') else 'pass.md', None
    if 'validation' in s: return [2024], 'prob.md' if s.startswith('INITIAL_') else 'pass.md', None
    if 'H8gate' in s: return [2022,2023,2024],'h8.md',None
    if '854games' in s: return [2022,2023,2024],'role.md',None
    if 'approved97' in s: return [2022,2023,2024],'pass.md',None
    if s=='legacy_all_roles_2023': return [2023],'pass.md',None
    if '2022-2024' in s: return [2022,2023,2024],'prob.md',None
    if '2023+2024' in s: return [2023,2024],'prob.md',None
    dates=[i for i in [2022,2023,2024] if str(i) in s]
    assert len(dates)==1
    return dates,'prob.md',None

groups=[]
for (sid,key),ids in sorted(blank_seasons.items()):
    dates,note,weeks=panel(key)
    groups.append(dict(source_id=sid,evaluation_panel_id=key,records=len(ids),evaluation_years_reported=dates,weeks_reported=weeks,evidence=note))
assert sum(x['records'] for x in groups)==1255 and sorted(map(len,sources.values()))==[66,66]
by_years=Counter()
for g in groups:by_years[str(g["evaluation_years_reported"])]+=g["records"]
products=records("ALL_OWNER_PRODUCTS.csv")
totals=Counter()
for p in products:
    w,l=[int(p['COMBINED_'+r] or '0') for r in ('wins','losses')]
    if w+l==0:
        totals['no_positive_denominator']+=1
        continue
    assert w+l==int(p['decided'])
    keys=['OVER_wins','OVER_losses','UNDER_wins','UNDER_losses']
    if all(p[k] for k in keys):
        ow,ol,uw,ul=map(lambda k:int(p[k]),keys)
        assert (ow+uw,ol+ul)==(w,l)
        totals['full_side_arithmetic']+=1
    else:
        totals['combined_only']+=1

a=[r for r in products if r['owner']=='A']
arms=[r for r in a if r['method'] not in ['W0','W1','ALWAYS_OVER','ALWAYS_UNDER']]
assert len(arms)==29 and all(x['actual_decided_weeks']=='[4,5,6,7]' for x in arms)
assert (data/'a.md').read_bytes()==(data/'a_c.md').read_bytes()
m=body('m3.json')
assert m.get('schema')!='C-PREGAME-RUN-v4' and not m.get('games',[])
assert m['event']['native_event_id']=='401873096' and m['event']['game_id']=='2026_13_KC_LA'
assert 'C06_NEW_TYPED_CAPTURE_IN_ELIGIBLE_TRAINING_WINDOW' in (data/'C.py').read_text().splitlines()[121]
print(json.dumps(dict(version="website-ABC-metadata-20261214-v1",scope="Owner public aggregates and identity metadata only. No edits to owners, fits, model admission or original records.",
   B=dict(matched=4964,source_id_updates_by_record_id=sources,blank_source_evaluation="2026 W7",blank_seasons_by_source=Counter({s:sum(len(ids) for (sid,key),ids in blank_seasons.items() if sid==s) for s in ['S001','S003']}),
       blank_season_scope="Join by source_id and evaluation_panel_id among empty evaluation_seasons only. Recovered reported panel periods, not verified training dates, exact weekly membership or single-season estimates. S001 and S003 pointers, dictionaries and source digests reconciled against A ledger. Underlying compressed parts not separately present in reviewed A PR tree. Owner B to backfill its year inventory, A to confirm original members and fit windows before reuse.",
       panel_counts=by_years,blank_season_crosswalk=groups),
   A=dict(rows=len(a),methods=len(arms),reference_rows=len(a)-len(arms),evidence="A original equals C intake. W4-7 only, 2116 cases in 45 games, 704 player-games. No A saved W8–9 predictions here. Two TE identities unavailable. Role-qualified and all-role results remain distinct. Timing unverified. A owns missing exact outputs and identity proof. Later infrastructure success cannot restore them."),
   C=dict(product_rows=len(products),totals=totals,dispositions=Counter(p['decision'] for p in products),simulation_unavailable=sum(p['method'].startswith(('D-P::','S-P::')) and p['actual_decided_weeks']=='[]' for p in products),
   guard=dict(cutoff=body('c06.json')['actual_input_cutoff_UTC'],event=m['event'],run=m['run'],product=m['product'],forecast_support=m['coverage']['supported'],exclusions=m['coverage']['unavailable'],reason="C.py line 122 asserts nonempty games before testing intersection. Typed M3 supplies event.game_id and no top-level games/schema. Cannot infer leakage. C owns a typed manifest and consumer binding plus strict cutoff regression checks. No blanket exclusions or clock edits."))),indent=2))
