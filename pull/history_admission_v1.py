"""Versioned forecast-only admission of retained, source-verified history.

Native caches and grading adjudication remain separate. The retained INT corpus
is partial and selected-case collected; it is not a league-completeness claim.
Production uses a hash-bound first-proven reopening anchor for unchanged exact
bodies and a new observation time for changed bodies. Earlier sensitivity uses
require an explicit diagnostic view.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re

import scoring

VERSION = "verified-history-admission-v1"
ZERO_ONLY_VERSION = VERSION + "-fixed-roster-zero-only"
MEMBERSHIP_VERSION = VERSION + "-event-membership"
INDEX_PATH = "output/data/verified-int-v1/index-v2.json"
INDEX_SHA256 = "89d755d633f6d3e939b997c2ee7cf638c56be8f3f2ad263e0506d3fce58c1164"
ANCHORS_SHA256 = "0c416bafec3dd8a33150814f964323fd3703fea657f24b6a4e758d64c8838c5d"
SKILL = frozenset({"QB", "RB", "WR", "TE"})
ALIASES = {"LA": "LAR", "WSH": "WAS", "JAC": "JAX"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def clock(value):
    if type(value) is not str:
        raise ValueError("HISTORY_EXACT_UTC_CLOCK_REQUIRED")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset().total_seconds() != 0:
        raise ValueError("HISTORY_EXACT_UTC_CLOCK_REQUIRED")
    return result


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def team(value):
    return ALIASES.get(value, value)


def qualified_participation(observation):
    proof = observation.get("participation_evidence")
    if not isinstance(proof, dict): return False
    text = proof.get("reported_text")
    match = re.fullmatch(r"(\d+)[/\-](\d+)", str(text))
    return bool(proof.get("kind") == "official_positive_passing_attempts"
        and type(proof.get("value")) is int and proof["value"] > 0 and match
        and int(match[1]) <= int(match[2]) == proof["value"]
        and proof.get("source_raw_sha256") == observation.get("source_body", {}).get("raw_sha256")
        and re.fullmatch(r"/boxscore/players/\d+/statistics/\d+/athletes/\d+/stats/\d+", str(proof.get("json_pointer"))))


def played(entry):
    if not isinstance(entry, dict):
        return False
    stats = entry.get("stats") or {}
    native = any(type(stats.get(k)) in (int, float) and math.isfinite(stats[k])
                 and stats[k] > 0 for k in ("gp", "off_snp"))
    proof = entry.get("_history_admission_v1", {})
    return native or (proof.get("version") == VERSION and
                      proof.get("participation_state") == "source_verified_played" and
                      bool(proof.get("participation_evidence")))


def source_anchors():
    path=Path(__file__).with_name("history_source_anchors_v1.json")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("HISTORY_SOURCE_ANCHORS_REQUIRED")
    body=path.read_bytes()
    if hashlib.sha256(body).hexdigest()!=ANCHORS_SHA256:
        raise ValueError("HISTORY_SOURCE_ANCHORS_IDENTITY")
    return json.loads(body)


def source_available_at(source, observed_now):
    anchors=source_anchors()
    for known in anchors["membership_sources"]:
        if source["path"]==known["path"] and source["sha256"]==known["sha256"] and source["bytes"]==known["bytes"]:
            return known["first_proven_reopening_at"]
    return observed_now


def _body(root, ref):
    name = ref["path"]
    if not re.fullmatch(r"sources/[a-f0-9]{64}\.json\.gz", name):
        raise ValueError("HISTORY_SOURCE_PATH")
    path = root / name
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 8 << 20:
        raise ValueError("HISTORY_SOURCE_BODY_REQUIRED")
    packed = path.read_bytes()
    if hashlib.sha256(packed).hexdigest() != ref["gzip_SHA256"]:
        raise ValueError("HISTORY_SOURCE_COMPRESSED_HASH")
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as stream:
        raw = stream.read((32 << 20) + 1)
    if len(raw) != ref["raw_bytes"] or len(raw) > 32 << 20 or hashlib.sha256(raw).hexdigest() != ref["raw_SHA256"]:
        raise ValueError("HISTORY_SOURCE_RAW_HASH")
    return json.loads(raw)


def load_retained_int_observations():
    """Revalidate actual bodies before extracting a separate history contract.

    The grading function remains unchanged and returns no history capability.
    This loader independently verifies the source value, positive-attempt participation,
    team/event/period and source-cell bindings. A missing event role remains
    unknown. A hash-bound actual first reopening is a conservative availability
    floor; old observation clocks alone never establish original pregame publication.
    """
    import grade
    grade.verified_int_outcomes()  # Existing frozen 88-case validator, unchanged.
    root = Path(__file__).resolve().parents[1] / "output/data/verified-int-v1"
    path = root / "index-v2.json"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INDEX_SHA256:
        raise ValueError("HISTORY_INDEX_IDENTITY")
    index = json.loads(raw)
    bodies = {}
    observations = []
    seen = set()
    for case in index["cases"]:
        identity = (case["season"], case["week"], case["game_id"], case["player_id"], "pass_int")
        if identity in seen:
            raise ValueError("HISTORY_DUPLICATE_RETAINED_CASE")
        seen.add(identity)
        ref = index["game_sources"][case["game_id"]]
        if ref["raw_SHA256"] not in bodies:
            bodies[ref["raw_SHA256"]] = _body(root, ref)
        body = bodies[ref["raw_SHA256"]]
        match = re.fullmatch(r"/boxscore/players/(\d+)/statistics/(\d+)/athletes/(\d+)/stats/(\d+)", case["source"]["json_pointer"])
        if not match:
            raise ValueError("HISTORY_SOURCE_POINTER")
        ti, si, ai, column = map(int, match.groups())
        tr = body["boxscore"]["players"][ti]
        group = tr["statistics"][si]
        athlete = group["athletes"][ai]
        detail = athlete["athlete"]
        position = (detail.get("position") or {}).get("abbreviation")
        if position != "QB":
            # This does not turn absent role metadata into the case's declared QB.
            role_state = "UNKNOWN_EVENT_POSITION"
        else:
            role_state = "SOURCE_EVENT_POSITION"
        counters = {}
        participation = None
        for label, value in zip(group["labels"], athlete["stats"]):
            if label in ("C/ATT", "C-A") and re.fullmatch(r"\d+[/\-]\d+", str(value)):
                completed, attempted = map(int, re.split(r"[/\-]", str(value)))
                if 0 <= completed <= attempted:
                    counters.update(pass_cmp=completed, pass_att=attempted)
                    if attempted > 0:
                        participation = {"kind": "official_positive_passing_attempts", "value": attempted,
                            "json_pointer": f"/boxscore/players/{ti}/statistics/{si}/athletes/{ai}/stats/{group['labels'].index(label)}",
                            "reported_text": value, "source_raw_sha256": ref["raw_SHA256"]}
            elif label in ("YDS", "TD") and re.fullmatch(r"-?\d+", str(value)):
                counters["pass_yd" if label == "YDS" else "pass_td"] = int(value)
        if not (str(detail["id"]) == case["source"]["espn_athlete_id"]
                and group["name"] == "passing" and group["labels"][column] == "INT"
                and type(athlete["stats"][column]) is str
                and re.fullmatch(r"0|[1-9]\d*", athlete["stats"][column])
                and int(athlete["stats"][column]) == case["verified_value"]
                and team(tr["team"]["abbreviation"]) == team(case["team"])):
            raise ValueError("HISTORY_SOURCE_IDENTITY_OR_VALUE")
        observation = {
            "schema_version": VERSION, "season": case["season"], "season_type": "regular", "week": case["week"],
            "event_id": case["game_id"], "player_id": case["player_id"], "espn_player_id": str(detail["id"]),
            "team": team(case["team"]), "opponent": team(case["opponent"]),
            "position": position if position in SKILL else None, "position_state": role_state,
            "statistic": "pass_int", "value": case["verified_value"], "completed": True,
            "kickoff_utc": case["recorded_kickoff"], "participation_evidence": participation,
            "passing_counters": counters, "source_field": "passing.INT", "source_pointer": case["source"]["json_pointer"],
            "source_body": {"path": INDEX_PATH.rsplit("/", 1)[0] + "/" + ref["path"],
                "raw_sha256": ref["raw_SHA256"], "gzip_sha256": ref["gzip_SHA256"], "raw_bytes": ref["raw_bytes"]},
            "source_observed_at": case["source"]["observed_at_UTC"], "source_revision_at": None,
            "source_publication_at": None, "index_sha256": INDEX_SHA256,
            "identity_publication_limit": "Reviewed stable-ID mapping; original historical predecision roster/availability is not inferred.",
            "evidence_tier": "RETAINED_FINAL_SOURCE_REOPENED_FOR_CURRENT_FORECAST",
            "case_id": case["case_id"],
        }
        observations.append(observation)
    reopened = utc_now()
    anchor = source_anchors()["int_index"]
    if anchor["sha256"] != INDEX_SHA256: raise ValueError("HISTORY_SOURCE_ANCHOR_INDEX")
    for observation in observations:
        observation["available_at"] = max([anchor["first_proven_reopening_at"], observation["source_observed_at"]], key=clock)
        observation["availability_basis"] = "STABLE_FIRST_PROVEN_BODY_REOPENING_AFTER_SOURCE_AND_IDENTITY_VALIDATION"
        observation["observation_id"] = digest(observation)
    return observations, {"schema_version": VERSION, "index_sha256": INDEX_SHA256,
        "validated_cases": len(observations), "explicit_zero_cases": sum(x["value"] == 0 for x in observations),
        "positive_cases": sum(x["value"] > 0 for x in observations), "source_bodies": len(bodies),
        "reopened_at": reopened, "first_verified_available_at": anchor["first_proven_reopening_at"], "source_clock_scope": "Conservative actual availability now; no original W4-W9 backdating.",
        "population_limit": "Selected-case collected partial88; population reporting separately covers native history rows."}


def source_observation_diagnostic(observations):
    """Explicit counterfactual sensitivity view, never accepted by live intake."""
    result = deepcopy(observations)
    for obs in result:
        obs["available_at"] = obs["source_observed_at"]
        obs["availability_basis"] = "ASSUMED_RECORDED_SOURCE_OBSERVATION_WITHOUT_AUTHENTICATED_FIRST_PUBLICATION"
        obs["evidence_tier"] = "COUNTERFACTUAL_SOURCE_VINTAGE_DIAGNOSTIC"
        obs["observation_id"] = digest({k:v for k,v in obs.items() if k != "observation_id"})
    return result


def reconcile_history(weeks_by_key, observations, *, forecast_season, forecast_week, cutoff,
                      zero_only=False, diagnostic=False, allow_new_rows=False):
    """Return a derived view and admission ledger; never mutate native inputs.

    Native known values have precedence. Equal qualified reports corroborate
    once. Contradictions are retained as conflicts and no native value changes.
    Source-only rows require independently positive participation; a zero itself
    cannot establish participation, position or another outcome component.
    """
    when = clock(cutoff)
    view = deepcopy(weeks_by_key)
    records, seen = [], set()
    for raw in observations:
        obs = deepcopy(raw)
        identity = (obs.get("season"), obs.get("week"), obs.get("event_id"), obs.get("player_id"), obs.get("statistic"))
        if identity in seen:
            raise ValueError("HISTORY_DUPLICATE_OBSERVATION")
        seen.add(identity)
        result = {"observation_id": obs.get("observation_id"), "identity": list(identity), "source": obs,
                  "state": None, "native_state": "row_absent", "native_value": None}
        records.append(result)
        if not (obs.get("schema_version") == VERSION and obs.get("season_type") == "regular"
                and type(obs.get("value")) is int and obs["value"] >= 0 and obs.get("statistic") == "pass_int"
                and type(obs.get("completed")) is bool and obs["completed"] is True
                and obs.get("position") in (None, "QB")
                and type(obs.get("season")) is int and type(obs.get("week")) is int and 1 <= obs["week"] <= 18
                and isinstance(obs.get("event_id"), str) and isinstance(obs.get("player_id"), str)
                and isinstance(obs.get("team"), str) and isinstance(obs.get("opponent"), str)
                and obs["team"] != obs["opponent"]):
            result["state"] = "EXCLUDED_VALUE_PERIOD_ROLE_OR_EVENT"; continue
        if obs.get("observation_id") != digest({k:v for k,v in obs.items() if k != "observation_id"}):
            result["state"] = "EXCLUDED_OBSERVATION_BINDING"; continue
        if (obs.get("evidence_tier") == "COUNTERFACTUAL_SOURCE_VINTAGE_DIAGNOSTIC") and not diagnostic:
            result["state"] = "EXCLUDED_DIAGNOSTIC_NOT_LIVE"; continue
        if not (obs["season"] < forecast_season or obs["season"] == forecast_season and obs["week"] < forecast_week):
            result["state"] = "EXCLUDED_NOT_PRIOR_WEEK"; continue
        if clock(obs["available_at"]) > when or clock(obs["source_observed_at"]) > when or clock(obs["kickoff_utc"]) >= when:
            result["state"] = "EXCLUDED_POST_CUTOFF"; continue
        key, pid = (obs["season"], obs["week"]), obs["player_id"]
        rows = view.get(key)
        if rows is None:
            result["state"] = "EXCLUDED_WEEK_UNAVAILABLE"; continue
        entry = rows.get(pid)
        if entry is None:
            if not allow_new_rows or not qualified_participation(obs):
                result["state"] = "EXCLUDED_NATIVE_ROW_UNAVAILABLE"; continue
            entry = rows[pid] = {"team": obs["team"], "opp": obs["opponent"], "stats": {}}
        stats = entry.get("stats")
        if not isinstance(stats, dict):
            result["state"] = "EXCLUDED_INVALID_NATIVE_STATS"; continue
        native = scoring.component(stats, "pass_int")
        presence = stats.get("_presence")
        if isinstance(presence, dict):
            original, context = presence.get("original_row"), presence.get("source_context")
            if not (isinstance(original, dict) and isinstance(context, dict)
                    and str(original.get("player_id")) == pid
                    and (context.get("season"), context.get("week")) == key
                    and team(original.get("team")) == obs["team"]
                    and team(original.get("opponent")) == obs["opponent"]):
                result["state"] = "EXCLUDED_NATIVE_PRESENCE_IDENTITY"; continue
        result.update(native_state=native["state"], native_value=native["value"])
        if entry.get("game_id") is not None and str(entry["game_id"]) != obs["event_id"]:
            result["state"] = "EXCLUDED_NATIVE_GAME_IDENTITY"; continue
        if team(entry.get("team")) != obs["team"] or team(entry.get("opp")) != obs["opponent"]:
            result["state"] = "EXCLUDED_NATIVE_IDENTITY"; continue
        if not played(entry) and not qualified_participation(obs):
            result["state"] = "EXCLUDED_PARTICIPATION_UNKNOWN"; continue
        if (native["value"] is not None and native["value"] != obs["value"]):
            result["state"] = "CONFLICT_NATIVE_KNOWN"
            entry["_history_conflict_v1"]={"version":VERSION,"state":result["state"],"statistic":"pass_int",
                "observation_id":obs["observation_id"],"native_value":native["value"],"supplemental_value":obs["value"],
                "policy":"KEEP_NATIVE_KNOWN_WITHHOLD_CONTRADICTING_SUPPLEMENT"}
            continue
        mismatches = {k: {"native":scoring.component(stats, k)["value"], "source":v}
                      for k,v in obs.get("passing_counters", {}).items()
                      if scoring.component(stats, k)["value"] is not None and scoring.component(stats, k)["value"] != v}
        if mismatches:
            result.update(state="CONFLICT_MATCHING_PASSING_COUNTERS", counter_conflicts=mismatches)
            entry["_history_conflict_v1"]={"version":VERSION,"state":result["state"],"statistic":"pass_int",
                "observation_id":obs["observation_id"],"policy":"WITHHOLD_SUPPLEMENT_PENDING_COUNTER_IDENTITY_REVIEW"}
            continue
        if zero_only and obs["value"] != 0:
            result["state"] = "POSITIVE_CORROBORATION_ONLY" if native["value"] == obs["value"] else "EXCLUDED_ZERO_ONLY_ARM"; continue
        result["state"] = "CORROBORATED_NATIVE_KNOWN" if native["value"] is not None else "SUPPLEMENTAL_KNOWN"
        if native["value"] is None:
            # Only the derived forecast view changes. Native bytes and _presence
            # original-row records remain untouched and are bound in this ledger.
            result["native_stats_sha256"] = digest(stats)
            stats["pass_int"] = obs["value"]
            if isinstance(presence, dict) and "pass_int" in presence.get("invalid_fields", []):
                # Effective copy only: retained native metadata/bytes stay in the
                # source snapshot and this explicit before-state record.
                result["native_presence_before"] = deepcopy(presence)
                presence["invalid_fields"] = [k for k in presence["invalid_fields"] if k != "pass_int"]
        entry["_history_admission_v1"] = {"version": VERSION, "observation_id": obs["observation_id"],
            "event_id": obs["event_id"], "position": obs["position"], "position_state": obs["position_state"],
            "participation_state": "source_verified_played" if qualified_participation(obs) else "native_played",
            "participation_evidence": obs.get("participation_evidence"), "source_raw_sha256": obs["source_body"]["raw_sha256"],
            "available_at": obs["available_at"], "cutoff": cutoff, "state": result["state"]}
    states = Counter(r["state"] for r in records)
    return view, {"schema_version": VERSION, "view_version": ZERO_ONLY_VERSION if zero_only else MEMBERSHIP_VERSION,
        "forecast_season": forecast_season, "forecast_week": forecast_week, "cutoff": cutoff,
        "diagnostic": diagnostic, "states": dict(states), "records": records,
        "native_input_sha256": digest([[list(k),v] for k,v in sorted(weeks_by_key.items())]),
        "derived_input_sha256": digest([[list(k),v] for k,v in sorted(view.items())]),
        "known_values_not_overwritten": True, "partial_supplement_not_league_complete": True}


def population_coverage(weeks, positions, *, season, week):
    """Native-universe reporting, independent of selected bets or winning sides."""
    counts = defaultdict(Counter)
    by_player = defaultdict(lambda: defaultdict(Counter))
    for (s,w), rows in sorted(weeks.items()):
        if s != season or w >= week:
            continue
        for pid, entry in rows.items():
            evidence = entry.get("_history_admission_v1", {})
            membership = entry.get("_history_membership_v1", {})
            membership_conflict=entry.get("_history_membership_conflict_v1")
            pos = None if membership_conflict else membership.get("position") or evidence.get("position") or entry.get("pos") or positions.get(pid)
            role_state = ("retained_event_record" if membership.get("position") else "source_event" if evidence.get("position") else
                          "provider_row_position" if entry.get("pos") else "current_roster_proxy" if positions.get(pid) else "unknown")
            for key, definition in scoring.CATEGORIES.items():
                bucket = counts[key]; player = by_player[pid][key]
                bucket["all_native_universe_rows"] += 1; player["all_native_universe_rows"] += 1
                if membership_conflict:
                    bucket["membership_conflict_rows"]+=1;player["membership_conflict_rows"]+=1
                if pos not in scoring.POSITION_CATEGORIES or key not in scoring.POSITION_CATEGORIES[pos]:
                    bucket["role_excluded_or_unknown"] += 1; player["role_excluded_or_unknown"] += 1; continue
                for out in (bucket, player):
                    out["eligible_rows"] += 1; out["role_"+role_state] += 1
                if not played(entry):
                    bucket["participation_unknown"] += 1; player["participation_unknown"] += 1; continue
                comp = scoring.component(entry["stats"], key) if key not in ("rush_rec_yd","anytime_td","fpts") else {"value":scoring.stat_value(key, entry["stats"])}
                supplemental = key == "pass_int" and evidence.get("state") == "SUPPLEMENTAL_KNOWN"
                state = "supplemental_known" if supplemental else "native_known" if comp["value"] is not None else "still_unknown"
                for out in (bucket, player):
                    out["played_rows"] += 1; out[state] += 1
                    if key == "pass_int" and entry.get("_history_conflict_v1"):
                        out["conflict_rows"] += 1
    return {"schema_version": VERSION, "scope":"All loaded prior-week rows; no selected-bet or outcome-success filter.",
            "categories":{k:dict(v) for k,v in sorted(counts.items())},
            "players":{pid:{k:dict(v) for k,v in sorted(c.items())} for pid,c in sorted(by_player.items())}}


def load_retained_membership(weeks_by_key, *, forecast_season, forecast_week):
    """Native explicit role > retained full-week role > retained archive role.

    Event-bound reported roles help retain old players, but neither a board nor
    today's roster authenticates the original frozen cohort. Conflicting role
    records are withheld. Exact unchanged source bytes retain their first proven
    availability anchor; a new version gets the actual new reopening clock.
    """
    root=Path(__file__).resolve().parents[1]
    candidates=defaultdict(list); sources=[]; exclusions=[]
    for (season,week),native in sorted(weeks_by_key.items()):
        if season!=forecast_season or week>=forecast_week: continue
        for kind,folder,priority in (("retained_full_week_reported_roster","weeks",1),("retained_archive_event_roster","archive",2)):
            path=root/"output/data"/folder/f"{season}_w{week:02d}.json"
            if not path.exists():
                exclusions.append({"season":season,"week":week,"source_kind":kind,"reason":"RETAINED_EVENT_SOURCE_UNAVAILABLE"});continue
            if path.is_symlink() or path.stat().st_size>8<<20: raise ValueError("HISTORY_MEMBERSHIP_SOURCE_SCOPE")
            raw=path.read_bytes();board=json.loads(raw);observed_now=utc_now()
            if (board.get("season"),board.get("week"))!=(season,week):raise ValueError("HISTORY_MEMBERSHIP_PERIOD")
            source={"path":path.relative_to(root).as_posix(),"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
            available=source_available_at(source,observed_now)
            sources.append(dict(source,source_kind=kind,available_at=available,reopened_at=observed_now))
            games=defaultdict(list)
            for game in board.get("games",[]):games[str(game.get("id"))].append(game)
            seen=Counter(str(p.get("id"))for p in board.get("players",[]))
            for i,player in enumerate(board.get("players",[])):
                pid,gid,pos=str(player.get("id")),str(player.get("game_id")),player.get("pos")
                if pid not in native:continue
                if seen[pid]!=1 or pos not in SKILL or len(games.get(gid,[]))!=1:
                    exclusions.append({"season":season,"week":week,"player_id":pid,"source_kind":kind,"reason":"AMBIGUOUS_ID_GAME_OR_POSITION"});continue
                game=games[gid][0];home,away=team(game.get("home")),team(game.get("away"))
                own,opp=team(player.get("team")),team(player.get("opp"));entry=native[pid]
                if not(home and away and home!=away and own in(home,away)and opp==(away if own==home else home)
                    and team(entry.get("team"))==own and team(entry.get("opp"))==opp):
                    exclusions.append({"season":season,"week":week,"player_id":pid,"source_kind":kind,"reason":"EVENT_NATIVE_TEAM_IDENTITY"});continue
                candidates[(season,week,pid)].append({"schema_version":MEMBERSHIP_VERSION,"season":season,"week":week,
                    "player_id":pid,"event_id":gid,"team":own,"opponent":opp,"position":pos,
                    "position_state":"RETAINED_EVENT_POSITION","source":source,"source_kind":kind,"precedence":priority,
                    "source_pointer":f"/players/{i}/pos","reported_generated_at":board.get("saved_at")or board.get("generated_at"),
                    "available_at":available,"historical_role_authenticated":False,"original_issuance_authenticated":False,
                    "role_scope":"Event-bound reported roster role. Full-week view derives roster at generation; neither source authenticates original historical cohort."})
        for pid,entry in native.items():
            pos=entry.get("pos");meta=(entry.get("stats")or{}).get("_presence",{})
            original,context=meta.get("original_row",{}),meta.get("source_context",{})
            if not(pos in SKILL and original.get("position")==pos and str(original.get("player_id"))==pid
                and(context.get("season"),context.get("week"))==(season,week)):continue
            cache=root/"data/cache/stat-keys-presence-strict-v3"/f"stats_{season}_{week:02d}.json"
            if not cache.is_file()or cache.is_symlink():continue
            cache_raw=cache.read_bytes()
            if json.loads(cache_raw).get(pid)!=entry:continue
            source={"path":cache.relative_to(root).as_posix(),"sha256":hashlib.sha256(cache_raw).hexdigest(),"bytes":len(cache_raw)}
            candidates[(season,week,pid)].append({"schema_version":MEMBERSHIP_VERSION,"season":season,"week":week,"player_id":pid,
                "event_id":str(entry["game_id"])if entry.get("game_id")is not None else None,"team":team(entry.get("team")),"opponent":team(entry.get("opp")),
                "position":pos,"position_state":"RETAINED_EVENT_POSITION","source":source,"source_kind":"native_week_row_explicit_position",
                "precedence":0,"source_pointer":f"/{pid}/pos","available_at":context.get("observed_at_utc")or source_available_at(source,utc_now()),
                "historical_role_authenticated":False,"original_issuance_authenticated":False,
                "role_scope":"Explicit provider period-row position, not an inferred missing role or original issuance proof."})
    records=[];conflicts=[]
    for key,rows in sorted(candidates.items()):
        for candidate in rows:candidate["record_id"]=digest(candidate)
        roles={r["position"]for r in rows};events={r["event_id"]for r in rows if r["event_id"]}
        if len(roles)>1 or len(events)>1:
            conflicts.append({"key":list(key),"reason":"CONFLICT_RETAINED_ROLE_OR_EVENT","records":rows});continue
        preferred=min(rows,key=lambda r:r["precedence"])
        picked=deepcopy(preferred)
        picked.pop("record_id",None)
        picked["corroborating_sources"]=[r["source"]for r in rows if r is not preferred]
        # Keep earlier alternatives even when today's preferred record was
        # unavailable at the requested origin. Admission filters before any
        # conflict or precedence decision; outcomes never choose the role.
        picked["candidate_records"]=deepcopy(rows)
        picked["record_id"]=digest(picked);records.append(picked)
    return records,{"schema_version":MEMBERSHIP_VERSION,"reopened_at":utc_now(),"records":len(records),"sources":sources,
        "exclusions":exclusions,"conflicts":conflicts,"precedence":["native explicit period position","retained full-week reported role","retained archive reported role"],
        "scope":"All native prior-week players; no selection-success filter. Reported historical role is distinct from original-cohort authentication."}


def apply_membership(weeks_by_key, records, *, cutoff, forecast_season, forecast_week, conflicts=()):
    view = deepcopy(weeks_by_key); admitted=[]; excluded=[]; seen=set();groups=defaultdict(list)
    def binding_valid(record):
        return record.get("record_id")==digest({k:v for k,v in record.items()if k!="record_id"})
    def consider(record):
        key=record.get("season"),record.get("week"),record.get("player_id")
        if not (binding_valid(record)and record.get("schema_version")==MEMBERSHIP_VERSION
                and record.get("position_state")=="RETAINED_EVENT_POSITION"and record.get("position")in SKILL
                and record.get("season")==forecast_season and type(record.get("week"))is int
                and 1<=record["week"]<forecast_week and clock(record["available_at"])<=clock(cutoff)):
            excluded.append({"key":list(key),"reason":"MEMBERSHIP_BINDING_PERIOD_OR_CLOCK"});return
        row=view.get(key[:2],{}).get(key[2])
        if not row or team(row.get("team"))!=record["team"]or team(row.get("opp"))!=record["opponent"]:
            excluded.append({"key":list(key),"reason":"MEMBERSHIP_NATIVE_IDENTITY"});return
        if record["record_id"]not in {r["record_id"]for r in groups[key]}:groups[key].append(record)
    # A conflict in the latest complete source set is only an origin-specific
    # conflict when at least two contradictory records were eligible then.
    for conflict in conflicts:
        for record in conflict["records"]:consider(record)
    for record in records:
        key = record.get("season"),record.get("week"),record.get("player_id")
        if key in seen: raise ValueError("HISTORY_MEMBERSHIP_DUPLICATE")
        seen.add(key)
        if not binding_valid(record):
            excluded.append({"key":list(key),"reason":"MEMBERSHIP_BINDING_PERIOD_OR_CLOCK"}); continue
        for candidate in record.get("candidate_records",[record]):consider(candidate)
    withheld=[]
    for key,eligible in sorted(groups.items()):
        row=view[key[:2]][key[2]]
        roles={r["position"]for r in eligible};events={r.get("event_id")for r in eligible if r.get("event_id")}
        if len(roles)>1 or len(events)>1:
            evidence={"key":list(key),"reason":"CONFLICT_RETAINED_ROLE_OR_EVENT","records":eligible}
            row["_history_membership_conflict_v1"]={"schema_version":MEMBERSHIP_VERSION,
                "reason":evidence["reason"],"evidence_sha256":digest(evidence),
                "policy":"WITHHOLD_CONFLICTING_PEER_ROLE_NO_CURRENT_ROSTER_OVERRIDE"}
            withheld.append(list(key));continue
        preferred=min(eligible,key=lambda r:r.get("precedence",100))
        chosen={k:deepcopy(v)for k,v in preferred.items()if k not in("record_id","candidate_records","corroborating_sources")}
        chosen["corroborating_sources"]=[r["source"]for r in eligible if r is not preferred and "source"in r]
        chosen["record_id"]=digest(chosen)
        row["_history_membership_v1"]=chosen;admitted.append(chosen["record_id"])
    return view,{"schema_version":MEMBERSHIP_VERSION,"admitted":len(admitted),"record_ids":admitted,"excluded":excluded,"conflict_keys":withheld,
        "current_roster_proxy_limit":"Rows without qualified retained position remain explicitly proxy/unknown; current roster is never described as historical authentication."}


def _immutable(path, body):
    """Write-once bytes with collision verification; no original is replaced."""
    import os
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as stream:
            stream.write(body); stream.flush(); os.fsync(stream.fileno())
    except FileExistsError:
        if path.is_symlink() or path.read_bytes() != body:
            raise ValueError("HISTORY_IMMUTABLE_ASSET_COLLISION")
    # File + directory persistence is necessary; backing-store survival still
    # requires the existing publication/retention route, not a local receipt.
    fd = os.open(path.parent, os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)


def _reopen_bound(root, binding, *, maximum, error):
    """Reopen only bounded regular assets inside the declared repository root."""
    root=Path(root).resolve()
    name=binding.get("path")
    if not isinstance(name,str) or not name or Path(name).is_absolute() or ".." in Path(name).parts:
        raise ValueError(error)
    path=root/name
    if any(parent.is_symlink() for parent in [path,*path.parents] if parent!=root and root in parent.parents):
        raise ValueError(error)
    if not path.is_file() or path.stat().st_size>maximum or type(binding.get("bytes"))is not int:
        raise ValueError(error)
    raw=path.read_bytes()
    if len(raw)!=binding["bytes"] or hashlib.sha256(raw).hexdigest()!=binding.get("sha256"):
        raise ValueError(error)
    return raw


def retain_json(root, folder, value, *, compress=False):
    root = Path(root)
    raw = canonical(value) + b"\n"
    body = gzip.compress(raw, mtime=0) if compress else raw
    name = hashlib.sha256(body).hexdigest() + (".json.gz" if compress else ".json")
    path = root / folder / name
    _immutable(path, body)
    return {"path":path.relative_to(root).as_posix(),"sha256":hashlib.sha256(body).hexdigest(),"bytes":len(body),
            **({"raw_sha256":hashlib.sha256(raw).hexdigest(),"raw_bytes":len(raw)} if compress else {})}


def retain_native_cache_version(root, path):
    """Retain the exact old native encoding before the owned normal refresh."""
    root,path=Path(root).resolve(),Path(path)
    if path.is_symlink()or not path.is_file()or path.stat().st_size>8<<20:
        raise ValueError("HISTORY_ORIGINAL_NATIVE_CACHE_REQUIRED")
    raw=path.read_bytes();json.loads(raw)
    sha=hashlib.sha256(raw).hexdigest()
    target=root/"data/history-admission-v1/inputs"/(sha+".json")
    _immutable(target,raw)
    return {"path":target.relative_to(root).as_posix(),"sha256":sha,"bytes":len(raw),
        "kind":"EXACT_PRE_REFRESH_NATIVE_CACHE_BYTES","original_path":path.relative_to(root).as_posix()}


def capture_feature_inputs(root, native, derived, *, season, week, cutoff, source_validation,
                           admission_audit, membership_audit, membership_sources, positions):
    """One immutable shared snapshot per distinct input body, small factor refs."""
    sources=[]
    for key in sorted(native):
        s,w=key
        if s != season or w >= week: continue
        before, after = native[key], derived[key]
        original = retain_json(root, "data/history-admission-v1/inputs", before, compress=True)
        corrected = original if before == after else retain_json(root, "data/history-admission-v1/inputs", after, compress=True)
        sources.append({"season":s,"week":w,"native":original,"derived":corrected})
    coverage = population_coverage(derived, positions, season=season,week=week)
    manifest={"schema_version":VERSION,"view_version":MEMBERSHIP_VERSION,"forecast_season":season,"forecast_week":week,
        "cutoff":cutoff,"history_window":"same-season prior weeks only for factors/target averages",
        "source_index_sha256":INDEX_SHA256,"source_validation":source_validation,
        "weekly_inputs":sources,"admission":admission_audit,"membership":membership_audit,
        "membership_sources":membership_sources,"coverage":coverage,
        "current_role_proxy":{"positions":positions,"sha256":digest(positions),
            "scope":"Explicit fallback/query-time roster map, not authenticated historical membership. Retained event-role records take precedence; conflicts are withheld."},
        "native_cache_mutations":0,"grading_changes":0,"not_original_historical_issuance":True}
    return retain_json(root,"data/history-admission-v1/inputs",manifest),coverage


def reopen_feature_inputs(root, binding):
    raw=_reopen_bound(root,binding,maximum=16<<20,error="HISTORY_FEATURE_MANIFEST_BINDING")
    manifest=json.loads(raw); view={}
    if manifest.get("schema_version")!=VERSION or manifest.get("view_version")!=MEMBERSHIP_VERSION:
        raise ValueError("HISTORY_FEATURE_MANIFEST_VERSION")
    proxy=manifest.get("current_role_proxy",{})
    if not isinstance(proxy.get("positions"),dict) or digest(proxy["positions"])!=proxy.get("sha256"):
        raise ValueError("HISTORY_FEATURE_ROLE_PROXY_BINDING")
    for item in manifest["weekly_inputs"]:
        key=item["season"],item["week"]
        if key in view or key[0]!=manifest["forecast_season"] or not 1<=key[1]<manifest["forecast_week"]:
            raise ValueError("HISTORY_FEATURE_INPUT_PERIOD")
        desc=item["derived"]
        packed=_reopen_bound(root,desc,maximum=8<<20,error="HISTORY_FEATURE_INPUT_BINDING")
        with gzip.GzipFile(fileobj=io.BytesIO(packed)) as stream: body=stream.read((32<<20)+1)
        if len(body)>32<<20 or len(body)!=desc["raw_bytes"] or hashlib.sha256(body).hexdigest()!=desc["raw_sha256"]:
            raise ValueError("HISTORY_FEATURE_DECODED_BINDING")
        view[key]=json.loads(body)
    return view,manifest
