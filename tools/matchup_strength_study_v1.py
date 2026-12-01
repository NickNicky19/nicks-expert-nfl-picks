"""Frozen three-strength matchup study; no fits, source collection or activation.

The zero-only fixture replay is a retained-input counterfactual. This module
uses the production Matchups and grading/selection functions, not another
football model or grader. Original boards, caches and selections are read-only.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'pull'))
import grade
import scoring
from matchup import Matchups

VERSION = 'website-matchup-strength-study-v1'
SOURCE_PIN = 'ab10cbe2dd3e1d3dbd20fb6d54e45902a1e5cd6f'
WORKBOOK_SHA = 'b0fe332b765cd0ef72887e06f36debef76829089e4f3ceb563f0ed85d93d0762'
ALPHAS = (0, 0.5, 1)
BOOTSTRAP_SEED = 20261201
BOOTSTRAP_DRAWS = 1000
NUMERIC = frozenset(scoring.CATEGORIES) - {'anytime_td'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def clock(value):
    require(type(value) is str, 'UTC_CLOCK_REQUIRED')
    instant = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(instant.tzinfo is not None and instant.utcoffset().total_seconds() == 0, 'UTC_CLOCK_REQUIRED')
    return instant


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = canonical(value) + b'\n'
    if path.exists():
        require(path.is_file() and not path.is_symlink() and path.read_bytes() == body, 'IMMUTABLE_STUDY_OUTPUT_CHANGED')
    else:
        with path.open('xb') as stream:
            stream.write(body)
    return dict(path=path.as_posix(), bytes=len(body), sha256=hashlib.sha256(body).hexdigest())


def alpha_factor(control_factor, alpha):
    require(type(alpha) in (int, float) and alpha in ALPHAS, 'ONLY_FROZEN_THREE_ALPHAS')
    require(number(control_factor) and .75 <= control_factor <= 1.25 and
            round(control_factor, 3) == control_factor, 'CLIPPED_ROUNDED_CONTROL_FACTOR_REQUIRED')
    return round(min(1.25, max(.75, 1 + alpha * (control_factor - 1))), 3)


def alpha_forecast(exact_base, control_factor, alpha):
    require(number(exact_base), 'EXACT_BASE_REQUIRED')
    return round(exact_base * alpha_factor(control_factor, alpha), 2)


def exact_base(prop, season):
    """Return a known exact base, never reverse rounded adj/mf.

    Legacy average rows may be reconstructed only from their complete retained
    known-value list. This is labeled reconstruction, not original vintage proof.
    """
    for field in ('forecast_base', 'base_used'):
        if field in prop:
            require(number(prop[field]), 'INVALID_EXPLICIT_BASE')
            return prop[field], prop.get('forecast_base_source', 'explicit_base')
    if prop.get('source') == 'model' and number(prop.get('proj')):
        return prop['proj'], 'literal_saved_provider_projection'
    if prop.get('source') == 'average':
        values = prop.get('values')
        if (type(values) is list and type(prop.get('n')) is int and len(values) == prop['n'] and len(values) >= 2
                and all(type(x) is dict and x.get('s') == season and number(x.get('v')) for x in values)):
            return statistics.mean(x['v'] for x in values), 'reconstructed_exact_saved_history_values'
    return None, 'UNAVAILABLE_EXACT_BASE'


def strength_board(control, alpha):
    """Preserve line/selector rules and change only the declared strength.

    The board's production model tag is retained solely to invoke its exact
    selector policy. Returned wrapper/records identify the counterfactual arm;
    these objects must never be served as production forecasts.
    """
    require(type(alpha) in (int, float) and alpha in ALPHAS, 'ONLY_FROZEN_THREE_ALPHAS')
    board = deepcopy(control)
    records = []
    for player in board.get('players', []):
        for prop in player.get('props', []):
            key = prop.get('key')
            if key not in NUMERIC:
                continue
            base, source = exact_base(prop, board['season'])
            row = dict(game_id=player['game_id'], player_id=player['id'], category=key, alpha=alpha,
                       original_control_point=prop.get('adj'), control_factor=prop.get('mf'),
                       exact_base=base, base_source=source, available=False)
            records.append(row)
            if base is not None and key in ('pass_att','pass_cmp','pass_td','pass_int','rush_att','rec') and base < 0:
                prop['adj'], prop['lean'] = None, None
                row['state'] = 'INVALID_NEGATIVE_COUNT_BASE'
                continue
            if base is None or not number(prop.get('mf')):
                prop['adj'], prop['lean'] = None, None
                row['state'] = 'UNAVAILABLE_EXACT_BASE_OR_FACTOR'
                continue
            value = alpha_forecast(base, prop['mf'], alpha)
            require(alpha != 1 or value == prop.get('adj'), 'ALPHA1_DOES_NOT_REPRODUCE_DECLARED_CONTROL')
            row.update(available=True, state='COUNTERFACTUAL_POINT', factor=alpha_factor(prop['mf'], alpha), point=value)
            if alpha != 1:
                prop['adj'] = value
                if prop.get('line_from') == 'ours':
                    prop['line'] = scoring.round_to_half(value)
                prop['our_line'] = scoring.round_to_half(value)
                prop['lean'] = None
                if prop.get('line_from') in ('dk', 'sleeper') and number(prop.get('line')):
                    gap = value - prop['line']; margin = scoring.CATEGORIES[key]['lean']
                    prop['lean'] = 'over' if gap > margin else 'under' if gap < -margin else None
    return board, records


def corrected_proxy_control(original, weeks, *, decision_at, input_binding):
    """Reconstruct one declared control on an unchanged published-board cohort.

    This is a counterfactual on the existing board's numeric query rows, not an
    original forecast or an authenticated historical roster reconstruction.
    All factors are recomputed from the same supplied history version; exact
    provider points remain literal and history bases use that version's values.
    """
    import history_admission_v1 as admission
    when = clock(decision_at)
    require(all(type(w) is int and w < original['week'] for w in weeks), 'ONLY_PRIOR_WEEK_INPUTS')
    require(all(clock(g['kickoff']) > when and g.get('state') == 'pre' for g in original['games']), 'PRESLATE_CONTROL_REQUIRED')
    version = VERSION + '::corrected-published-board-cohort-proxy-v1'
    positions = {p['id']:p['pos'] for p in original['players'] if p.get('pos') in scoring.POSITION_CATEGORIES}
    mx = Matchups(weeks, positions, membership_mode='legacy_current_roster', history_version=version,
                  cutoff=decision_at, season=original['season'], input_binding=input_binding)
    control = deepcopy(original)
    control['generated_at'] = decision_at
    control['counterfactual_control'] = dict(version=version, original_board_sha256=digest(original),
        original_generated_at=original['generated_at'], decision_at=decision_at,
        cohort='UNCHANGED_PUBLISHED_BOARD_ROSTER_PROXY_NOT_ORIGINAL_FACTOR_COHORT',
        source_vintage='RETAINED_PREGAME_BYTES_AT_SEPARATELY_PROVEN_LATER_PERSISTENCE',
        query_scope='Existing numeric prop rows only; absent original prop/provider fields not invented.',
        quote_clocks='UNKNOWN_ORIGINAL_OFFER_OBSERVATION_CLOCKS', live_activation=False)
    diffs=[]
    for player in control['players']:
        for prop in player.get('props', []):
            key=prop['key']
            if key not in NUMERIC: continue
            values=[]; eligible=0
            for week in sorted(weeks):
                entry=weeks[week].get(player['id'])
                if entry is None or not admission.played(entry): continue
                eligible += 1
                actual=scoring.stat_value(key, entry['stats'])
                if actual is not None:
                    values.append(dict(s=original['season'],w=week,opp=entry.get('opp'),v=round(actual,2)))
            average=statistics.mean(x['v'] for x in values) if values else None
            base=(prop['proj'] if prop.get('source')=='model' and number(prop.get('proj')) else
                  average if prop.get('source')=='average' and len(values)>=2 else None)
            before={k:deepcopy(prop.get(k)) for k in ('adj','mf','mf_n','proj','source','line','line_from','lean','n','values')}
            trace=mx.factor_trace(player['opp'],player['pos'],key,average)
            prop.update(forecast_base=base, forecast_base_source='literal_saved_provider_projection' if prop.get('source')=='model' else 'corrected_history_average',
                        history_view_version=version, mf=trace['factor'], mf_n=trace['player_game_n'],
                        n=len(values), values=values, factor_binding_sha256=digest(trace))
            prop['adj']=round(base*prop['mf'],2) if base is not None else None
            prop['our_line']=scoring.round_to_half(prop['adj']) if prop['adj'] is not None else None
            if prop.get('line_from')=='ours': prop['line']=prop['our_line']
            prop['lean']=None
            if prop.get('line_from') in ('dk','sleeper') and number(prop.get('line')) and prop['adj'] is not None:
                gap=prop['adj']-prop['line']; margin=scoring.CATEGORIES[key]['lean']
                prop['lean']='over' if gap>margin else 'under' if gap < -margin else None
            prop['over']=sum(x['v']>prop['line'] for x in values) if number(prop.get('line')) else 0
            diffs.append(dict(player_id=player['id'], game_id=player['game_id'], category=key,
                before=before, exact_base=base, corrected_factor=prop['mf'], corrected_point=prop['adj'],
                corrected_factor_n=prop['mf_n'], eligible_prior_games=eligible, known_history=len(values),
                unknown_history=eligible-len(values), target_average=average, trace_sha256=digest(trace),
                factor_changed=before['mf']!=prop['mf'], point_changed=before['adj']!=prop['adj'],
                base_source=prop['forecast_base_source']))
    return control, diffs, mx


def metrics(rows):
    errors = [x['prediction'] - x['outcome'] for x in rows]
    if not errors:
        return dict(decided=0, MAE=None, MSE=None, RMSE=None, bias=None)
    mse = statistics.mean(x*x for x in errors)
    return dict(decided=len(errors), MAE=statistics.mean(abs(x) for x in errors), MSE=mse,
                RMSE=math.sqrt(mse), bias=statistics.mean(errors))


def _tally(values):
    t = grade.tally(values)
    return dict(wins=t['hit'], losses=t['miss'], decided=t['n_decided'], rate=(t['hit']/t['n_decided'] if t['n_decided'] else None),
                pushes=t['push'], unknown=t['unresolved'], dnp=t['dnp'])


def evaluate_board(board, stats, *, alpha, control_version, outcome_resolver=None):
    """Qualified native outcomes through the unchanged canonical grader.

    Cases are defined by the forecast board, never by eventual gradability.
    Unknown participation/components stay visible. No archive override is
    copied into a model or silently applied to a new grading population.
    """
    variant, availability = strength_board(board, alpha)
    numerical = defaultdict(list); side = defaultdict(lambda: defaultdict(list)); counts = defaultdict(Counter)
    details = []
    for player in variant.get('players', []):
        entry = grade._bound_stats(variant, player, stats.get(player['id']), game_id=player['game_id'])
        participation = grade.participation(entry)
        for prop in player.get('props', []):
            category = prop['key']
            if category not in NUMERIC:
                continue
            n = counts[category]; n['eligible_forecasts'] += 1
            value = prop.get('adj')
            if not number(value):
                n['unavailable_forecasts'] += 1; continue
            n['available_forecasts'] += 1
            actual = scoring.stat_value(category, entry['stats']) if participation == 'played' else None
            effective_participation=participation
            adjudication=None
            if outcome_resolver is not None:
                actual,effective_participation,adjudication=outcome_resolver(variant,player,prop,entry)
            record = dict(game_id=player['game_id'], player_id=player['id'], category=category,
                          prediction=value, outcome=actual, participation=effective_participation,
                          line=prop.get('line'), line_from=prop.get('line_from'),
                          point_source=prop.get('source'), base_source=prop.get('forecast_base_source'),
                          reference_model=player.get('reference_model'), execution_model=variant.get('execution_model'),
                          outcome_adjudication=adjudication)
            details.append(record)
            if actual is None:
                n['unknown_numerical_outcomes'] += 1
            else:
                n['decided_numerical'] += 1; numerical[category].append(record)
            if prop.get('line_from') not in ('dk', 'sleeper') or not number(prop.get('line')):
                n['internal_or_missing_offer'] += 1; continue
            n['actual_offer_available'] += 1
            gap = value - prop['line']
            strict = 'over' if gap > 0 else 'under' if gap < 0 else None
            margin = scoring.CATEGORIES[category]['lean']
            policy = 'over' if gap > margin else 'under' if gap < -margin else None
            record.update(strict_direction=strict, margin_direction=policy)
            for label, direction in (('strict', strict), ('ordinary_margin', policy)):
                if direction is None:
                    n[label+'_abstentions'] += 1; record[label+'_grade']='abstain'; continue
                status = grade.result(direction, actual, prop['line']) if effective_participation == 'played' else ('dnp' if effective_participation == 'dnp' else 'unresolved')
                record[label+'_grade']=status
                side[category][label+'_'+direction].append(status)
                n[label+'_selected'] += 1
    products = {}
    for category, cover in counts.items():
        own = {}
        for label in ('strict', 'ordinary_margin'):
            overs = side[category][label+'_over']; unders = side[category][label+'_under']
            own[label] = dict(over=_tally(overs), under=_tally(unders), combined=_tally(overs+unders))
        products[category] = dict(coverage=dict(cover), numerical=metrics(numerical[category]), own_sides=own)
    return dict(schema_version=VERSION, alpha=alpha, control_version=control_version,
                lane='COUNTERFACTUAL_RETAINED_INPUT_REPLAY', grading_version=grade.GRADING_VERSION,
                availability=availability, categories=products, rows=details,
                probability_product=None, live_activation=False)


def paired_game_uncertainty(control_rows, candidate_rows, *, draws=BOOTSTRAP_DRAWS, seed=BOOTSTRAP_SEED):
    """Descriptive paired MAE difference candidate minus control, game clusters."""
    def keyed(rows):
        result={};duplicates=0
        for row in rows:
            if not number(row.get('outcome')):continue
            key=tuple(row[k] for k in ('game_id','player_id','category'))
            if key in result:
                require((result[key]['prediction'],result[key]['outcome']) == (row['prediction'],row['outcome']), 'CONFLICTING_NUMERICAL_TARGET_VIEWS')
                duplicates+=1
            else:result[key]=row
        return result,duplicates
    left,left_duplicates=keyed(control_rows);right,right_duplicates=keyed(candidate_rows)
    groups = defaultdict(list)
    for k in sorted(left.keys() & right.keys()):
        a, b = left[k], right[k]
        require(a['outcome'] == b['outcome'], 'PAIRED_OUTCOME_VERSION_MISMATCH')
        groups[k[0]].append(abs(b['prediction']-b['outcome'])-abs(a['prediction']-a['outcome']))
    diffs = [x for group in groups.values() for x in group]
    result = dict(paired_cases=len(diffs), games=len(groups), duplicate_offer_views_not_independent={'control':left_duplicates,'candidate':right_duplicates}, difference_candidate_minus_control=(statistics.mean(diffs) if diffs else None),
                  uncertainty='NOT_ESTIMABLE_FEWER_THAN_TWO_GAME_CLUSTERS', lower=None, upper=None,
                  bootstrap_draws=draws, seed=seed, historical='Descriptive exposed-history interval, not confirmation.')
    if len(groups) < 2:
        return result
    rng = random.Random(seed); keys = sorted(groups); samples = []
    for _ in range(draws):
        sample = [x for k in rng.choices(keys,k=len(keys)) for x in groups[k]]
        samples.append(statistics.mean(sample))
    samples.sort()
    result.update(uncertainty='PAIRED_GAME_CLUSTER_PERCENTILE_95', lower=samples[int(.025*(draws-1))], upper=samples[int(.975*(draws-1))])
    return result


def paired_policy_uncertainty(control_rows, candidate_rows, *, product='strict', draws=BOOTSTRAP_DRAWS, seed=BOOTSTRAP_SEED):
    require(product in ('strict','ordinary_margin'), 'FROZEN_DIRECTION_PRODUCT_REQUIRED')
    def keyed(rows):
        result={}
        for row in rows:
            if row.get('line_from') not in ('dk','sleeper') or not number(row.get('line')):
                continue
            key=tuple(row[k] for k in ('game_id','player_id','category','line_from','line'))
            require(key not in result, 'DUPLICATE_PAIRED_OFFER')
            result[key]=row
        return result
    left,right=keyed(control_rows),keyed(candidate_rows)
    groups=defaultdict(list); disagreements=control_only=candidate_only=0
    for key in sorted(left.keys() & right.keys()):
        a,b=left[key],right[key]; av,bv=a.get(product+'_grade'),b.get(product+'_grade')
        if av not in ('hit','miss') or bv not in ('hit','miss'):
            continue
        require(a.get('outcome') == b.get('outcome'), 'PAIRED_OUTCOME_VERSION_MISMATCH')
        da=a.get('strict_direction' if product=='strict' else 'margin_direction')
        db=b.get('strict_direction' if product=='strict' else 'margin_direction')
        disagreements += da != db
        control_only += av=='hit' and bv=='miss'; candidate_only += av=='miss' and bv=='hit'
        groups[key[0]].append(int(bv=='hit')-int(av=='hit'))
    values=[x for rows in groups.values()for x in rows]
    result=dict(product=product,paired_decided=len(values),games=len(groups),side_disagreements=disagreements,
                control_only_correct=control_only,candidate_only_correct=candidate_only,
                accuracy_difference_candidate_minus_control=statistics.mean(values) if values else None,
                lower=None,upper=None,uncertainty='NOT_ESTIMABLE_FEWER_THAN_TWO_GAME_CLUSTERS',
                bootstrap_draws=draws,seed=seed,scope='Same actual offered cases, both procedures decided; own-system coverage remains separate.')
    if len(groups)>=2:
        rng=random.Random(seed);keys=sorted(groups);samples=[]
        for _ in range(draws):
            x=[v for key in rng.choices(keys,k=len(keys))for v in groups[key]]
            samples.append(statistics.mean(x))
        samples.sort();result.update(lower=samples[int(.025*(draws-1))],upper=samples[int(.975*(draws-1))],uncertainty='PAIRED_GAME_CLUSTER_PERCENTILE_95_DESCRIPTIVE')
    return result


def replay_counterfactual_boards(batches, *, method_id, website_source_sha):
    """Run the actual selector on caller-qualified candidate boards in sequence.

    No production selection is imported as challenger history. Raw selector
    source markers refer to this supplied board only; the outer method/lane
    identifies the counterfactual and must be retained in any report.
    """
    import weekly_adaptive_overlay as overlay
    import weekly_selected_rankings as rankings
    require(type(method_id) is str and method_id, 'EXACT_COUNTERFACTUAL_METHOD_REQUIRED')
    require(batches and all(x.get('complete_board') is True for x in batches), 'COMPLETE_RETAINED_BATCHES_REQUIRED')
    previous = receipt = previous_board = None
    out = []
    last = None
    for batch in batches:
        now = batch['decision_at']; instant = clock(now)
        require(last is None or instant > last, 'CHRONOLOGICAL_BATCH_ORDER_REQUIRED'); last = instant
        board = deepcopy(batch['board'])
        started = {g['id'] for g in board['games'] if g.get('state') != 'pre' or clock(g['kickoff']) <= instant}
        if previous is None:
            require(not started, 'MISSING_EARLIER_STARTED_GAME_SLOTS')
        if previous_board is not None:
            old = {p['id']:p for p in previous_board['players'] if p['game_id'] in started}
            present = {p['id'] for p in board['players']}
            require(set(old) <= present, 'STARTED_PLAYER_MISSING_FROM_COMPLETE_BATCH')
            board['players'] = [deepcopy(old[p['id']]) if p['id'] in old else p for p in board['players']]
        board_hash = overlay.digest(board)
        doc = overlay.prepare_overlay(board, board_hash, [], {}, website_source_sha=website_source_sha, prepared_at=now)
        result = rankings.prepare(board, board_hash, doc, overlay.digest(doc), now=now, website_source_sha=website_source_sha,
                                  previous=previous, previous_receipt=receipt)
        out.append(dict(decision_at=now, counterfactual_method=method_id, lane='COUNTERFACTUAL_POLICY_REPLAY',
                        input_board_sha256=digest(batch['board']), variant_board_sha256=board_hash,
                        ranking=result, raw_ranker_result_sha256=overlay.digest(result),
                        available_forecasts=sum(number(p.get('adj')) for player in board['players'] for p in player.get('props', [])),
                        selector_policy_sha256=result['policy_sha256'], source_tier=batch.get('source_tier','UNSPECIFIED_NOT_AUTHENTICATED'),
                        attribution='Raw CURRENT_BASELINE/R0_FALLBACK markers describe the supplied counterfactual board; they do not assert original website issuance. Retain counterfactual_method.' ))
        previous=result; receipt={'sha256':overlay.digest(result),'published_at':now}; previous_board=board
    return out


def replay_strength_batches(batches, *, alpha, website_source_sha):
    """Each frozen alpha owns its prior simulated picks and occupied slots."""
    converted=[]
    for batch in batches:
        board, available = strength_board(batch['board'], alpha)
        converted.append(dict(batch, board=board))
    return replay_counterfactual_boards(converted, method_id=VERSION+f'::alpha={alpha}', website_source_sha=website_source_sha)


def first_six(ranking, *, side):
    require(side in ('over','under'), 'EXPLICIT_FIRST_SIX_SIDE_REQUIRED')
    rows = deepcopy(ranking['picks'][side][:6])
    return dict(side=side, ordered_legs=rows, selected=len(rows), status='FROZEN_SIX' if len(rows)==6 else 'INSUFFICIENT_PICKS_NO_TICKET',
                no_later_replacement=True, selected_at=ranking['prepared_at'])


def read_workbook(path):
    """Read supplied reference values, without executing Excel formula caches."""
    raw = Path(path).read_bytes(); ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    require(len(raw) <= 2 << 20, 'WORKBOOK_SIZE_CAP')
    with ZipFile(path) as archive:
        require(sum(x.file_size for x in archive.infolist()) <= 32 << 20, 'WORKBOOK_DECODED_CAP')
        strings = [''.join(x.itertext()) for x in ET.fromstring(archive.read('xl/sharedStrings.xml'))] if 'xl/sharedStrings.xml' in archive.namelist() else []
        def sheet(name):
            rows=[]
            for r in ET.fromstring(archive.read(name)).findall('s:sheetData/s:row',ns):
                values={}
                for cell in r.findall('s:c',ns):
                    value=cell.find('s:v',ns);value=value.text if value is not None else None
                    if cell.attrib.get('t')=='s' and value is not None:value=strings[int(value)]
                    elif cell.attrib.get('t')=='inlineStr':value=''.join(cell.find('s:is',ns).itertext())
                    if value is not None:values[cell.attrib['r'].rstrip('0123456789')]=value
                values['_row']=int(r.attrib['r']);rows.append(values)
            return rows
        props=[r for r in sheet('xl/worksheets/sheet2.xml') if r.get('D')=='Interceptions']
        sensitivity=[r for r in sheet('xl/worksheets/sheet4.xml') if 10<=r['_row']<=53]
    by_identity={(r['B'],r['A']):r for r in props}
    for row in sensitivity:
        prop=by_identity.get((row['A'],row['B']));require(prop is not None,'WORKBOOK_PROP_IDENTITY')
        row.update(player_id=prop['F'], base_source=prop['H'], base=float(prop['M']))
    return dict(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),expected_fixture=hashlib.sha256(raw).hexdigest()==WORKBOOK_SHA,
                sensitivity_rows=sensitivity,all_prop_INT_rows=props)


def git_body(root, ref, path):
    require(type(ref) is str and len(ref)==40 and all(c in '0123456789abcdef' for c in ref),'IMMUTABLE_SOURCE_COMMIT_REQUIRED')
    return subprocess.check_output(['git','-C',str(root),'show',ref+':'+path])


def retained_proxy_inputs(root, ref, host_proof, observations):
    """Bind actual retained bodies at a proven later pregame persistence fence.

    This does not authenticate the original provider quote or original factor
    cohort. The later counterfactual decision clock must be separately stated.
    """
    import history_admission_v1 as admission
    require(host_proof.get('published_head')==ref and host_proof.get('run_conclusion')=='success', 'EXACT_HOSTED_INPUT_PROOF_REQUIRED')
    index_path='output/data/verified-int-v1/index-v2.json'
    index_raw=git_body(root,ref,index_path)
    require(hashlib.sha256(index_raw).hexdigest()==admission.INDEX_SHA256, 'EXACT_VALIDATED_INT_INDEX_REQUIRED')
    index=json.loads(index_raw)
    refs=list(index['identity_sources'].values())+list(index['game_sources'].values())
    source_bodies=[]
    for source in refs:
        path=index_path.rsplit('/',1)[0]+'/'+source['path']
        body=git_body(root,ref,path)
        require(hashlib.sha256(body).hexdigest()==source['gzip_SHA256'], 'RETAINED_SUPPLEMENT_BODY_IDENTITY')
        source_bodies.append(dict(path=path,bytes=len(body),sha256=hashlib.sha256(body).hexdigest()))
    board_raw=git_body(root,ref,'output/data/week.json'); board=json.loads(board_raw)
    native={}; caches=[]
    for week in range(1,board['week']):
        path=f"data/cache/stat-keys-presence-strict-v3/stats_{board['season']}_{week:02d}.json"
        raw=git_body(root,ref,path);native[(board['season'],week)]=json.loads(raw)
        caches.append(dict(path=path,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
    available=max((host_proof['publication_fence_at'],host_proof['run_completed_at']),key=clock)
    bound=deepcopy(observations)
    for observation in bound:
        require(observation['index_sha256']==admission.INDEX_SHA256, 'VALIDATED_OBSERVATION_INDEX_IDENTITY')
        source=observation['source_body']
        require(any(x['path']==source['path'] and x['sha256']==source['gzip_sha256'] for x in source_bodies), 'OBSERVATION_BODY_BINDING')
        observation.update(available_at=available,
            availability_basis='EXACT_BODY_IN_HOSTED_RETAINED_DATAHEAD_BEFORE_SEPARATE_COUNTERFACTUAL_DECISION',
            evidence_tier='COUNTERFACTUAL_SOURCE_VINTAGE_DIAGNOSTIC')
        observation['observation_id']=admission.digest({k:v for k,v in observation.items() if k!='observation_id'})
    return board,native,bound,dict(source_commit=ref, board_path='output/data/week.json',
        board_sha256=hashlib.sha256(board_raw).hexdigest(),board_bytes=len(board_raw),
        original_generated_at=board['generated_at'],source_available_by=available,
        source_availability_scope='Exact persisted bytes at later hosted fence, not original board generation/quote clocks.',
        native_caches=caches,index_sha256=admission.INDEX_SHA256,source_bodies=source_bodies,
        host_proof_sha256=digest(host_proof),observations_sha256=digest(bound))


def reopen_bound_factor(root, binding, player_id, category):
    """Reopen a frozen proxy-control explanation from exact retained inputs."""
    import history_admission_v1 as admission
    proof_path=Path(root)/binding['host_proof_path']
    proof=json.loads(proof_path.read_bytes())
    require(digest(proof)==binding['inputs']['host_proof_sha256'], 'HOST_PROOF_BINDING_CHANGED')
    obs_path=Path(root)/binding['supplement_bindings']['path']
    body=obs_path.read_bytes()
    require(hashlib.sha256(body).hexdigest()==binding['supplement_bindings']['sha256'], 'SUPPLEMENT_BINDING_CHANGED')
    observed=json.loads(body)['observations']
    board,native,observations,inputs=retained_proxy_inputs(root,binding['inputs']['source_commit'],proof,observed)
    require(inputs==binding['inputs'], 'CONTROL_INPUT_BINDING_CHANGED')
    derived,audit=admission.reconcile_history(native,observations,forecast_season=board['season'],forecast_week=board['week'],
        cutoff=binding['decision_at'],zero_only=True,diagnostic=True,allow_new_rows=False)
    player=next(p for p in board['players'] if p['id']==player_id)
    values=[]
    weeks={w:rows for (s,w),rows in derived.items()}
    for week in sorted(weeks):
        entry=weeks[week].get(player_id)
        if entry is not None and admission.played(entry):
            value=scoring.stat_value(category,entry['stats'])
            if value is not None:values.append(round(value,2))
    average=statistics.mean(values) if values else None
    positions={p['id']:p['pos'] for p in board['players'] if p.get('pos') in scoring.POSITION_CATEGORIES}
    mx=Matchups(weeks,positions,membership_mode='legacy_current_roster',history_version=binding['control_version'],
        cutoff=binding['decision_at'],season=board['season'],input_binding=binding['inputs'])
    trace=mx.factor_trace(player['opp'],player['pos'],category,average)
    return dict(player_id=player_id,category=category,target_known_values=values,trace=trace,
                trace_sha256=digest(trace),shared_observations=dict(mx.observations),
                membership_exclusions_sha256=digest(mx.membership_exclusions))


def reproduce_zero_sensitivity(root, workbook, *, ref=SOURCE_PIN):
    """Reconstruct the exact 44-row fixed-roster zero-only question.

    This intentionally preserves the workbook's board-roster proxy and cache
    vintage. A separate live membership correction cannot be credited to zeros.
    """
    import history_admission_v1 as admission
    board_raw=git_body(root,ref,'output/data/week.json');board=json.loads(board_raw)
    require((board['season'],board['week'])==(2026,12),'DECLARED_W12_FIXTURE_REQUIRED')
    native={}; sources=[]
    for week in range(1,12):
        path=f'data/cache/stat-keys-presence-strict-v3/stats_2026_{week:02d}.json'
        body=git_body(root,ref,path);native[(2026,week)]=json.loads(body)
        sources.append(dict(path=path,bytes=len(body),sha256=hashlib.sha256(body).hexdigest()))
    positions={p['id']:p['pos'] for p in board['players'] if p.get('pos') in scoring.POSITION_CATEGORIES}
    observations,validation=admission.load_retained_int_observations()
    diagnostic=admission.source_observation_diagnostic(observations)
    cutoff=board['generated_at']
    repaired,audit=admission.reconcile_history(native,diagnostic,forecast_season=2026,forecast_week=12,
                                               cutoff=cutoff,zero_only=True,diagnostic=True,allow_new_rows=False)
    before_weeks={w:rows for (s,w),rows in native.items()};after_weeks={w:rows for (s,w),rows in repaired.items()}
    # Explicit fixed-cohort mode is part of the repaired Matchups API; its
    # arithmetic is the unchanged production formula.
    try:
        before=Matchups(before_weeks,positions,membership_mode='legacy_current_roster')
        after=Matchups(after_weeks,positions,membership_mode='legacy_current_roster')
    except TypeError as exc:
        raise ValueError('FIXED_COHORT_MATCHUPS_API_NOT_READY') from exc
    players={p['id']:p for p in board['players']};fixture=read_workbook(workbook);rows=[]
    shared_exclusions = {'records':before.membership_exclusions, 'sha256':digest(before.membership_exclusions)}
    require(before.membership_exclusions == after.membership_exclusions, 'ZERO_ONLY_MEMBERSHIP_CHANGED')
    def compact_trace(trace):
        result=deepcopy(trace); result.pop('membership_exclusions',None)
        result['membership_exclusions_sha256']=shared_exclusions['sha256']
        return result
    def history_values(weeks,pid):
        values=[];eligible=0
        for week in sorted(weeks):
            entry=weeks[week].get(pid)
            if entry is None or not admission.played(entry):continue
            eligible+=1;v=scoring.stat_value('pass_int',entry['stats'])
            if v is not None:values.append(round(v,2))
        return eligible,values
    for stored in fixture['sensitivity_rows']:
        pid=stored['player_id'];p=players[pid];opp=stored['B'];role=p['pos']
        old_eligible,old_values=history_values(before_weeks,pid);new_eligible,new_values=history_values(after_weeks,pid)
        old_avg=statistics.mean(old_values) if old_values else None;new_avg=statistics.mean(new_values) if new_values else None
        old=before.factor(opp,role,'pass_int',old_avg);new=after.factor(opp,role,'pass_int',new_avg)
        expected_old=(float(stored['J']),int(stored['M']));expected_new=(float(stored['K']),int(stored['N']))
        rows.append(dict(player_id=pid,name=stored['A'],opponent=opp,base_source=stored['base_source'],
            eligible_before=old_eligible,eligible_after=new_eligible,known_before=len(old_values),known_after=len(new_values),
            unknown_after=new_eligible-len(new_values),target_mean_before=old_avg,target_mean_after=new_avg,
            factor_before=old[0],factor_after=new[0],n_before=old[1],n_after=new[1],
            changed=old[0]!=new[0],stored_before=list(expected_old),stored_after=list(expected_new),
            stored_before_reproduced=old==expected_old,stored_after_reproduced=new==expected_new,
            old_trace=compact_trace(before.factor_trace(opp,role,'pass_int',old_avg)),new_trace=compact_trace(after.factor_trace(opp,role,'pass_int',new_avg))))
    group=defaultdict(Counter)
    for row in rows:group[row['base_source']]['changed' if row['changed'] else 'unchanged']+=1
    return dict(schema_version=VERSION+'-zero-sensitivity',source_commit=ref,workbook={k:v for k,v in fixture.items() if k not in ('sensitivity_rows','all_prop_INT_rows')},
        board_sha256=hashlib.sha256(board_raw).hexdigest(),native_source_files=sources,source_validation=validation,
        diagnostic_availability='ASSUMED_RECORDED_SOURCE_OBSERVATION_NOT_AUTHENTICATED_ORIGINAL_INPUT_VINTAGE',
        population='Published W12 board roster held fixed; no historical membership expansion.',
        counts=dict(rows=len(rows),factor_changes=sum(x['changed'] for x in rows),source_groups={k:dict(v)for k,v in group.items()},
                    stored_before_reproduced=sum(x['stored_before_reproduced'] for x in rows),stored_after_reproduced=sum(x['stored_after_reproduced'] for x in rows)),
        history_admission=audit,shared_membership_exclusions=shared_exclusions,rows=rows,new_fits=0,new_issued_forecasts=0,new_accuracy_claim=False,
        caveat='Sensitivity only; a changed factor is not an accuracy gain or a changed recommendation count.')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('sensitivity');p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--workbook',type=Path,required=True);p.add_argument('--ref',default=SOURCE_PIN);p.add_argument('--out',type=Path,required=True)
    p=sub.add_parser('variants');p.add_argument('--board',type=Path,required=True);p.add_argument('--control-version',required=True);p.add_argument('--out',type=Path,required=True)
    p=sub.add_parser('reopen-factor');p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--binding',type=Path,required=True);p.add_argument('--player-id',required=True);p.add_argument('--category',required=True);p.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    if args.command=='sensitivity':
        result=reproduce_zero_sensitivity(args.root,args.workbook,ref=args.ref)
    elif args.command=='reopen-factor':
        result=reopen_bound_factor(args.root,json.loads(args.binding.read_bytes()),args.player_id,args.category)
    else:
        board=json.loads(args.board.read_bytes());result=dict(schema_version=VERSION,control_version=args.control_version,
            source_board_sha256=hashlib.sha256(args.board.read_bytes()).hexdigest(),arms={str(a):dict(board=strength_board(board,a)[0],availability=strength_board(board,a)[1])for a in ALPHAS},live_activation=False)
    print(json.dumps(write_new(args.out,result),sort_keys=True))


if __name__=='__main__':
    main()
