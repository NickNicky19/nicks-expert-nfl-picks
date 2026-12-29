"""Immutable weekly references, first-six tickets and qualified owner comparison.

Called only by the existing serialized website writer. No model fits, scheduler,
peer dispatch or outcome-based snapshot choice. Existing source/grade/selector
contracts are reused; local capture is not authenticated server persistence.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import sys
import time
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "pull") not in sys.path:
    sys.path.insert(0, str(ROOT / "pull"))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))
import grade
import scoring
import weekly_adaptive_overlay as overlay
import weekly_selected_rankings as selector

VERSION = "weekly-comparison-packet-v1"
OWNERS = ("Website", "A", "B", "C")
CATEGORIES = ("pass_yd", "pass_td", "pass_cmp", "pass_att", "pass_int", "rush_yd", "rush_att", "rec", "rec_yd", "rush_rec_yd", "anytime_td", "nick-chart-ppr-v1")
LIMIT = 8 << 20


def require(ok, message):
    if not ok:
        raise ValueError("WEEKLY_COMPARISON_" + message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def sha(body): return hashlib.sha256(body).hexdigest()
def digest(value): return sha(canonical(value))


def instant(value):
    require(type(value) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)", value), "AWARE_CLOCK")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def stamp(value): return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
def number(value): return type(value) in (int, float) and math.isfinite(value)


def live_now(): return datetime.now(timezone.utc)


def safe_path(root, relative):
    root = Path(root)
    require(type(relative) is str, "PATH")
    rel = PurePosixPath(relative)
    require(not rel.is_absolute() and rel.parts and all(x not in ("", ".", "..") for x in rel.parts), "PATH")
    target = root.joinpath(*rel.parts)
    require(not any(p.is_symlink() for p in (root, target, *target.parents)), "SYMLINK")
    require(target.resolve().is_relative_to(root.resolve()), "PATH_ESCAPE")
    return target


def read(root, relative, limit=LIMIT):
    path = safe_path(root, relative)
    require(path.is_file() and path.stat().st_size <= limit, "BOUNDED_FILE_REQUIRED")
    body = path.read_bytes()
    require(len(body) <= limit, "BYTE_LIMIT")
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, "DUPLICATE_JSON_KEY")
            value[key] = item
        return value
    def invalid(_): raise ValueError("WEEKLY_COMPARISON_NONFINITE_JSON")
    return json.loads(body, object_pairs_hook=unique, parse_constant=invalid), body


def immutable_body(root, relative, body):
    path = safe_path(root, relative)
    require(type(body) is bytes and len(body) <= LIMIT, "IMMUTABLE_BODY_CAP")
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_path(root, relative)
    if path.exists():
        require(path.read_bytes() == body, "IMMUTABLE_COLLISION")
        return sha(body)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as stream:
        stream.write(body); stream.flush(); os.fsync(stream.fileno())
    require(path.read_bytes() == body, "READBACK")
    return sha(body)


def immutable(root, relative, value):
    return immutable_body(root, relative, canonical(value))


def registration(root, config="config/weekly-comparison-v1.json"):
    value, raw = read(root, config)
    require(value["schema_version"] == "weekly-comparison-registration-v1" and tuple(value["categories"]) == CATEGORIES and
            set(value["owners"]) == set(OWNERS) and value["first_six"] == dict(policy_id="website-ordered-under-first-six-v1", side="under", legs=6, replacement="FORBIDDEN", insufficient="NO_TICKET"), "REGISTRATION")
    require(value["preparation_weekday"] == 2 and value["timezone"] == "America/Chicago" and
            value["reference_choice"] == "FIRST_SUPPORTED_NATIVE_BOARD_IN_REGISTERED_WINDOW;never choose by outcomes", "FROZEN_TIMING_POLICY")
    return value, sha(raw)


def origin_for(board, config):
    require(type(board["season"]) is int and type(board["week"]) is int and
            board["season"] == config["season"] and config["first_week"] <= board["week"] <= config["last_week"], "REGISTERED_SEASON_WEEK")
    require(type(board["games"]) is list and board["games"], "GAMES")
    earliest = min(instant(g["kickoff"]) for g in board["games"])
    local = earliest.astimezone(ZoneInfo(config["timezone"]))
    day = local.date() - timedelta(days=(local.weekday() - config["preparation_weekday"]) % 7)
    def local_at(date, field):
        return datetime.fromisoformat(str(date) + "T" + config[field]).replace(tzinfo=ZoneInfo(config["timezone"]))
    if local_at(day, "issuance_deadline_local").astimezone(timezone.utc) >= earliest:
        day -= timedelta(days=7)
    start, cutoff, deadline = (local_at(day, key) for key in
        ("preparation_start_local", "input_cutoff_local", "issuance_deadline_local"))
    require(str(day) >= config["first_origin_local_date"] and start < cutoff < deadline and deadline.astimezone(timezone.utc) < earliest, "ORIGIN_WINDOW")
    return dict(season=board["season"], week=board["week"], preparation_start_utc=stamp(start),
                input_cutoff_utc=stamp(cutoff), issuance_deadline_utc=stamp(deadline),
                preparation_start_local=start.isoformat(), input_cutoff_local=cutoff.isoformat(),
                issuance_deadline_local=deadline.isoformat(), timezone=config["timezone"], earliest_kickoff_utc=stamp(earliest))


def first_six(ranking, observed_at):
    side = "under"
    rows = deepcopy(ranking["picks"][side][:6])
    if len(rows) < 6:
        state = "NO_TICKET_INSUFFICIENT_PICKS"
    elif any(instant(r["kickoff_utc"]) <= observed_at for r in rows):
        state = "NO_TICKET_NOT_ORIGINAL_PREGAME"
    else:
        state = "FROZEN_PREGAME_TICKET"
    return dict(policy_id="website-ordered-under-first-six-v1", side=side, legs=rows, selected=len(rows),
                state=state, frozen_at=stamp(observed_at), replacements_allowed=False,
                venue_settlement="UNVERIFIED_STATISTICAL_ONLY")


def reference_rows(board, at, *, source_available_not_after=None):
    games = {g["id"]: g for g in board["games"]}
    require(len(games) == len(board["games"]), "DUPLICATE_GAME")
    seen = set(); rows = []
    for p in board["players"]:
        require(p["game_id"] in games, "PLAYER_GAME")
        g = games[p["game_id"]]
        for prop in p.get("props", []):
            key = (g["id"], p["id"], prop["key"])
            require(key not in seen, "DUPLICATE_PLAYER_GAME_CATEGORY")
            seen.add(key)
            event = prop["key"] == "anytime_td"
            point = prop.get("td_chance") if event else prop.get("adj")
            category = "nick-chart-ppr-v1" if prop["key"] == "fpts" else prop["key"]
            compatibility = "RELATED_INCOMPATIBLE_LEAGUE_PPR" if prop["key"] == "fpts" else "EXACT_NATIVE_TARGET"
            if prop["key"] not in (*CATEGORIES, "fpts"): continue
            upcoming = g.get("state") == "pre" and instant(g["kickoff"]) > at and not p.get("late")
            base = prop.get("forecast_base")
            if not number(base) and prop.get("source") == "model" and number(prop.get("proj")):
                base = prop["proj"]
                base_state = "EXACT_SAVED_PROVIDER_BASE"
            elif number(base):
                base_state = "EXACT_SAVED_BASE"
            else:
                base = None; base_state = "UNAVAILABLE_NOT_INFERRED_FROM_ROUNDED_ADJ"
            rows.append(dict(season=board["season"], week=board["week"], game_id=g["id"], player_id=p["id"],
                name=p.get("name"), team=p.get("team"), opponent=p.get("opp"), position=p.get("pos"),
                category=category, native_category=prop["key"], target_compatibility=compatibility,
                period="player_game", kickoff_utc=g["kickoff"], eligible_pregame=upcoming,
                available=upcoming and number(point), forecast_value=point if number(point) else None,
                forecast_product="uncalibrated_event_probability" if event else "legacy_reference_point",
                method_id=p.get("reference_model") or board.get("execution_model", {}).get("model"),
                source_type=prop.get("source"), raw_provider=prop.get("proj"), exact_base=base,
                base_state=base_state, base_source=prop.get("forecast_base_source"), mf=prop.get("mf"), mf_n=prop.get("mf_n"),
                factor_binding_sha256=prop.get("factor_binding_sha256"), history_view_version=prop.get("history_view_version"),
                line=prop.get("line"), line_from=prop.get("line_from"),
                book={"dk":"DraftKings", "sleeper":"Sleeper Picks"}.get(prop.get("line_from")),
                offer_classification=prop.get("offer_classification", "UNCLASSIFIED"),
                offered_sides=prop.get("offered_sides"),
                offer_state="OBSERVED_BOOK_THRESHOLD_QUOTE_CLOCK_UNKNOWN" if prop.get("line_from") in ("dk","sleeper") else "INTERNAL_REFERENCE_THRESHOLD",
                source_observed_at=None, source_available_not_after=source_available_not_after or stamp(at),
                source_clock_kind="POST_INPUT_NATIVE_CAPTURE_OR_REOPEN_UPPER_BOUND;NOT_ORIGINAL_PROVIDER_OR_QUOTE_PUBLICATION",
                original_board_generated_at=board["generated_at"], forecast_issued_at=None,
                forecast_issue_clock_status="STORED_GENERATED_AT_IS_NOT_POST_ACQUISITION_ISSUANCE",outcome=None, outcome_state="NOT_GRADED"))
    return rows


def capture_strength_shadow(root, board, board_binding, source, origin, *, now=None):
    """Issue the three frozen strength arms from one repaired preslate control.

    Shared immutable input board, compact point records and the real selector;
    no fitting, outcome join, new source or production consumer substitution.
    """
    import classic_model_v3 as profile
    clock=now or live_now;at=clock();history=board.get("history_admission") or {}
    unavailable=lambda reason:dict(state="UNAVAILABLE",reason=reason,primary_activation=False)
    if board.get("execution_model",{}).get("model") != profile.MODEL or history.get("schema_version") != profile.HISTORY_VIEW or history.get("view_version") != profile.HISTORY_VIEW+"-event-membership" or history.get("source_index_sha256") != profile.SOURCE_INDEX_SHA256:
        return unavailable("EXACT_RELEASED_V3_REPAIRED_CONTROL_REQUIRED;older captures unchanged")
    if any(g.get("state")!="pre" or instant(g["kickoff"])<=at for g in board["games"]):
        return unavailable("COMPLETE_ORIGINAL_PRESLATE_BATCH_UNAVAILABLE;no invented prior slots")
    helper_hash=sha((ROOT/"tools/matchup_strength_study_v1.py").read_bytes())
    require(helper_hash=="f4388c6ebe1ce34c17fc28fe23732e5c7c4e6734f7ac77c97c043ab725a0af65","FROZEN_STRENGTH_HELPER")
    from matchup_strength_study_v1 import strength_board,replay_strength_batches,replay_counterfactual_boards,NUMERIC
    prereg_path="docs/matchup-strength-v1/PREREGISTRATION_V1.json"
    prereg,prereg_raw=read(root,prereg_path)
    require(sha(prereg_raw)=="af4ad8ee3e542604c235d46ef94ee207afc0675538b89cf9c0d6d37ba1b93dfd" and [a["alpha"]for a in prereg["arms"]]==[0,.5,1],"FROZEN_STRENGTH_PREREGISTRATION")
    control=deepcopy(board);withheld=[]
    for who in control["players"]:
        for prop in who.get("props",[]):
            if prop.get("key") not in NUMERIC:continue
            # Future repaired control must retain its exact actual base. The
            # historical helper's saved-average reconstruction is not used here.
            if not number(prop.get("forecast_base")) or not number(prop.get("mf")) or not .75<=prop["mf"]<=1.25 or prop.get("history_view_version")!=history["view_version"]:
                withheld.append(dict(game_id=who["game_id"],player_id=who["id"],category=prop["key"],reason="EXACT_BASE_OR_REPAIRED_HISTORY_BINDING_UNAVAILABLE"))
                prop.pop("forecast_base",None);prop.pop("base_used",None);prop.pop("values",None);prop["source"]="UNAVAILABLE_CONTROL_BASE"
    batch=dict(board=control,decision_at=stamp(at),complete_board=True,source_tier="GENUINE_PROSPECTIVE_REPAIRED_CONTROL;OWNED_WEEKLY_CAPTURE")
    try:
        supported,_=strength_board(control,1)
        control_replay=replay_counterfactual_boards([dict(batch,board=supported)],method_id="qualified-repaired-control/supported-exact-base-mask",website_source_sha=source)[0]
        arms=[]
        for alpha in (0,.5,1):
            _,points=strength_board(control,alpha)
            replay=replay_strength_batches([batch],alpha=alpha,website_source_sha=source)[0]
            if alpha==1:
                # For missing exact bases alpha1's declared supported control is
                # the same withheld mask, not the unavailable full live board.
                require(control_replay["ranking"]["picks"]==replay["ranking"]["picks"],"STRENGTH_ALPHA1_SELECTOR_PARITY")
            for point in points:
                point["target_compatibility"]="RELATED_INCOMPATIBLE_LEAGUE_PPR" if point["category"]=="fpts" else "EXACT_NATIVE_TARGET"
            arms.append(dict(alpha=alpha,method_id=replay["counterfactual_method"],lane="SHADOW_STRENGTH",points=points,
                availability=dict(eligible=len(points),available=sum(p["available"]for p in points),unavailable=sum(not p["available"]for p in points)),
                ranking=replay["ranking"],ranking_sha256=replay["raw_ranker_result_sha256"],first_six=first_six(replay["ranking"],at),
                alpha1_point_and_selector_parity="PASS_ON_DECLARED_SUPPORTED_CONTROL" if alpha==1 else "NOT_APPLICABLE"))
    except ValueError as error:
        return unavailable(str(error))
    issued=clock()
    if any(instant(g["kickoff"])<=issued for g in board["games"]):return unavailable("GENERATION_CROSSED_FIRST_KICKOFF")
    day=origin["input_cutoff_local"][:10];primary_dates=("2026-12-02","2026-12-09","2026-12-16","2026-12-23")
    document=dict(schema_version="weekly-matchup-strength-shadow-forecast-v1",lane="SHADOW_STRENGTH",preregistration=dict(path=prereg_path,sha256=sha(prereg_raw)),
        shared_board=board_binding,control_model=profile.MODEL,history_admission=deepcopy(history),website_source_sha=source,
        executed_recipe_sha256=helper_hash,
        issued_at=stamp(issued),decision_at=stamp(at),expires_at=stamp(min(instant(g["kickoff"])for g in board["games"])),origin=origin,
        assessment_scope="FIRST_FOUR_REGISTERED_CALENDAR_ORIGINS" if day in primary_dates else "LATER_EXPLORATORY_ORIGIN",
        primary_origin_eligible=issued<=instant(origin["input_cutoff_utc"]),arms=arms,withheld=withheld,
        supported_control_ranking_sha256=control_replay["raw_ranker_result_sha256"],
        later_sequential_replay="UNAVAILABLE;only this complete original preslate batch is captured, no later batch history invented",
        outcome_join_performed=False,primary_activation=False,promotion="Four calendar assessments do not satisfy five-week promotion; all arms SHADOW",
        rollback="No consumer modification; retain actual released alpha1 control and original references")
    body=canonical(document)
    if len(body)>4<<20:return unavailable("FOUR_MIB_ADDITIONAL_BYTE_CAP")
    path=f"output/data/weekly-comparison-v1/{board['season']}/w{board['week']:02d}/strength-shadow/{sha(body)}.json"
    immutable_body(root,path,body)
    return dict(state="FROZEN_SHADOW_FORECASTS_PENDING_NORMAL_PUBLICATION_PROOF",path=path,sha256=sha(body),bytes=len(body),alphas=[0,.5,1],primary_activation=False)


def capture_reference(root, config="config/weekly-comparison-v1.json", *, now=None):
    at = (now or live_now)()
    require(at.tzinfo is not None, "LIVE_CLOCK")
    cfg, cfg_hash = registration(root, config)
    board, board_raw = read(root, "output/data/week.json")
    if board.get("season") != cfg["season"] or not cfg["first_week"] <= board.get("week", 0) <= cfg["last_week"]:
        return dict(state="OUTSIDE_REGISTERED_WEEKS", new_forecasts=0)
    origin = origin_for(board, cfg)
    folder = f"output/data/weekly-comparison-v1/{board['season']}/w{board['week']:02d}"
    fixed = safe_path(root, folder + "/REFERENCE.json")
    if fixed.exists():
        existing, _ = read(root, folder + "/REFERENCE.json")
        return dict(state="REFERENCE_ALREADY_FROZEN", packet_path=folder + "/REFERENCE.json", packet_sha256=digest(existing), new_forecasts=0)
    if at < instant(origin["preparation_start_utc"]):
        return dict(state="PREPARATION_ONLY", origin=origin, new_forecasts=0)
    future = [g for g in board["games"] if g.get("state") == "pre" and instant(g["kickoff"]) > at]
    if not future:
        return dict(state="NO_SUPPORTED_FUTURE_GAMES", origin=origin, new_forecasts=0)
    generated = instant(board["generated_at"])
    require(generated <= at and (at-generated).total_seconds() <= cfg["maximum_board_age_seconds"], "BOARD_FRESHNESS")
    pointer, ranking = selector.read_public(Path(root)/"output/data")
    require(pointer["display_board_sha256"] == sha(board_raw) and
            ranking["website_source_sha"] == board.get("code_commit", ranking["website_source_sha"]), "ACTUAL_BOARD_RANKING_BINDING")
    source = ranking["website_source_sha"]
    require(type(source) is str and re.fullmatch(r"[a-f0-9]{40}", source), "SOURCE_VERSION")
    row_values = reference_rows(board, at)
    lane = ("PENDING_PRIMARY_SERVER_PROOF" if at <= instant(origin["input_cutoff_utc"]) and at <= instant(origin["issuance_deadline_utc"])
            else "LATE_ORIGIN_SHADOW")
    snapshot_hash = immutable_body(root, folder+"/BOARD-"+sha(board_raw)+".json", board_raw)
    ranking_raw = read(root, "output/data/"+pointer["path"])[1]
    ranking_hash = immutable_body(root, folder+"/RANKING-"+sha(ranking_raw)+".json", ranking_raw)
    board_binding=dict(path=folder+"/BOARD-"+snapshot_hash+".json",sha256=snapshot_hash,canonical_sha256=digest(board),bytes=len(board_raw))
    strength_cpu=time.process_time();strength_wall=time.monotonic()
    try:strength_shadow=capture_strength_shadow(root,board,board_binding,source,origin,now=now)
    except (ValueError,KeyError,TypeError,OSError,ImportError) as error:
        # An explicit missing/failed experimental origin cannot suppress valid
        # native reference issuance. Existing baseline reliability guards ran
        # independently; this does not turn a failed shadow check into PASS.
        reason=str(error) if isinstance(error,ValueError) and str(error).startswith(("WEEKLY_COMPARISON_","STRENGTH_")) else "DETAIL_RETAINED_IN_EXISTING_WORKFLOW_LOG"
        strength_shadow=dict(state="BLOCKED",reason=reason,error_type=type(error).__name__,primary_activation=False,
            partials="Any create-only bytes remain under this origin's strength-shadow namespace; no automatic retry")
    strength_shadow["execution_account"]="EXISTING_WEBSITE_WEEKLY_PRODUCTION_CAPTURE;NO_ABC_SCIENTIFIC_BUDGET"
    strength_shadow["cost"]=dict(cpu_seconds=time.process_time()-strength_cpu,controlled_wall_seconds=time.monotonic()-strength_wall,
        measurement="This shadow helper including local serialization/readback; excludes broader native build, final REFERENCE serialization and Git publication",new_source_requests=0,new_fits=0)
    at = (now or live_now)()
    require(at.tzinfo is not None and generated <= at and (at-generated).total_seconds() <= cfg["maximum_board_age_seconds"], "CAPTURE_COMPLETION_CLOCK")
    require(any(g.get("state") == "pre" and instant(g["kickoff"]) > at for g in board["games"]), "CAPTURE_CROSSED_LAST_KICKOFF")
    row_values = reference_rows(board, at)
    lane = "PENDING_PRIMARY_SERVER_PROOF" if at <= instant(origin["input_cutoff_utc"]) and at <= instant(origin["issuance_deadline_utc"]) else "LATE_ORIGIN_SHADOW"
    packet = dict(schema_version=VERSION, owner="Website", registration_id=cfg["registration_id"], registration_sha256=cfg_hash,
        origin=origin, season=board["season"], week=board["week"], lane=lane,
        board=board_binding,strength_shadow=strength_shadow,
        ranking=dict(path=folder+"/RANKING-"+ranking_hash+".json", sha256=ranking_hash, policy_sha256=ranking["policy_sha256"]),
        execution_model=board.get("execution_model"), website_source_sha=source,
        input_available_not_after=stamp(at), comparison_packet_issued_at=stamp(at), local_write_started_at=stamp(at),
        original_board_generated_at=board["generated_at"],original_forecast_issue_at=None,
        original_forecast_issue_clock_status="BUILD_GENERATED_AT_PRECEDES_SOME_INPUT_ACQUISITION;COMPARISON_ISSUE_IS_REAL_LATER_CLOCK",original_quote_publication="UNKNOWN",
        first_six=first_six(ranking, at), selection=deepcopy(ranking["picks"]), rows=row_values,
        expected_owners=list(OWNERS), actual_owner_packets=["Website"], all_four_primary_acknowledged=False,
        classification="GENUINE_NATIVE_CAPTURE_PENDING_PUBLICATION_PROOF", new_forecasts_generated=0,
        reference_forecast_rows=sum(r["available"] for r in row_values),
        notes="Actual native points retained; capture is not a new fit or proof of provider-original clocks. Original fullboard and actual typed-list membership are immutable.")
    immutable(root, folder+"/REFERENCE.json", packet)
    return dict(state=lane, packet_path=folder+"/REFERENCE.json", packet_sha256=digest(packet), origin=origin,
                reference_forecast_rows=packet["reference_forecast_rows"], new_forecasts=0)


def _get(url, limit):
    require(re.fullmatch(r"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/contents/output/data/weekly-comparison-v1/[0-9]{4}/w[0-9]{2}/(?:REFERENCE|early/REFERENCE|future-provider/[a-f0-9]{64})\.json\?ref=[a-f0-9]{40}", url), "SERVER_READBACK_ROUTE")
    with urlopen(Request(url, headers={"Accept":"application/vnd.github.raw+json", "User-Agent":"nfl-weekly-reference-v1"}), timeout=25) as response:
        body = response.read(limit+1)
        require(len(body) <= limit and response.status == 200, "SERVER_BODY_CAP")
        return body, dict(response.headers)


def seal_reference(root, packet_path, published_sha, *, proof_root, fetch=None, now=None):
    fetch = fetch or _get; clock = now or live_now
    packet, body = read(root, packet_path)
    require(packet["schema_version"] == VERSION and re.fullmatch(r"[a-f0-9]{40}", published_sha), "PUBLISHED_IDENTITY")
    prefix=f"output/data/weekly-comparison-v1/{packet['season']}/w{packet['week']:02d}/"
    require(packet_path in (prefix+"REFERENCE.json",prefix+"early/REFERENCE.json"), "PACKET_SCOPE")
    url = f"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/contents/{packet_path}?ref={published_sha}"
    started = clock(); remote, headers = fetch(url, LIMIT); completed = clock()
    require(remote == body, "IMMUTABLE_SERVER_READBACK")
    date = parsedate_to_datetime(headers.get("Date", headers.get("date", "")))
    require(date.tzinfo is not None, "SERVER_AWARE_DATE")
    date = date.astimezone(timezone.utc)
    age = float(headers.get("Age", headers.get("age", "0")))
    require(number(age) and 0 <= age <= 60 and date <= completed+timedelta(seconds=5) and
            completed-date <= timedelta(seconds=60) and started <= completed, "SERVER_CLOCK_FRESHNESS")
    # Date is second-resolution. Preserve it literally; this is a conservative
    # persistence upper bound, not a fabricated exact original persistence time.
    upper = date + timedelta(seconds=1)
    require(instant(packet["comparison_packet_issued_at"]) <= upper and upper <= completed+timedelta(seconds=6), "PERSISTENCE_CHRONOLOGY")
    primary = (packet["lane"] == "PENDING_PRIMARY_SERVER_PROOF" and
        instant(packet["input_available_not_after"]) <= instant(packet["origin"]["input_cutoff_utc"]) and
        upper <= instant(packet["origin"]["issuance_deadline_utc"]))
    proof = dict(schema_version="weekly-comparison-server-proof-v1", packet_sha256=sha(body), published_sha=published_sha,
        server_url=url, server_date=headers.get("Date", headers.get("date")), server_age=age,
        readback_started_at=stamp(started), readback_completed_at=stamp(completed), persistence_not_after_utc=stamp(upper),
        state="PRIMARY_COMMON_ORIGIN_WEBSITE" if primary else "EARLY_ORIGIN_SHADOW" if packet["lane"] == "EARLY_ORIGIN_SHADOW" else "LATE_ORIGIN_SHADOW", original_packet_unchanged=True,
        all_four_common_comparison=False, primary_reason="Actual website body exists at immutable revision before deadline" if primary else "Source or server-persistence bound missed registered origin")
    Path(proof_root).mkdir(parents=True, exist_ok=True)
    path = "SERVER-"+digest(proof)+".json"
    immutable(proof_root, path, proof)
    return dict(proof_path=path, **proof)


def capture_early_reference(root, source_root, *, source_receipt, config="config/weekly-comparison-v1.json", now=None):
    """Bind an already-issued native board without occupying Wednesday's origin.

    Source receipt is the website owner's actual immutable-body/run readback
    evidence, not an owner acknowledgment or a proposed future job. No network,
    model or extra selector execution occurs here. The exact served typed list is
    retained. Subsequent publication of this comparison packet is separate.
    """
    clock=now or live_now;at=clock();cfg,cfg_hash=registration(root,config)
    board,board_raw=read(source_root,"output/data/week.json")
    pointer,ranking=selector.read_public(Path(source_root)/"output/data")
    pointer_raw=read(source_root,"output/data/weekly-selected-rankings.json")[1]
    ranking_raw=read(source_root,"output/data/"+pointer["path"])[1]
    require(pointer["display_board_sha256"] == sha(board_raw), "ACTUAL_BOARD_RANKING_BINDING")
    origin=origin_for(board,cfg)
    require(at < instant(origin["preparation_start_utc"]),"EARLY_MUST_PRECEDE_REGISTERED_WINDOW")
    source=source_receipt["published_input_commit"]
    run=source_receipt["workflow_run"]
    require(re.fullmatch(r"[a-f0-9]{40}",source) and run["conclusion"] == "success" and
        run["repository"] == "NickNicky19/nicks-expert-nfl-picks" and run["path"] == ".github/workflows/hourly.yml" and
        type(run["id"]) is int and run["id"]>0 and re.fullmatch(r"[a-f0-9]{40}",run["source_head"]), "EARLY_NATIVE_RUN")
    generated=instant(board["generated_at"]);bound=instant(run["completed_at"])
    require(generated <= bound <= at and (at-bound).total_seconds() <= cfg["maximum_board_age_seconds"], "EARLY_NATIVE_AGE")
    require(ranking["website_source_sha"] == run["source_head"], "EARLY_NATIVE_SOURCE_BINDING")
    bindings={b["path"]:b for b in source_receipt["bindings"]}
    originals=(("output/data/week.json",board_raw),("output/data/weekly-selected-rankings.json",pointer_raw),("output/data/"+pointer["path"],ranking_raw))
    for path,body in originals:
        b=bindings.get(path,{})
        route_ok=(b.get("server_url") in (
                    f"https://raw.githubusercontent.com/NickNicky19/nicks-expert-nfl-picks/{source}/{path}",
                    f"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/contents/{path}?ref={source}") or
                  b.get("read_method")=="GIT_FETCH_SHOW" and b.get("repository_url")=="https://github.com/NickNicky19/nicks-expert-nfl-picks.git" and
                  b.get("git_blob_sha1")==hashlib.sha1(b"blob "+str(len(body)).encode()+b"\0"+body).hexdigest())
        require(b.get("sha256")==sha(body) and b.get("bytes")==len(body) and
                b.get("commit")==source and instant(b["readback_completed_at"]) <= at and
                route_ok, "EARLY_NATIVE_BODY_RECEIPT")
    folder=f"output/data/weekly-comparison-v1/{board['season']}/w{board['week']:02d}/early"
    existing=safe_path(root,folder+"/REFERENCE.json")
    if existing.exists():
        old,body=read(root,folder+"/REFERENCE.json")
        return dict(state="EARLY_REFERENCE_ALREADY_FROZEN",packet_path=folder+"/REFERENCE.json",packet_sha256=sha(body),reference_forecast_rows=old["reference_forecast_rows"],new_forecasts=0)
    board_path=folder+"/BOARD-"+sha(board_raw)+".json";ranking_path=folder+"/RANKING-"+sha(ranking_raw)+".json"
    immutable_body(root,board_path,board_raw);immutable_body(root,ranking_path,ranking_raw)
    at=clock();require(at.tzinfo is not None and bound <= at and (at-bound).total_seconds() <= cfg["maximum_board_age_seconds"],"EARLY_CAPTURE_COMPLETION")
    rows=reference_rows(board,at,source_available_not_after=stamp(bound));require(any(r["available"] for r in rows),"EARLY_NO_SUPPORTED_FORECASTS")
    packet=dict(schema_version=VERSION,owner="Website",registration_id=cfg["registration_id"],registration_sha256=cfg_hash,
        origin=origin,season=board["season"],week=board["week"],lane="EARLY_ORIGIN_SHADOW",
        board=dict(path=board_path,sha256=sha(board_raw),canonical_sha256=digest(board),bytes=len(board_raw)),
        ranking=dict(path=ranking_path,sha256=sha(ranking_raw),policy_sha256=ranking["policy_sha256"]),
        execution_model=board.get("execution_model"),website_source_sha=ranking["website_source_sha"],
        native_source_receipt=deepcopy(source_receipt),input_available_not_after=stamp(bound),
        comparison_packet_issued_at=stamp(at),local_write_started_at=stamp(at),original_board_generated_at=board["generated_at"],
        original_forecast_issue_at=None,original_forecast_issue_clock_status="Native generated-at retained; exact original post-acquisition issue clock not asserted by this capture",
        original_quote_publication="UNKNOWN",first_six=first_six(ranking,at),selection=deepcopy(ranking["picks"]),rows=rows,
        expected_owners=list(OWNERS),actual_owner_packets=["Website"],all_four_primary_acknowledged=False,
        classification="GENUINE_ALREADY_ISSUED_NATIVE_CAPTURE;EARLY_SECONDARY_ORIGIN;COMPARISON_PACKET_PUBLICATION_PENDING",
        new_forecasts_generated=0,reference_forecast_rows=sum(r["available"] for r in rows),
        notes="Actual published native forecasts and typed ranking retained; this secondary early-origin capture does not occupy Wednesday REFERENCE or activate a research model.")
    immutable(root,folder+"/REFERENCE.json",packet)
    return dict(state="EARLY_ORIGIN_SHADOW",packet_path=folder+"/REFERENCE.json",packet_sha256=digest(packet),
        reference_forecast_rows=packet["reference_forecast_rows"],new_forecasts=0,original_board_generated_at=board["generated_at"])


def expected_report(packet, owner_packets=None, proof=None, grading=None):
    owner_packets = owner_packets or {}
    rows = []
    for owner in OWNERS:
        supplied = packet if owner == "Website" else owner_packets.get(owner)
        for category in CATEGORIES:
            eligible = [r for r in (supplied or {}).get("rows", []) if r.get("category") == category]
            available = [r for r in eligible if r.get("available") and r.get("target_compatibility", "EXACT_NATIVE_TARGET") == "EXACT_NATIVE_TARGET"]
            state = "MISSING_PACKET" if supplied is None else ("LOCAL_ISSUE_PENDING_SERVER_PROOF" if owner == "Website" and proof is None else "ISSUED_PENDING_GRADING" if owner == "Website" else "RECEIVED_UNVERIFIED_PENDING_COMMON_FRAME_ADMISSION")
            if owner == "Website" and category == "nick-chart-ppr-v1": state = "UNSUPPORTED_EXACT_CHART_CONTRACT"
            if supplied is not None and not available and category != "nick-chart-ppr-v1": state = "UNAVAILABLE_CATEGORY"
            measured=((grading or {}).get("event_probability",{}).get(category) if category == "anytime_td" else
                      (grading or {}).get("numerical",{}).get(category)) if owner == "Website" else None
            if measured and state not in ("UNSUPPORTED_EXACT_CHART_CONTRACT","UNAVAILABLE_CATEGORY"):
                state=("GRADED_COMPLETE" if measured["decided"] == len(available) else
                       "GRADED_COMPLETE_WITH_DNP_EXCLUSIONS" if measured["decided"]+measured.get("dnp",0) == len(available) else
                       "GRADED_PARTIAL_UNKNOWN_RETAINED")
            rows.append(dict(owner=owner, category=category, state=state, eligible=len(eligible), available=len(available),
                selected=sum(p["key"] == category for side in (supplied or {}).get("selection", {}).values() for p in side),
                decided=measured["decided"] if measured else None, unknown=measured["unknown"] if measured else None,
                dnp=measured.get("dnp") if measured else None,
                measured_product="EVENT_PROBABILITY" if measured and category=="anytime_td" else "NUMERICAL_REFERENCE_POINT" if measured else None,
                fallbacks=sum(r.get("source_type")=="average" for r in available) if owner=="Website" else None,
                fallback_attribution_unknown=sum(r.get("source_type") not in ("model","average","fixed")for r in available) if owner=="Website" else None,
                original_method=(supplied or {}).get("execution_model"),
                origin_state=proof.get("state") if owner == "Website" and proof else (supplied or {}).get("lane"),
                missing_requirement="Owner's exact weekly product/update/conditioning/account/immutable packet binding" if supplied is None else None))
    return dict(schema_version="weekly-comparison-expected-issued-graded-v1", season=packet["season"], week=packet["week"],
                registration_id=packet["registration_id"], all_four_primary_common_comparison=False, rows=rows,
                no_missing_delivery_is_a_forecasting_loss=True)


def event_performance(report):
    """Known-case display guard for new and retained grades. Never infer NO from absence."""
    records = [r for r in report["records"] if r["probability_state"] == "VALID"
               and r["status"] == "KNOWN_EVENT" and r["participation"] == "played"
               and r["source_binding_sha256"] and r["actual_event"] in (True, False)]
    yes = sum(int(r["actual_event"]) for r in records)
    no = len(records) - yes
    usable = yes > 0 and no > 0 and len(records) == report["decided"]
    return dict(yes=yes, no=no, state="KNOWN_CASES_ONLY" if usable else "WITHHELD_NEED_BOTH_LABELS",
                **{k: report[k] if usable else None for k in ("brier", "log_loss", "actual_event_rate")})


def grade_anytime_probability(packet, board, stats, final_games):
    """Grade native YES probabilities using existing source/presence contracts.

    This is an event score, not a TD-count error or an offered NO recommendation.
    DNP, unresolved participation, unsupported role and missing/conflicting source
    identity remain separate. No probability is clipped to avoid an infinite
    proper log score and no source omission supplies an implicit zero.
    """
    players={p["id"]:p for p in board["players"]};records=[]
    native=[r for r in packet["rows"] if r["native_category"]=="anytime_td" and r["target_compatibility"]=="EXACT_NATIVE_TARGET"]
    for row in native:
        p=row.get("forecast_value")
        item=dict(player_id=row["player_id"],game_id=row["game_id"],category="anytime_td",probability_yes=p,
                  probability_state="VALID" if row.get("available") and number(p) and 0<=p<=1 else "UNAVAILABLE_OR_INVALID_PROBABILITY",
                  actual_event=None,event_state="UNKNOWN",status="UNRESOLVED",participation=None,source_binding_sha256=None,
                  brier=None,log_loss=None,log_loss_state="UNAVAILABLE")
        who=players.get(row["player_id"]);raw=stats.get(row["player_id"])
        role=row.get("position")
        if row["game_id"] not in final_games:
            item["status"]="NOT_CONFIRMED_FINAL"
        elif not who or row["game_id"] != who.get("game_id") or role != who.get("pos") or "anytime_td" not in scoring.POSITION_CATEGORIES.get(role,()):
            item["status"]="UNSUPPORTED_OR_UNKNOWN_ROLE_OR_QUERY_IDENTITY"
        else:
            entry=grade._bound_stats(board,who,raw,game_id=row["game_id"])
            if entry is None and raw is not None:
                item["status"]="SOURCE_OR_IDENTITY_CONFLICT"
            elif not isinstance(entry,dict):
                item["status"]="OUTCOME_SOURCE_UNAVAILABLE"
            elif any(entry.get(k) is not None and entry[k]!=v for k,v in
                     (("player_id",row["player_id"]),("game_id",row["game_id"]),("season",packet["season"]),("week",packet["week"]))):
                item["status"]="SOURCE_OR_IDENTITY_CONFLICT"
            else:
                metadata=(entry.get("stats") or {}).get("_presence")
                source=(metadata or {}).get("source_context") if isinstance(metadata,dict) else None
                original=(metadata or {}).get("original_row") if isinstance(metadata,dict) else None
                actual_role=entry.get("pos") or (original or {}).get("position") if isinstance(original,dict) else entry.get("pos")
                if actual_role is None:
                    item["status"]="OUTCOME_ROLE_UNAVAILABLE"
                elif actual_role != role or entry.get("pos") is not None and entry["pos"]!=role or isinstance(original,dict) and original.get("position") is not None and original["position"]!=role:
                    item["status"]="SOURCE_ROLE_CONFLICT"
                elif not isinstance(metadata,dict) or metadata.get("version") != scoring.PRESENCE_VERSION or metadata.get("kind") != "actual" or not isinstance(source,dict) or source.get("adapter") != "sleeper-week-stats-v1":
                    item["status"]="QUALIFIED_NATIVE_SOURCE_BINDING_UNAVAILABLE"
                else:
                    item["source_binding_sha256"]=digest(metadata)
                    try:participation=grade.participation(entry)
                    except (ValueError,TypeError):participation="unresolved"
                    item["participation"]=participation
                    if participation != "played":
                        item["status"]="DNP" if participation=="dnp" else "PARTICIPATION_UNRESOLVED_OR_CONFLICTING"
                    else:
                        event=scoring.anytime_td_event(entry["stats"])
                        item.update(event_state=event["state"],event_components=event["components"],actual_event=event["value"],
                                    status="KNOWN_EVENT" if event["value"] is not None else "EVENT_COMPONENTS_UNKNOWN")
        if item["probability_state"]=="VALID" and item["actual_event"] is not None:
            y=int(item["actual_event"]);item["brier"]=(p-y)**2
            if (p==0 and y==1) or (p==1 and y==0):
                item["log_loss_state"]="INFINITE"
            else:
                item["log_loss"]=-math.log(p) if y else -math.log1p(-p)
                item["log_loss_state"]="FINITE"
        records.append(item)
    available=[r for r in records if r["probability_state"]=="VALID"]
    known=[r for r in available if r["actual_event"] is not None]
    dnp=sum(r["status"]=="DNP" for r in available);n=len(known)
    infinite=sum(r["log_loss_state"]=="INFINITE" for r in known)
    report = dict(schema_version="weekly-anytime-td-event-probability-grade-v1",event_contract="rush-or-rec-td-event-presence-v1",
        probability_orientation="P(YES:rushing-or-receiving TD)",calibration="UNCALIBRATED_NATIVE_PROBABILITIES;NO_RELIABILITY_CLAIM",
        evaluation_population="Qualified final-game statistical appearances; DNP excluded, missing/conflicting evidence unknown",
        outcome_missingness="Known-case scores only; partial outcome coverage can be selective and does not establish broad-board calibration or accuracy",
        eligible=len(native),available=len(available),unavailable=len(records)-len(available),decided=n,
        unknown=len(available)-n-dnp,dnp=dnp,mean_prediction_available=sum(r["probability_yes"]for r in available)/len(available) if available else None,
        mean_prediction_decided=sum(r["probability_yes"]for r in known)/n if n else None,
        actual_event_rate=sum(int(r["actual_event"])for r in known)/n if n else None,
        brier=sum(r["brier"]for r in known)/n if n else None,
        log_loss=None if infinite or not n else sum(r["log_loss"]for r in known)/n,
        log_loss_state="INFINITE" if infinite else "FINITE" if n else "UNAVAILABLE",infinite_log_loss_count=infinite,
        records=records,actual_offer_direction_evaluated=False,offered_no_market_invented=False)
    display = event_performance(report)
    if display["state"] != "KNOWN_CASES_ONLY":
        report.update(brier=None, log_loss=None, actual_event_rate=None, log_loss_state=display["state"])
    return report


def grade_reference(packet, board, stats, final_games, *, verified_int=None):
    require(digest(board) == packet["board"]["canonical_sha256"], "GRADING_ORIGINAL_BOARD")
    evaluation = deepcopy(board); evaluation["picks"] = deepcopy(packet["selection"])
    # Use the same canonical grade functions and row identity/participation/
    # component rules as Track Record. Never assign missing statistics zero.
    selected = grade.grade_week(evaluation, stats, set(final_games), verified_int=verified_int)
    players = {p["id"]: p for p in board["players"]}
    numerical = {}; directions = {}; ordinary = {}
    for row in packet["rows"]:
        if not row["available"] or row["target_compatibility"] != "EXACT_NATIVE_TARGET" or row["native_category"] == "anytime_td": continue
        category = row["native_category"]
        record = numerical.setdefault(category, dict(available=0, decided=0, unknown=0, dnp=0,
            outcome_count_version="numerical-known-unknown-dnp-v2",absolute_error=0., squared_error=0., signed_error=0.))
        record["available"] += 1
        who = players[row["player_id"]]
        entry = grade._bound_stats(evaluation, who, stats.get(who["id"]), game_id=row["game_id"])
        prop = dict(key=category, line=row["line"])
        actual, actual_state = grade._prop_result(prop, "over", entry, (verified_int or {}).get((row["game_id"], row["player_id"])) if category == "pass_int" else None) if row["game_id"] in final_games else (None, "unresolved")
        if actual is None:
            record["dnp" if actual_state=="dnp" else "unknown"] += 1
        else:
            error = row["forecast_value"] - actual
            record["decided"] += 1; record["absolute_error"] += abs(error); record["squared_error"] += error**2; record["signed_error"] += error
        if row["line_from"] not in ("dk", "sleeper") or not number(row["line"]): continue
        gap = row["forecast_value"] - row["line"]
        side = "over" if gap > 0 else "under" if gap < 0 else None
        directions.setdefault(category, []).append((side, (grade.result(side, actual, row["line"]) if actual is not None else actual_state) if side else "abstain"))
        margin = scoring.CATEGORIES[category]["lean"]
        lean = "over" if gap > margin else "under" if gap < -margin else None
        ordinary.setdefault(category, []).append((lean, (grade.result(lean, actual, row["line"]) if actual is not None else actual_state) if lean else "abstain"))
    for record in numerical.values():
        n = record["decided"]
        record.update(mae=record["absolute_error"]/n if n else None, mse=record["squared_error"]/n if n else None,
                      rmse=math.sqrt(record["squared_error"]/n) if n else None, bias=record["signed_error"]/n if n else None,
                      objective="LEGACY_REFERENCE_MAE;MSE_RMSE_DESCRIPTIVE")
    def side_record(outcomes):
        outcomes=list(outcomes); result=grade.tally(outcomes)
        return dict(result, selected=len(outcomes), wins=result["hit"], losses=result["miss"],
                    decided=result["n_decided"], unknown=result["unresolved"], rate=result["hit"]/result["n_decided"] if result["n_decided"] else None)
    def own_sides(cells):
        return {c:{s:side_record(outcome for side,outcome in values if side == s) for s in ("over","under")} |
                {"combined":side_record(outcome for side,outcome in values if side is not None),
                 "abstentions":sum(side is None for side,_ in values)} for c,values in cells.items()}
    legs = []
    ticket = packet["first_six"]
    if ticket["state"] == "FROZEN_PREGAME_TICKET":
        for pick in ticket["legs"]:
            who = players[pick["player_id"]]
            actual, outcome = grade._prop_result(pick, pick["direction"], grade._bound_stats(evaluation, who, stats.get(who["id"]), game_id=pick["game_id"]),
                (verified_int or {}).get((pick["game_id"], pick["player_id"])) if pick["key"] == "pass_int" else None) if pick["game_id"] in final_games else (None,"unresolved")
            legs.append(dict(player_id=pick["player_id"], game_id=pick["game_id"], category=pick["key"], direction=pick["direction"], line=pick["line"], actual=actual, result=outcome))
    outcomes = [r["result"] for r in legs]
    all_hit = (False if "miss" in outcomes else True if len(outcomes) == 6 and all(x == "hit" for x in outcomes) else None)
    return dict(schema_version="weekly-comparison-grade-v1", grading_version=grade.GRADING_VERSION,
        original_packet_sha256=digest(packet), season=packet["season"], week=packet["week"], numerical=numerical,
        strict_direction=own_sides(directions), ordinary_margin=own_sides(ordinary), full_selection=selected,
        event_probability={"anytime_td":grade_anytime_probability(packet,board,stats,final_games)},
        selection_coverage={side:dict(selected=len(packet["selection"][side]), decided=selected["top_"+side]["n_decided"],
            unknown_or_ungraded=len(packet["selection"][side])-sum(selected["top_"+side][k] for k in ("hit","miss","push","dnp")),
            not_final_or_ungraded=len(packet["selection"][side])-len(selected["top_"+side]["picks"])) for side in ("over","under")},
        first_six=dict(policy_id=ticket["policy_id"], state=ticket["state"], leg_results=legs,
                       leg_tally=grade.tally(outcomes), statistical_all_legs_hit=all_hit, venue_ticket_settlement="UNVERIFIED"),
        original_forecasts_changed=False, outcome_grading_time_separate_from_input_time=True)


def grade_frozen_strength(root, packet, board, stats, final_games, *, input_bindings):
    """Use the canonical grader on exactly issued shadow bytes, never reselect.

    The derived grading view is explicitly separate from its immutable original.
    It substitutes saved arm points and saved own lists only. Exact chart PPR and
    the bypassed anytime event are outside this ten-target strength product.
    """
    binding=packet.get("strength_shadow") or {}
    require(binding.get("state")=="FROZEN_SHADOW_FORECASTS_PENDING_NORMAL_PUBLICATION_PROOF","FROZEN_STRENGTH_PACKET_REQUIRED")
    saved,body=read(root,binding["path"],limit=4<<20)
    require(sha(body)==binding["sha256"] and len(body)==binding["bytes"] and saved["schema_version"]=="weekly-matchup-strength-shadow-forecast-v1" and
            saved["shared_board"]==packet["board"] and saved["primary_activation"] is False,"STRENGTH_GRADE_SOURCE_BINDING")
    require([a["alpha"]for a in saved["arms"]]==[0,.5,1],"STRENGTH_GRADE_FIXED_ARMS")
    allowed=set(CATEGORIES[:10]);source_rows={(r["game_id"],r["player_id"],r["native_category"]):r for r in packet["rows"]}
    arms=[];masks={}
    for arm in saved["arms"]:
        points={(p["game_id"],p["player_id"],p["category"]):p for p in arm["points"] if p["category"] in allowed}
        require(len(points)==sum(p["category"] in allowed for p in arm["points"]),"DUPLICATE_FROZEN_STRENGTH_POINT")
        view=deepcopy(board);view_packet=deepcopy(packet);rows=[]
        for who in view["players"]:
            who["props"]=[p for p in who.get("props",[]) if p["key"] in allowed]
            for prop in who["props"]:
                key=(who["game_id"],who["id"],prop["key"]);original=source_rows.get(key)
                require(original is not None,"FROZEN_STRENGTH_CASE_NOT_IN_REFERENCE")
                point=points.get(key);available=bool(point and point.get("available"))
                require(not available or number(point.get("point")),"INVALID_FROZEN_STRENGTH_POINT")
                value=point["point"] if available else None
                prop["adj"]=value;prop["lean"]=None
                if prop.get("line_from") not in ("dk","sleeper"):prop["line"]=None
                elif available and number(prop.get("line")):
                    gap=value-prop["line"];margin=scoring.CATEGORIES[prop["key"]]["lean"]
                    prop["lean"]="over" if gap>margin else "under" if gap < -margin else None
                row=dict(original,forecast_value=value,available=original["eligible_pregame"] and available,method_id=arm["method_id"])
                if row["line_from"] not in ("dk","sleeper"):row["line"]=None;row["offer_state"]="INTERNAL_REFERENCE_NOT_AN_ACTUAL_OFFER"
                rows.append(row)
        selected={};excluded=[]
        for side in ("over","under"):
            selected[side]=[]
            for pick in arm["ranking"]["picks"][side]:
                key=(pick["game_id"],pick["player_id"],pick["key"])
                if pick["key"] not in allowed:
                    excluded.append(dict(player_id=pick["player_id"],game_id=pick["game_id"],category=pick["key"],reason="OUTSIDE_TEN_NUMERICAL_STRENGTH_TARGETS"));continue
                original=source_rows.get(key);point=points.get(key)
                require(original and point and point.get("available") and pick["adj"]==point["point"] and
                        pick.get("line_from")==original["line_from"] and pick["line"]==original["line"],"FROZEN_STRENGTH_SELECTED_VALUE_OR_OFFER_CONFLICT")
                selected[side].append(deepcopy(pick))
        view_packet.update(rows=rows,selection=selected,first_six=deepcopy(arm["first_six"]))
        if any(p["key"] not in allowed for p in view_packet["first_six"]["legs"]):
            view_packet["first_six"]["state"]="UNAVAILABLE_UNSUPPORTED_TARGET_COMPONENT;NO_REPLACEMENT"
        view_packet["board"]=dict(packet["board"],canonical_sha256=digest(view))
        result=grade_reference(view_packet,view,stats,final_games)
        result.pop("event_probability",None)
        result.update(alpha=arm["alpha"],method_id=arm["method_id"],lane="SHADOW_STRENGTH_FROZEN_VALUE_GRADING",source_first_six=deepcopy(arm["first_six"]),
            frozen_availability=dict(eligible=len(points),available=sum(p.get("available",False)for p in points.values()),unavailable=sum(not p.get("available",False)for p in points.values())),
            original_selected_counts={s:len(arm["ranking"]["picks"][s])for s in ("over","under")},excluded_selected=excluded,
            grading_view_only=True,no_strength_recomputation=True,no_reselection=True)
        masks[arm["alpha"]]={c:sorted((r["game_id"],r["player_id"],r["native_category"],r["line_from"],r["line"])
            for r in rows if r["available"] and r["native_category"]==c)for c in CATEGORIES[:10]}
        arms.append(result)
    contrasts=[];control=arms[2]
    for candidate in arms[:2]:
        for category in CATEGORIES[:10]:
            case_mask=masks[candidate["alpha"]][category]
            a=candidate["numerical"].get(category);b=control["numerical"].get(category)
            comparable=case_mask==masks[1][category] and a is not None and b is not None and a["decided"]==b["decided"]
            contrasts.append(dict(candidate_alpha=candidate["alpha"],control_alpha=1,category=category,available_case_mask_sha256=digest(case_mask),
                state="SAME_CASE_NUMERICAL_DELTA" if comparable and a["decided"] else "PENDING_KNOWN_OUTCOMES" if comparable else "UNAVAILABLE_DIFFERENT_OR_EMPTY_FROZEN_MASK",
                decided=a["decided"] if comparable else None,
                candidate_minus_control={m:a[m]-b[m] if a[m] is not None and b[m] is not None else None for m in ("mae","mse","rmse","bias")} if comparable else None))
    return dict(schema_version="weekly-frozen-strength-grade-v1",state="GRADED_FROZEN_POINTS" if final_games else "PENDING_CONFIRMED_FINAL_OUTCOMES",
        source_reference_sha256=input_bindings["packet_sha256"],frozen_strength_sha256=sha(body),shared_board=packet["board"],input_bindings=deepcopy(input_bindings),
        arms=arms,same_case_numerical_contrasts=contrasts,primary_activation=False,original_forecasts_changed=False,
        scope="Ten numerical targets only; original book thresholds, own frozen lists and firstsix retained; no probability replication or inferred NO market")


def grade_saved_references(root, config="config/weekly-comparison-v1.json", *, now=None):
    """Bounded, cache-only grading on the existing writer's qualified outcomes.

    No source request is made. Missing native cache or confirmed-final evidence
    leaves an observable pending record. Results are append-only content-addressed
    versions; original points, lists, caches and earlier grades are untouched.
    """
    cfg,_=registration(root,config);at=(now or live_now)();graded=[];strength_graded=[];expected=[];pending=[]
    require(at.tzinfo is not None,"GRADING_CLOCK")
    for week in range(cfg["first_week"],cfg["last_week"]+1):
        folder=f"output/data/weekly-comparison-v1/{cfg['season']}/w{week:02d}"
        for suffix in ("REFERENCE.json","early/REFERENCE.json"):
            path=folder+"/"+suffix
            if not safe_path(root,path).is_file():continue
            packet,packet_raw=read(root,path)
            require(packet["schema_version"] == VERSION and packet["season"]==cfg["season"] and packet["week"]==week,"GRADING_PACKET_SCOPE")
            issued=expected_report(packet)
            stats_path=f"data/cache/stat-keys-presence-strict-v3/stats_{cfg['season']}_{week:02d}.json"
            if not safe_path(root,stats_path).is_file():
                expected_path=folder+"/EXPECTED-"+digest(issued)+".json";immutable(root,expected_path,issued);expected.append(expected_path)
                pending.append(dict(packet_path=path,state="QUALIFIED_NATIVE_OUTCOME_BODY_UNAVAILABLE"));continue
            stats,stats_body=read(root,stats_path)
            games_path="output/data/week.json"
            current,current_raw=read(root,games_path)
            if (current.get("season"),current.get("week")) != (cfg["season"],week):
                games_path=f"output/data/weeks/{cfg['season']}_w{week:02d}.json"
                if not safe_path(root,games_path).is_file():
                    expected_path=folder+"/EXPECTED-"+digest(issued)+".json";immutable(root,expected_path,issued);expected.append(expected_path)
                    pending.append(dict(packet_path=path,state="QUALIFIED_FINAL_GAME_BODY_UNAVAILABLE"));continue
                current,current_raw=read(root,games_path)
            require((current.get("season"),current.get("week"))==(cfg["season"],week),"OUTCOME_GAME_PERIOD")
            # Same confirmed_final conditions as build.py, evaluated at the real
            # grader clock. A post flag, nonempty score, or older week alone is
            # never sufficient evidence of a played/final game.
            finals={g["id"] for g in current["games"] if g.get("state")=="post" and g.get("completed") is True and instant(g["kickoff"])<at}
            board,board_body=read(root,packet["board"]["path"])
            require(sha(board_body)==packet["board"]["sha256"],"GRADING_ORIGINAL_BODY")
            result=grade_reference(packet,board,stats,finals)
            result["input_bindings"]={"packet_sha256":sha(packet_raw),"native_stats_path":stats_path,"native_stats_sha256":sha(stats_body),
                "final_games_path":games_path,"final_games_sha256":sha(current_raw),"qualified_final_games":sorted(finals),
                "native_source_vintage":"Existing native cache; source observation clocks retained in native metadata where present, otherwise UNKNOWN",
                "grader_code_sha256":sha(Path(grade.__file__).read_bytes())}
            result_path=folder+"/GRADE-"+digest(result)+".json";immutable(root,result_path,result);graded.append(result_path)
            if (packet.get("strength_shadow") or {}).get("path"):
                try:
                    strength=grade_frozen_strength(root,packet,board,stats,finals,input_bindings=result["input_bindings"])
                except (ValueError,KeyError,TypeError,OSError,ImportError) as error:
                    strength=dict(schema_version="weekly-frozen-strength-grade-v1",state="BLOCKED",source_reference_sha256=sha(packet_raw),
                        frozen_strength_binding=packet.get("strength_shadow"),input_bindings=result["input_bindings"],error_type=type(error).__name__,
                        reason=str(error) if isinstance(error,ValueError) and str(error).startswith("WEEKLY_COMPARISON_") else "DETAIL_RETAINED_IN_EXISTING_WORKFLOW_LOG",primary_activation=False)
                    pending.append(dict(packet_path=path,state="FROZEN_STRENGTH_GRADE_BLOCKED"))
                strength_path=folder+"/STRENGTH-GRADE-"+digest(strength)+".json";immutable(root,strength_path,strength);strength_graded.append(strength_path)
            issued=expected_report(packet,grading=result)
            expected_path=folder+"/EXPECTED-"+digest(issued)+".json";immutable(root,expected_path,issued);expected.append(expected_path)
    return dict(state="CACHE_ONLY_APPEND_ONLY_GRADING",grade_paths=graded,strength_grade_paths=strength_graded,expected_paths=expected,pending=pending,
        performed_at=stamp(at),new_source_requests=0,original_forecasts_changed=False)


def replay_candidate_batches(batches, candidate_packets, *, method_id, website_source_sha, fallback):
    """Use the one canonical production-selector wrapper, never another ranker.

    Native-only and baseline-fallback hybrids are different complete policies.
    This output is counterfactual evidence, never a public typed-ranking feed.
    """
    require(fallback in ("NATIVE_ONLY", "BASELINE_FALLBACK"), "FALLBACK_POLICY")
    from matchup_strength_study_v1 import replay_counterfactual_boards
    prepared = []; provenance = []
    require(len(batches) == len(candidate_packets), "BATCH_COUNT")
    for batch, packet in zip(batches, candidate_packets):
        board = deepcopy(batch["board"])
        values = {(r["game_id"], r["player_id"], r["category"]):r for r in packet["rows"]}
        require(len(values) == len(packet["rows"]), "DUPLICATE_CANDIDATE_ROW")
        counts = dict(native=0, fallback=0, unavailable=0)
        for player in board["players"]:
            for prop in player.get("props", []):
                record = values.get((player["game_id"], player["id"], prop["key"]))
                if record is not None and record.get("available") and number(record.get("forecast_value")) and record.get("forecast_product") in ("point_mean","point_median","legacy_reference_point"):
                    prop["adj"] = record["forecast_value"]; counts["native"] += 1
                elif fallback == "NATIVE_ONLY":
                    prop["adj"] = None; counts["unavailable"] += 1
                else:
                    counts["fallback"] += 1
        prepared.append(dict(batch, board=board)); provenance.append((values,counts))
    result = replay_counterfactual_boards(prepared, method_id=method_id+"/"+fallback, website_source_sha=website_source_sha)
    for wrapper,(values,counts) in zip(result,provenance):
        wrapper["coverage"] = counts
        attribution = []
        for side in wrapper["ranking"]["picks"].values():
            for pick in side:
                row = values.get((pick["game_id"],pick["player_id"],pick["key"]))
                attribution.append(dict(game_id=pick["game_id"], player_id=pick["player_id"], category=pick["key"], side=pick["direction"], comparison_origin="NATIVE_CANDIDATE" if row is not None and row.get("available") and number(row.get("forecast_value")) else "BASELINE_FALLBACK"))
        wrapper["selection_attribution"] = attribution
        wrapper["native_and_hybrid_not_pooled"] = True
    return result


def _native_get(url, limit):
    require(re.fullmatch(r"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/(?:actions/runs/[1-9][0-9]*|git/commits/[a-f0-9]{40}|contents/output/data/(?:future|teams)\.json\?ref=[a-f0-9]{40})", url), "NATIVE_PREVIEW_ROUTE")
    with urlopen(Request(url, headers={"Accept":"application/vnd.github.raw+json", "User-Agent":"nfl-weekly-reference-v1"}), timeout=25) as response:
        body = response.read(limit+1)
        require(response.status == 200 and len(body) <= limit, "NATIVE_PREVIEW_RESPONSE_CAP")
        return body


def capture_future_provider_reference(root, source_root, published_sha, workflow_run_id, *, fetch=None, now=None):
    """Reissue existing native FUTURE provider points as an honest early shadow.

    Only existing published future/teams bodies are read; no football collector,
    historical-average substitution, matcher or matchup model is run. A real
    completed website workflow and identical immutable body readbacks are required.
    This is a new issue clock for this reissue, never the provider's unknown clock.
    """
    fetch = fetch or _native_get; current = now or live_now
    require(re.fullmatch(r"[a-f0-9]{40}", published_sha) and type(workflow_run_id) is int and workflow_run_id > 0, "NATIVE_PREVIEW_SOURCE")
    future, future_raw = read(source_root, "output/data/future.json")
    teams, teams_raw = read(source_root, "output/data/teams.json")
    run_url = f"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/actions/runs/{workflow_run_id}"
    run = json.loads(fetch(run_url, 128 << 10))
    require(run.get("repository",{}).get("full_name") == "NickNicky19/nicks-expert-nfl-picks" and
            run.get("path", "").split("@")[0] == ".github/workflows/hourly.yml" and run.get("head_branch") == "main" and
            run.get("event") in ("schedule", "workflow_dispatch", "push") and run.get("status") == "completed" and
            run.get("conclusion") == "success" and re.fullmatch(r"[a-f0-9]{40}",run.get("head_sha","")), "NATIVE_PREVIEW_WORKFLOW")
    require(instant(run["created_at"]) <= instant(run["run_started_at"]) <= instant(run["updated_at"]), "NATIVE_PREVIEW_RUN_CLOCKS")
    observed_bound = instant(run["updated_at"])
    commit_url=f"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/git/commits/{published_sha}"
    commit=json.loads(fetch(commit_url,128<<10))
    require(commit.get("sha") == published_sha and [p["sha"]for p in commit.get("parents",[])] == [run["head_sha"]] and
            commit.get("committer",{}).get("name") == "github-actions[bot]" and
            instant(run["created_at"]) <= instant(commit["committer"]["date"]) <= observed_bound,
            "NATIVE_PREVIEW_GENERATED_COMMIT_RUN_BINDING")
    sources = []
    for name, body in (("future",future_raw),("teams",teams_raw)):
        url=f"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/contents/output/data/{name}.json?ref={published_sha}"
        require(fetch(url,LIMIT) == body, "NATIVE_PREVIEW_IMMUTABLE_READBACK")
        sources.append(dict(path=f"output/data/{name}.json", bytes=len(body), sha256=sha(body), immutable_url=url))
    at = current()
    require(at.tzinfo is not None and observed_bound <= at and (at-observed_bound).total_seconds() <= 7200,
            "NATIVE_PREVIEW_SOURCE_AGE")
    require(future["season"] == teams["season"] and type(future["season"]) is int, "NATIVE_PREVIEW_SEASON")
    normalize=lambda x:{"LA":"LAR","WSH":"WAS","JAC":"JAX"}.get(x,x)
    provider_weeks={p["w"] for values in future["players"].values() for p in values if type(p.get("w")) is int}
    all_future_games=[g for g in teams["schedule"] if g.get("state") == "pre" and instant(g["kickoff"]) > at]
    games=[g for g in all_future_games if g.get("w") in provider_weeks]
    require(games, "NATIVE_PREVIEW_NO_FUTURE_GAMES")
    target_week=min(games,key=lambda g:instant(g["kickoff"]))["w"]
    games=[g for g in games if g["w"] == target_week]
    by_team={}
    for g in games:
        require(g["home"] != g["away"] and g["id"] and number(g["w"]), "NATIVE_PREVIEW_EVENT")
        for team in (g["home"],g["away"]):
            key=normalize(team)
            require(key not in by_team, "NATIVE_PREVIEW_AMBIGUOUS_TEAM_EVENT")
            by_team[key]=g
    depth={}
    for team,info in teams["teams"].items():
        for group in info.get("depth",[]):
            if group.get("kind") != "offense": continue
            for row in group.get("rows",[]):
                role=row.get("slot")
                if role not in ("QB","RB","WR","TE"): continue
                for player in row.get("players",[]):
                    if player.get("id"):
                        depth.setdefault(str(player["id"]),set()).add((normalize(team),role,player.get("n")))
    forecasts=[]; excluded=[]; covered=set()
    for pid,projections in sorted(future["players"].items()):
        values=[p for p in projections if p.get("w") == target_week]
        if not values: continue
        if len(values) != 1:
            excluded.append(dict(player_id=pid,reason="DUPLICATE_PROVIDER_PLAYER_WEEK"));continue
        value=values[0]; meta=future.get("meta",{}).get(pid)
        native_depth=depth.get(pid,set())
        role=team=name=None; membership_source=None
        if meta and len(meta)==4 and meta[1] in ("QB","RB","WR","TE") and meta[2]:
            name,role,team,_=meta; team=normalize(team);membership_source="native future.meta"
            if native_depth and any((t,r)!=(team,role) for t,r,_ in native_depth):
                excluded.append(dict(player_id=pid,reason="CONFLICT_CURRENT_MEMBERSHIP"));continue
        elif len(native_depth)==1:
            team,role,name=next(iter(native_depth));membership_source="native teams.offense_depth exact player ID"
        else:
            excluded.append(dict(player_id=pid,reason="MISSING_OR_AMBIGUOUS_SUPPORTED_CURRENT_IDENTITY"));continue
        game=by_team.get(team)
        if game is None:
            excluded.append(dict(player_id=pid,reason="NO_SUPPORTED_UPCOMING_EVENT_FOR_TEAM"));continue
        opponent=normalize(game["away"] if normalize(game["home"])==team else game["home"])
        if normalize(value.get("opp")) != opponent:
            excluded.append(dict(player_id=pid,reason="PROVIDER_OPPONENT_EVENT_MISMATCH"));continue
        covered.add(pid)
        for category in CATEGORIES[:10]:
            if category not in scoring.POSITION_CATEGORIES[role]: continue
            point=scoring.stat_value(category,value.get("st"),projection=True)
            available=number(point)
            forecasts.append(dict(season=future["season"],week=target_week,game_id=game["id"],player_id=pid,name=name,
                team=team,opponent=opponent,position=role,category=category,period="player_game",kickoff_utc=game["kickoff"],
                method_id="WEBSITE_FUTURE_PROVIDER_PREVIEW_REISSUE-v1",forecast_product="provider_native_point_type_unspecified",
                forecast_value=point if available else None,available=available,raw_provider=point if available else None,
                mf=None,mf_n=None,exact_base=point if available else None,base_source="native future provider projection",
                source_observed_not_after=stamp(observed_bound),source_clock_kind="COMPLETED_NATIVE_RUN_UPPER_BOUND_NOT_PROVIDER_PUBLICATION",
                source_component_pointer=f"/players/{pid}/week/{target_week}/st/{category}",membership_source=membership_source,
                extraction="existing scoring.stat_value(projection=True); composites require complete components, not an invented provider aggregate",
                original_provider_issue_at=None,issued_at=stamp(at),line=None,line_from=None,book=None,
                actual_offer=False,selection=None,probability=None,outcome=None,outcome_state="NOT_GRADED"))
    require(any(r["available"] for r in forecasts), "NATIVE_PREVIEW_NO_SUPPORTED_FORECASTS")
    earliest=min(instant(g["kickoff"])for g in games)
    require(at < earliest, "NATIVE_PREVIEW_CROSSED_KICKOFF")
    packet=dict(schema_version="weekly-future-provider-preview-v1",owner="Website",lane="EARLY_ORIGIN_SHADOW",
        product="FUTURE_PROVIDER_PREVIEW_REISSUE/FORECAST_ONLY",executed_code_sha256={"tools/weekly_comparison_v1.py":sha(Path(__file__).read_bytes()),"pull/scoring.py":sha(Path(scoring.__file__).read_bytes())},season=future["season"],week=target_week,
        issued_at=stamp(at),source_observed_not_after=stamp(observed_bound),expires_at=stamp(min(observed_bound+timedelta(hours=2),earliest)),
        source_workflow=dict(id=workflow_run_id,url=run["html_url"],source_code_sha=run["head_sha"],completed_at=run["updated_at"]),
        published_input_commit=published_sha,input_bindings=sources,rows=forecasts,excluded=excluded,
        supported_players=len(covered),available_forecasts=sum(r["available"]for r in forecasts),
        unavailable_forecasts=sum(not r["available"]for r in forecasts),actual_offers=0,selections=0,
        category_states={**{c:"PROVIDER_NUMERICAL_FORECAST_ONLY"for c in CATEGORIES[:10]},
                         "anytime_td":"EVENT_PROBABILITY_NOT_SUPPLIED_BY_FUTURE_PREVIEW", "nick-chart-ppr-v1":"UNSUPPORTED_SCORING_CONTRACT;legacy provider PPR is not substituted"},
        model_comparison="Different horizon/product from matchup-primary and common Wednesday origin; not M3 activation or a matched A/B/C comparison",
        unsupported_earlier_schedule_weeks=sorted({g['w']for g in all_future_games if g['w']<target_week and g['w']not in provider_weeks}),
        participation="Unknown future participation; current OUT, missing rows and depth rank never supply outcomes",primary_activation=False,
        persistence="LOCAL_ISSUE_PENDING_GENUINE_SERVER_PROOF;native input publication is not proof of reissue publication")
    path=f"output/data/weekly-comparison-v1/{future['season']}/w{target_week:02d}/future-provider/{digest(packet)}.json"
    immutable(root,path,packet)
    return dict(state="EARLY_ORIGIN_SHADOW_FORECAST_ONLY_LOCAL_ISSUE",packet_path=path,packet_sha256=digest(packet),
        supported_players=len(covered),available_forecasts=packet["available_forecasts"],unavailable_forecasts=packet["unavailable_forecasts"],
        actual_offers=0,selections=0,issued_at=packet["issued_at"],expires_at=packet["expires_at"],published=False)


def seal_future_provider_reference(root, packet_path, published_sha, *, proof_root, fetch=None, now=None):
    """One immutable own-repository readback; proof stays outside generated output.

    This never changes the early-origin classification or turns forecast-only
    points into picks. The caller must publish the proof through the existing
    run artifact route before claiming that the local proof was delivered.
    """
    fetch = fetch or _get; clock = now or live_now
    packet, body = read(root, packet_path)
    require(packet["schema_version"] == "weekly-future-provider-preview-v1" and re.fullmatch(r"[a-f0-9]{40}", published_sha), "FUTURE_PUBLISHED_IDENTITY")
    require(packet_path == f"output/data/weekly-comparison-v1/{packet['season']}/w{packet['week']:02d}/future-provider/{sha(body)}.json", "FUTURE_PACKET_SCOPE")
    url=f"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/contents/{packet_path}?ref={published_sha}"
    started=clock(); remote,headers=fetch(url,LIMIT); completed=clock()
    require(remote == body, "IMMUTABLE_SERVER_READBACK")
    date=parsedate_to_datetime(headers.get("Date",headers.get("date","")))
    require(date.tzinfo is not None, "SERVER_AWARE_DATE")
    date=date.astimezone(timezone.utc)
    age=float(headers.get("Age",headers.get("age","0")))
    require(number(age) and 0 <= age <= 60 and date <= completed+timedelta(seconds=5) and completed-date <= timedelta(seconds=60) and started <= completed, "SERVER_CLOCK_FRESHNESS")
    upper=date+timedelta(seconds=1)
    require(instant(packet["issued_at"]) <= upper <= completed+timedelta(seconds=6), "PERSISTENCE_CHRONOLOGY")
    before_expiry=upper < instant(packet["expires_at"])
    proof=dict(schema_version="weekly-future-provider-server-proof-v1",packet_sha256=sha(body),published_sha=published_sha,
        server_url=url,server_date=headers.get("Date",headers.get("date")),server_age=age,
        readback_started_at=stamp(started),readback_completed_at=stamp(completed),persistence_not_after_utc=stamp(upper),
        expiry=packet["expires_at"],persisted_before_expiry=before_expiry,
        state="DELIVERED_EARLY_ORIGIN_SHADOW_FORECAST_ONLY" if before_expiry else "READABLE_EXPIRED_FORECAST_ONLY",
        primary_common_comparison=False,recommendation_activation=False,actual_offers=0,selections=0,
        original_packet_unchanged=True,proof_publication="LOCAL_ONLY_UNTIL_EXISTING_RUN_ARTIFACT_UPLOAD")
    Path(proof_root).mkdir(parents=True,exist_ok=True)
    path="FUTURE-SERVER-"+digest(proof)+".json";immutable(proof_root,path,proof)
    return dict(proof_path=path,**proof)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--config", default="config/weekly-comparison-v1.json")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("capture")
    p = sub.add_parser("seal"); p.add_argument("--packet", required=True); p.add_argument("--published-sha", required=True); p.add_argument("--proof-root", required=True)
    p = sub.add_parser("future-preview"); p.add_argument("--source-root", required=True, type=Path); p.add_argument("--published-sha", required=True); p.add_argument("--workflow-run-id",required=True,type=int)
    p = sub.add_parser("seal-future-preview"); p.add_argument("--packet",required=True); p.add_argument("--published-sha",required=True); p.add_argument("--proof-root",required=True)
    p = sub.add_parser("capture-early"); p.add_argument("--source-root",required=True,type=Path); p.add_argument("--source-receipt",required=True)
    sub.add_parser("grade")
    p = sub.add_parser("expected"); p.add_argument("--packet", required=True); p.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if args.command == "capture": result = capture_reference(args.root,args.config)
    elif args.command == "seal": result = seal_reference(args.root,args.packet,args.published_sha,proof_root=args.proof_root)
    elif args.command == "future-preview": result=capture_future_provider_reference(args.root,args.source_root,args.published_sha,args.workflow_run_id)
    elif args.command == "seal-future-preview": result=seal_future_provider_reference(args.root,args.packet,args.published_sha,proof_root=args.proof_root)
    elif args.command == "capture-early": result=capture_early_reference(args.root,args.source_root,source_receipt=read(args.source_root,args.source_receipt)[0],config=args.config)
    elif args.command == "grade":result=grade_saved_references(args.root,args.config)
    else:
        packet,_ = read(args.root,args.packet); result=expected_report(packet); immutable(args.root,args.out,result)
    print(json.dumps(result,sort_keys=True))


if __name__ == "__main__": main()
