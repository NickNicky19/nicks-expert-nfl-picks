"""Fail-closed structural checks and append-only, pregame baseline capture.

No network calls, no price fabrication, no forecasting changes. Live receipts prove
local observation before the recorded kickoff, NOT verified publication/execution.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATHS = ("pull/build.py", "pull/matchup.py", "pull/scoring.py", "pull/books.py", "pull/gamemodel.py", "pull/sources.py", "pull/news.py")
BASELINE_BLOBS = {
    "pull/build.py": "e691985174387ed0dc6ecdda1f35b55c1012499c",
    "pull/matchup.py": "3753d8e252513785dd1b9cf573f7d2616462945e",
    "pull/scoring.py": "0c532e695e7abefc2203f95344218ffc07bb4c0f",
    "pull/books.py": "406c24755aa9823311c01e3116662845854cf393",
    "pull/gamemodel.py": "9c94d3889402c702e6a7ad1d239ea8f4d22b2cdf",
    "pull/sources.py": "99b9029acf9a046a590589f001d99b242cc5576f",
    "pull/news.py": "b29edaa0cfe1df29c3ee4741d63225ab43fa8249",
}
SCHEMA_VERSION = "baseline-capture-v1"
MAX_BUILD_AGE_MINUTES = 120  # Operational freshness guard, NOT a quote-age guarantee.


class IntegrityError(ValueError):
    pass


def utc(value: str | datetime) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise IntegrityError("An explicit timezone is required")
    return value.astimezone(timezone.utc)


def stamp(value: datetime) -> str:
    return utc(value).isoformat(timespec="seconds").replace("+00:00", "Z")


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _pairs(items):
    out = {}
    for key, value in items:
        if key in out:
            raise IntegrityError(f"Duplicate JSON key: {key}")
        out[key] = value
    return out


def load_json(path: Path):
    def invalid(value):
        raise IntegrityError(f"Non-finite JSON value: {value}")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_pairs, parse_constant=invalid)


def finite(value, label, optional=True):
    if value is None and optional:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise IntegrityError(f"{label} is not a finite number")


def engine_hashes(root: Path) -> dict[str, str]:
    # Missing source files are a hard error in real runs. Tests may pass explicit hashes.
    hashes = {}
    for name in ENGINE_PATHS:
        content = (root / name).read_bytes()
        git_blob = hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()
        if git_blob != BASELINE_BLOBS[name]:
            raise IntegrityError(f"Original engine changed: {name}. Version the model explicitly before capture.")
        hashes[name] = hashlib.sha256(content).hexdigest()
    return hashes


def validate(data: dict, meta: dict, observed_at: datetime, max_age_minutes=MAX_BUILD_AGE_MINUTES) -> dict:
    observed_at = utc(observed_at)
    generated = utc(data["generated_at"])
    if generated > observed_at:
        raise IntegrityError("Build timestamp is in the future")
    finite(max_age_minutes, "max_age_minutes", False)
    if max_age_minutes <= 0:
        raise IntegrityError("Freshness window must be positive")
    age = (observed_at - generated).total_seconds() / 60
    if age > max_age_minutes:
        raise IntegrityError("Build is too old for new capture/publication")
    for key in ("season", "week", "generated_at"):
        if data.get(key) != meta.get(key):
            raise IntegrityError(f"week.json / meta.json mismatch: {key}")
    for key, lo, hi in (("season", 2000, 2200), ("week", 1, 18)):
        if type(data.get(key)) is not int or not lo <= data[key] <= hi:
            raise IntegrityError(f"Invalid {key}")
    games = {}
    for g in data["games"]:
        if not isinstance(g.get("id"), str) or not g["id"] or g["id"] in games:
            raise IntegrityError("Missing or duplicate game ID")
        if g.get("state") not in ("pre", "in", "post"):
            raise IntegrityError("Unknown game state")
        utc(g["kickoff"])
        games[g["id"]] = g
    players, real, estimates, prop_count = {}, 0, 0, 0
    for p in data["players"]:
        pid, gid = p.get("id"), p.get("game_id")
        if not isinstance(pid, str) or not pid or pid in players:
            raise IntegrityError("Missing or duplicate player ID")
        if gid not in games or p.get("team") not in (games[gid]["home"], games[gid]["away"]):
            raise IntegrityError("Player/game/team mismatch")
        props = {}
        for prop in p.get("props", []):
            key = prop.get("key")
            if key not in data["categories"] or key in props:
                raise IntegrityError("Unknown or duplicate prop category")
            for number in ("proj", "adj", "line", "mf", "score", "td_chance"):
                finite(prop.get(number), f"{pid}/{key}/{number}")
            if prop.get("td_chance") is not None and not 0 <= prop["td_chance"] <= 1:
                raise IntegrityError("Invalid TD probability")
            side = prop.get("lean")
            if side not in (None, "over", "under"):
                raise IntegrityError("Unknown lean direction")
            for value in prop.get("values", []):
                if value["s"] != data["season"] or value["w"] >= data["week"]:
                    raise IntegrityError("Prop history includes current/future week or another season")
                finite(value["v"], "historical stat", False)
            if prop.get("line_from") in ("dk", "sleeper"):
                finite(prop.get("line"), "real line", False)
                real += 1
                if side and prop.get("adj") is not None:
                    gap = prop["adj"] - prop["line"]
                    if gap == 0 or (side == "over") != (gap > 0):
                        raise IntegrityError("Lean contradicts adjusted projection")
            else:
                estimates += 1
            props[key] = prop
            prop_count += 1
        players[pid] = (p, props)
    seen = set()
    for side, picks in data["picks"].items():
        if side not in ("over", "under"):
            raise IntegrityError("Unknown pick list")
        for pick in picks:
            identity = (pick.get("player_id"), pick.get("key"), side)
            if identity in seen:
                raise IntegrityError("Duplicate selection")
            seen.add(identity)
            if pick.get("direction") != side or pick.get("player_id") not in players:
                raise IntegrityError("Invalid pick direction/player")
            p, props = players[pick["player_id"]]
            if pick.get("game_id") != p["game_id"] or pick.get("key") not in props or p.get("late"):
                raise IntegrityError("Pick has invalid game/category or was first seen after kickoff")
            if pick.get("line_from") not in ("dk", "sleeper"):
                raise IntegrityError("A selected pick requires a real line")
            for number in ("line", "adj"):
                finite(pick.get(number), "pick " + number, False)
            gap = pick["adj"] - pick["line"]
            if gap == 0 or (side == "over") != (gap > 0):
                raise IntegrityError("Selection contradicts its saved adjusted projection")
    if players and not games:
        raise IntegrityError("Players present without games")
    return {"schema_version": SCHEMA_VERSION, "status": "STRUCTURAL_CHECKS_PASSED",
            "checked_at": stamp(observed_at), "generated_at": data["generated_at"],
            "build_age_minutes": round(age, 2), "max_build_age_minutes": max_age_minutes,
            "players": len(players), "props": prop_count, "real_line_props": real,
            "reference_only_props": estimates, "source_timestamps_verified": False,
            "quote_freshness": "UNKNOWN", "probability_calibration": "NOT_ESTABLISHED",
            "profitability": "NOT_ESTABLISHED"}


def make_payload(data: dict, observed_at: datetime, hashes: dict, mode: str) -> dict:
    if mode not in ("live", "replay"):
        raise IntegrityError("mode must be live or replay")
    games = {g["id"]: g for g in data["games"]}
    selected = {(p["player_id"], p["key"], side) for side, rows in data["picks"].items() for p in rows}
    rows = []
    skipped = set()
    for player in data["players"]:
        game = games[player["game_id"]]
        if game["state"] != "pre" or utc(game["kickoff"]) <= observed_at or player.get("late"):
            skipped.add(game["id"])
            continue
        for prop in player.get("props", []):
            if prop.get("proj") is None and prop.get("adj") is None:
                continue
            row = {"season": data["season"], "week": data["week"], "game_id": game["id"],
                   "kickoff": game["kickoff"], "player_id": player["id"], "name": player["name"],
                   "team": player["team"], "position": player["pos"], "category": prop["key"],
                   "raw_projection": prop.get("proj"), "adjusted_projection": prop.get("adj"),
                   "line": prop.get("line"), "line_from": prop.get("line_from", "ours"),
                   "lean": prop.get("lean"), "matchup_factor": prop.get("mf"),
                   "injury_at_capture": player.get("injury"),
                   "top_over": (player["id"], prop["key"], "over") in selected,
                   "top_under": (player["id"], prop["key"], "under") in selected,
                   "probability": None, "expected_value": None, "price": None,
                   "settlement_status": "NOT_VERIFIED",
                   "source_timestamps_verified": False}
            # Preserve known multipliers as observations, not as verified straight-bet prices.
            if prop.get("sleeper"):
                row["sleeper_observation"] = prop["sleeper"]
            rows.append(row)
    rows.sort(key=lambda r: (r["game_id"], r["player_id"], r["category"]))
    return {"schema_version": SCHEMA_VERSION, "mode": mode,
            "evidence_label": "LOCAL_PRE_GAME_CAPTURE_PUBLICATION_NOT_VERIFIED" if mode == "live" else "REPLAY_TEST_NOT_PROSPECTIVE",
            "captured_at": stamp(observed_at), "forecast_generated_at": data["generated_at"],
            "input_sha256": digest(data), "engine_sha256": digest(hashes), "engine_files": hashes,
            "code_commit": os.environ.get("GITHUB_SHA"),
            "model": "original_sleeper_matchup_baseline", "rows": rows,
            "excluded_started_or_late_games": sorted(skipped)}


def immutable_write(path: Path, payload: dict) -> bool:
    """Atomic create-only publication. Returns False for an identical existing receipt."""
    envelope = {"payload_sha256": digest(payload), "payload": payload}
    compressed = gzip.compress(canonical(envelope), mtime=0)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise IntegrityError("Refusing symlink receipt")
    if path.exists():
        existing = json.loads(gzip.decompress(path.read_bytes()))
        if existing.get("payload_sha256") != digest(existing.get("payload")):
            raise IntegrityError("Existing receipt checksum mismatch")
        # The first capture timestamp wins; never rewrite it on retry.
        old, new = dict(existing["payload"]), dict(payload)
        for key in ("captured_at", "rows", "excluded_started_or_late_games", "code_commit"):
            old.pop(key, None)
            new.pop(key, None)
        if old != new:
            raise IntegrityError("Receipt identity conflict")
        return False
    fd, temp = tempfile.mkstemp(prefix=".capture-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(compressed)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temp, path)  # atomic create; never replace a pre-existing receipt
        except FileExistsError:
            return immutable_write(path, payload)
    finally:
        Path(temp).unlink(missing_ok=True)
    return True


def capture(data: dict, meta: dict, root: Path, observed_at: datetime, hashes: dict, mode="replay", max_age_minutes=MAX_BUILD_AGE_MINUTES):
    observed_at = utc(observed_at)
    health = validate(data, meta, observed_at, max_age_minutes)
    payload = make_payload(data, observed_at, hashes, mode)
    identity = digest({"data": digest(data), "engine": digest(hashes), "mode": mode})
    lane = "forward" if mode == "live" else "replay"
    path = root / "data" / lane / str(data["season"]) / f"w{data['week']:02d}" / (identity + ".json.gz")
    created = immutable_write(path, payload)
    stored = json.loads(gzip.decompress(path.read_bytes()))["payload"]
    health.update(capture_mode=mode, capture_created=created, receipt=str(path.relative_to(root)),
                  first_captured_at=stored["captured_at"], capture_rows=len(stored["rows"]))
    return path, health


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".json-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(canonical(value))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def verified_history_payload(data, payload, root):
    """Bind the v3 feature/audit bodies without changing older capture schemas."""
    import copy
    import re
    import classic_model_v3 as profile
    history = data.get("history_admission")
    if (not isinstance(history, dict) or history.get("schema_version") != profile.HISTORY_VIEW
            or history.get("view_version") != profile.HISTORY_VIEW + "-event-membership"
            or history.get("source_index_sha256") != profile.SOURCE_INDEX_SHA256):
        raise IntegrityError("VERIFIED_HISTORY_BOARD_BINDING")
    if utc(history["forecast_cutoff_utc"]) > utc(data["generated_at"]):
        raise IntegrityError("VERIFIED_HISTORY_FUTURE_CUTOFF")
    root = Path(root).resolve()
    observed = {}
    documents = {}
    total = 0
    def reopen(reference, *, source_context=None):
        nonlocal total
        if not isinstance(reference, dict):
            raise IntegrityError("VERIFIED_HISTORY_ASSET_REFERENCE")
        name, expected, size = (reference.get(k) for k in ("path", "sha256", "bytes"))
        extra = set()
        native = reference.get('kind') == 'EXACT_PRE_REFRESH_NATIVE_CACHE_BYTES'
        if native or source_context is not None:
            if not native or not isinstance(source_context, dict):
                raise IntegrityError('VERIFIED_HISTORY_NATIVE_CACHE_REFERENCE')
            season, week = source_context.get('season'), source_context.get('week')
            if (source_context.get('adapter') != 'sleeper-week-stats-v1'
                    or type(season) is not int or not 2000 <= season <= 2200
                    or type(week) is not int or not 1 <= week <= 18
                    or reference.get('original_path') !=
                    f'data/cache/stat-keys-presence-strict-v3/stats_{season}_{week:02d}.json'):
                raise IntegrityError('VERIFIED_HISTORY_NATIVE_CACHE_REFERENCE')
            extra = {'kind', 'original_path'}
            if (not isinstance(reference.get('original_path'), str)
                    or re.fullmatch(r'data/cache/stat-keys-presence-strict-v3/stats_[0-9]{4}_[0-9]{2}\.json', reference['original_path']) is None
                    or not isinstance(name, str) or name.endswith('.gz')):
                raise IntegrityError('VERIFIED_HISTORY_NATIVE_CACHE_REFERENCE')
        if (not isinstance(name, str) or re.fullmatch(r"data/history-admission-v1/(inputs|runs)/[a-f0-9]{64}\.json(?:\.gz)?", name) is None
                or not isinstance(expected, str) or re.fullmatch(r"[a-f0-9]{64}", expected) is None
                or type(size) is not int or not 0 < size <= 32 << 20
                or name.rsplit('/', 1)[-1] != expected + ('.json.gz' if name.endswith('.gz') else '.json')
                or set(reference) != {'path', 'sha256', 'bytes'} | ({'raw_sha256', 'raw_bytes'} if name.endswith('.gz') else set()) | extra):
            raise IntegrityError("VERIFIED_HISTORY_ASSET_SCOPE")
        if name in observed:
            # Distinct week-specific provenance edges can end at the same
            # verified two-byte empty cache. Do not collapse any other conflict.
            prior = observed[name]
            if prior != reference and not (
                native and size == 2 and expected == hashlib.sha256(b'{}').hexdigest()
                and prior == dict(reference, original_path=prior.get('original_path'))
            ):
                raise IntegrityError("VERIFIED_HISTORY_ASSET_REFERENCE_CONFLICT")
            return
        observed[name] = copy.deepcopy(reference)
        path = root / name
        if not path.resolve().is_relative_to(root) or any(p.is_symlink() for p in [path, *path.parents]):
            raise IntegrityError("VERIFIED_HISTORY_ASSET_SCOPE")
        raw = path.read_bytes()
        total += len(raw)
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != expected or total > 128 << 20:
            raise IntegrityError("VERIFIED_HISTORY_ASSET_HASH")
        if name.endswith('.gz'):
            import io
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                decoded = stream.read((32 << 20) + 1)
            if (len(decoded) > 32 << 20 or len(decoded) != reference.get('raw_bytes')
                    or hashlib.sha256(decoded).hexdigest() != reference.get('raw_sha256')):
                raise IntegrityError("VERIFIED_HISTORY_ASSET_DECODED_HASH")
        else:
            decoded = raw
        document = json.loads(decoded, object_pairs_hook=_pairs,
                              parse_constant=lambda _: (_ for _ in ()).throw(IntegrityError('VERIFIED_HISTORY_NONFINITE')))
        documents[name] = document
        def nested(value):
            if isinstance(value, dict):
                if isinstance(value.get('path'), str) and value['path'].startswith('data/history-admission-v1/'):
                    reopen(value)
                else:
                    for field, item in value.items():
                        if field == 'previous_native_cache':
                            reopen(item, source_context=value)
                        else:
                            nested(item)
            elif isinstance(value, list):
                for item in value: nested(item)
        nested(document)
    for key in ('feature_input', 'factor_bundle'):
        reopen(history.get(key))
    factor_bundle = documents[history['factor_bundle']['path']]
    records, record_hashes, targets = (factor_bundle.get(k) for k in ('records','record_sha256','target_bindings'))
    if (factor_bundle.get('schema_version') != 'matchup-factor-bundle-v1'
            or factor_bundle.get('history_view_version') != history.get('view_version')
            or factor_bundle.get('input_binding') != history['feature_input']
            or factor_bundle.get('cutoff') != history['forecast_cutoff_utc']
            or not isinstance(records, list) or not isinstance(record_hashes, list)
            or record_hashes != [digest(record) for record in records] or not isinstance(targets, dict)
            or any(key != digest(binding) for key,binding in targets.items())):
        raise IntegrityError('VERIFIED_HISTORY_FACTOR_BUNDLE')
    traces = dict(zip(record_hashes, records))
    offers = {(player['id'], prop['key']):(player,prop) for player in data['players'] for prop in player.get('props', [])}
    for row in payload['rows']:
        player,prop = offers[(row['player_id'], row['category'])]
        if row['category'] == 'anytime_td':
            row['matchup_factor_applied'] = False
            continue
        if row['category'] not in {'pass_yd','pass_td','pass_cmp','pass_att','pass_int','rush_yd','rush_att','rec','rec_yd','rush_rec_yd','fpts'}:
            continue
        base, n, binding = prop.get('forecast_base'), prop.get('mf_n'), prop.get('factor_binding_sha256')
        finite(base, 'forecast_base', False)
        if (prop.get('forecast_base_source') not in {'provider_projection','qualified_history_average'}
                or type(n) is not int or n < 0 or not isinstance(binding, str)
                or re.fullmatch(r'[a-f0-9]{64}', binding) is None
                or prop.get('history_view_version') != history['view_version']):
            raise IntegrityError('VERIFIED_HISTORY_FACTOR_BINDING')
        target = targets.get(binding)
        trace = traces.get(target.get('factor_trace_sha256')) if isinstance(target, dict) else None
        if (target is None or trace is None or target.get('player_id') != row['player_id']
                or target.get('category') != row['category'] or target.get('season') != row['season']
                or target.get('position') != row['position'] or target.get('opponent') != player.get('opp')
                or trace.get('factor') != prop.get('mf') or trace.get('player_game_n') != n
                or round(base * prop['mf'], 2) != prop.get('adj')):
            raise IntegrityError('VERIFIED_HISTORY_POINT_FACTOR_PARITY')
        row.update(forecast_base=base, forecast_base_source=prop['forecast_base_source'],
                   matchup_player_games=n, history_view_version=prop['history_view_version'],
                   factor_binding_sha256=binding, matchup_factor_applied=True)
    payload['history_admission'] = copy.deepcopy(history)
    return payload


def capture_profile(data, meta, root, observed_at, *, model, mode="replay"):
    """Explicit production dispatcher; unknown/crossed profiles never fall back."""
    import classic_model_v1 as classic
    import classic_model_v2 as presence
    ORIGINAL_MODEL = classic.ORIGINAL_MODEL
    if model == ORIGINAL_MODEL:
        return capture(data, meta, root, observed_at, engine_hashes(root), mode=mode)
    profiles = {classic.MODEL: classic, presence.MODEL: presence}
    if model == "sleeper-matchup-classic-verified-history-v3":
        import classic_model_v3 as corrected_history
        profiles[corrected_history.MODEL] = corrected_history
    profile = profiles.get(model)
    if profile is None:
        raise IntegrityError("UNKNOWN_CAPTURE_PROFILE")
    MODEL, CAPTURE, contract = profile.MODEL, profile.CAPTURE, profile.contract
    current = contract(root)
    if data.get("execution_model") != current or meta.get("execution_model") != current:
        raise IntegrityError("CURRENT_BOARD_EXECUTION_BINDING")
    games={g['id']:g for g in data['games']}
    for player in data['players']:
        game=games[player['game_id']]
        if game['state']=='pre'and utc(game['kickoff'])>utc(observed_at)and player.get('reference_model')!=MODEL:
            raise IntegrityError('CURRENT_PLAYER_MODEL_BINDING')
    observed_at = utc(observed_at)
    health = validate(data, meta, observed_at)
    payload = make_payload(data, observed_at, current["engine_sha256"], mode)
    if model == "sleeper-matchup-classic-verified-history-v3":
        # Preserve the actual ordering of subsecond source/issue/capture clocks.
        # Legacy schemas keep their original second-resolution representation.
        payload['captured_at'] = observed_at.isoformat(timespec='microseconds').replace('+00:00', 'Z')
        verified_history_payload(data, payload, root)
    payload.update(schema_version=CAPTURE, model=MODEL, execution_contract=current,
                   execution_contract_sha256=digest(current))
    identity = digest(dict(data=digest(data), execution=digest(current), mode=mode))
    if model == "sleeper-matchup-classic-verified-history-v3":
        lane = "current-classic-verified-history" if mode == "live" else "current-classic-verified-history-replay"
    else:
        lane = "current-classic" if mode == "live" else "current-classic-replay"
    path = Path(root) / "data" / lane / str(data["season"]) / f"w{data['week']:02d}" / (identity + ".json.gz")
    created = immutable_write(path, payload)
    stored = json.loads(gzip.decompress(path.read_bytes()))["payload"]
    first = utc(stored["captured_at"])
    if first > observed_at:
        raise IntegrityError("CURRENT_NATIVE_FUTURE_CLOCK")
    expected = make_payload(data, first, current["engine_sha256"], mode)
    if model == "sleeper-matchup-classic-verified-history-v3":
        expected['captured_at'] = first.isoformat(timespec='microseconds').replace('+00:00', 'Z')
        verified_history_payload(data, expected, root)
    expected.update(schema_version=CAPTURE, model=MODEL, execution_contract=current,
                    execution_contract_sha256=digest(current))
    expected["code_commit"] = stored.get("code_commit")
    if expected != stored:
        raise IntegrityError("CURRENT_NATIVE_CONTENT")
    health.update(capture_model=MODEL, capture_schema=CAPTURE, capture_mode=mode,
                  capture_created=created, receipt=str(path.relative_to(root)),
                  first_captured_at=stored["captured_at"], capture_rows=len(stored["rows"]))
    return path, health


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--mode", choices=("live", "replay"), required=True)
    from classic_model_v1 import MODEL, ORIGINAL_MODEL
    from classic_model_v2 import MODEL as PRESENCE_MODEL
    from classic_model_v3 import MODEL as VERIFIED_HISTORY_MODEL
    parser.add_argument("--model", choices=(ORIGINAL_MODEL, MODEL, PRESENCE_MODEL, VERIFIED_HISTORY_MODEL), default=ORIGINAL_MODEL)
    parser.add_argument("--replay-at", help="An explicit test clock; forbidden in live mode")
    args = parser.parse_args()
    if args.mode == "live" and args.replay_at:
        parser.error("Live capture cannot use a supplied clock")
    now = utc(args.replay_at) if args.replay_at else datetime.now(timezone.utc)
    root = args.root.resolve()
    path, health = capture_profile(load_json(root / "output/data/week.json"), load_json(root / "output/data/meta.json"),
                                  root, now, model=args.model, mode=args.mode)
    if args.mode == "live":
        atomic_json(root / "output/data/health.json", health)
    print(json.dumps(health, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"CRITICAL: {error}", file=sys.stderr)
        raise SystemExit(1)
