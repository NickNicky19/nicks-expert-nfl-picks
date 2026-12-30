"""Reopen v3 evidence for optional, board-specific display. Never modifies forecasts."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'pull'))
import history_admission_v1 as admission


def require(ok):
    if not ok:
        raise ValueError('HISTORY_DISPLAY_EVIDENCE_MISMATCH')


def supplemental(manifest, originals):
    sources = {v["observation_id"]: v for v in originals}
    seen = set()
    records = []
    for row in manifest['admission']['records']:
        if row['state'] != 'SUPPLEMENTAL_KNOWN':
            continue
        s = sources[row['observation_id']]
        require(s == row['source'] and s['completed'] and s['value'] == 0)
        require(s['statistic'] == 'pass_int' and s['season'] == manifest['forecast_season'])
        require(0 < s['week'] < manifest['forecast_week'] and
                admission.clock(s['available_at']) <= admission.clock(manifest['cutoff']))
        require(row['identity'] == [s['season'], s['week'], s['event_id'], s['player_id'], 'pass_int'])
        key = s['player_id'], s['week']
        require(key not in seen)
        seen.add(key)
        records.append([*key, s['team'], s['opponent'], s['event_id'], s['observation_id'],
                        s['participation_evidence']['value']])
    return records


def match(player, prop, board, targets, traces):
    key = prop['factor_binding_sha256']
    row = targets[key]
    require(admission.digest(row) == key)
    history = prop['values']
    avg = statistics.mean(x['v'] for x in history) if history else None
    trace = traces[row['factor_trace_sha256']]
    require(row['player_id'] == player['id'] and row['season'] == board['season'] and
            row['known_history'] == history and row['target_average'] == avg and len(history) == prop['n'])
    require(row['category'] == trace['category'] == prop['key'] and
            trace['target_average'] == avg and row['position'] == trace['position'] == player['pos'] and
            row['opponent'] == trace['opponent'] == player['opp'] and
            trace['factor'] == prop['mf'] and trace['player_game_n'] == prop['mf_n'])
    require(len({v['w'] for v in history}) == len(history))
    require(all(v['s'] == board['season'] and 0 < v['w'] < board['week'] for v in history))
    return [key, trace['distinct_game_count']]


def make(root):
    raw = (root/'output/data/week.json').read_bytes()
    board = json.loads(raw)
    meta = board['history_admission']
    _, m = admission.reopen_feature_inputs(root, meta['feature_input'])
    require((m['forecast_season'], m['forecast_week'], m['cutoff']) ==
            (board['season'], board['week'], meta['forecast_cutoff_utc']))
    sources, _ = admission.load_retained_int_observations()
    links = supplemental(m, sources)
    require(len(links) == meta['admission_states'].get('SUPPLEMENTAL_KNOWN', 0))
    ref = meta['factor_bundle']
    packed = admission._reopen_bound(root, ref, maximum=16 << 20, error='TRACE_BINDING')
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as f:
        buf = f.read((128 << 20)+1)
    require(len(buf) == ref['raw_bytes'] <= 128 << 20 and hashlib.sha256(buf).hexdigest() == ref['raw_sha256'])
    bundle = json.loads(buf)
    require(bundle['input_binding'] == meta['feature_input'] and bundle['cutoff'] == m['cutoff'])
    traces = {admission.digest(row): row for row in bundle['records']}
    factors = [match(p, q, board, bundle['target_bindings'], traces)
               for p in board['players'] for q in p['props'] if q.get('factor_binding_sha256')]
    return dict(schema=1, board=hashlib.sha256(raw).hexdigest(), feature=meta['feature_input']['sha256'],
                bundle=ref['sha256'], cutoff=m['cutoff'], supplements=links, factors=factors)


if __name__ == '__main__':
    doc = make(ROOT)
    data = json.dumps(doc, separators=(',', ':'), allow_nan=False).encode()
    require(len(data) <= 512 << 10)
    path = ROOT/'output/data/history-links-v1.json'
    tmp = path.with_suffix('.tmp')
    with tmp.open('xb') as f:
        f.write(data)
    tmp.replace(path)
    print('Verified history links', doc['board'], len(doc['factors']), len(doc['supplements']))
