"""Read-only, source-bound context sidecars. No fitted effects or forecast changes.

CLI: python context_evidence.py request.json --root PATH --output result.json
The request supplies cutoff_utc, event, sources, weather (optional), injury_facts
and appearances. Raw sources must already exist under root. Nothing is fetched.
Source age and weather-window policies are explicit inputs, not tuned constants.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

VERSION = "website-context-evidence-v2"
STATES = {"open", "closed", "fixed_open_air", "fixed_cover_open_sides",
          "retractable_unknown", "unknown"}
IDENTITY = ("game_id", "player_id", "season", "week")


class EvidenceError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def clock(value):
    require(isinstance(value, str), "UTC_CLOCK_REQUIRED")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise EvidenceError("INVALID_CLOCK") from exc
    require(result.tzinfo is not None and result.utcoffset() == timedelta(0), "UTC_CLOCK_REQUIRED")
    return result


def period_clock(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise EvidenceError("INVALID_VALID_TIME") from exc
    require(result.tzinfo is not None, "VALID_TIME_ZONE_REQUIRED")
    return result.astimezone(timezone.utc)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def reopen(desc, root):
    root = Path(root).resolve()
    require(isinstance(desc.get("path"), str), "SOURCE_PATH_REQUIRED")
    path = root / desc["path"]
    require(not path.is_symlink() and path.resolve().is_relative_to(root), "SOURCE_PATH_ESCAPE")
    require(path.is_file() and path.stat().st_size <= 40 * 1024 * 1024, "SOURCE_SIZE_LIMIT")
    raw = path.read_bytes()
    require(digest(raw) == desc.get("sha256"), "SOURCE_HASH_MISMATCH")
    size = desc.get("bytes", desc.get("size"))
    require(type(size) is int and len(raw) == size, "SOURCE_SIZE_MISMATCH")
    if "bytes" in desc and "size" in desc:
        require(desc["bytes"] == desc["size"], "SOURCE_SIZE_CONFLICT")
    return raw


def source_receipt(desc, root, cutoff_utc, max_age_seconds):
    """A publication date alone never proves retained pre-cutoff availability."""
    require(type(max_age_seconds) in (int, float) and math.isfinite(max_age_seconds) and max_age_seconds >= 0, "AGE_POLICY_REQUIRED")
    raw = reopen(desc, root)
    url = urlsplit(desc.get("url", ""))
    require(url.scheme == "https" and url.hostname and not url.username, "HTTPS_SOURCE_REQUIRED")
    observed, cutoff = clock(desc["captured_at"]), clock(cutoff_utc)
    first = observed
    anchor = desc.get("first_capture_anchor")
    if anchor:
        record = json.loads(reopen(anchor, root))
        require(record.get("source_sha256") == desc["sha256"] and record.get("url") == desc["url"], "ANCHOR_SOURCE_MISMATCH")
        first = clock(record["captured_at"])
        require(first <= observed, "ANCHOR_AFTER_CAPTURE")
    if desc.get("available_at") is not None:
        require(clock(desc["available_at"]) == first, "UNPROVEN_AVAILABILITY_CLOCK")
    source_dates = [clock(desc[k]) for k in ("published_at", "updated_at") if desc.get(k)]
    require(all(t <= observed for t in source_dates), "SOURCE_CLOCK_AFTER_CAPTURE")
    require(all(t <= first for t in source_dates), "SOURCE_CLOCK_AFTER_FIRST_OBSERVATION")
    age_anchor = max(source_dates) if source_dates else first
    age = (cutoff - age_anchor).total_seconds()
    status = "POST_CUTOFF" if first > cutoff else "STALE" if age > max_age_seconds else "ELIGIBLE"
    return {"source_id": desc.get("source_id"), "url": desc["url"], "path": desc["path"],
            "sha256": desc["sha256"], "bytes": len(raw), "captured_at": desc["captured_at"],
            "available_not_after": first.isoformat(), "status": status,
            "age_seconds": age, "age_basis": "SOURCE_CLOCK" if source_dates else "RETAINED_CAPTURE_ONLY",
            "publication_time": desc.get("published_at"), "update_time": desc.get("updated_at"),
            "anchor_receipt": anchor, "clock_authentication": "RETAINED_TIMESTAMP_CLAIM; independent capture/server proof checked separately",
            "source_authenticity": "NOT_ESTABLISHED_BY_HASH_CHECK",
            "representation": desc.get("representation", "RETAINED_BODY"),
            "derivation": desc.get("derivation")}, raw


def number(value, *, minimum=None, maximum=None):
    if value is None:
        return {"state": "UNKNOWN", "value": None}
    valid = type(value) in (int, float) and math.isfinite(value)
    valid = valid and (minimum is None or value >= minimum) and (maximum is None or value <= maximum)
    return {"state": "KNOWN" if valid else "INVALID", "value": value if valid else None}


def pointer(body, path):
    require(isinstance(path, str) and path.startswith("/"), "JSON_POINTER_REQUIRED")
    value = body
    try:
        for segment in path[1:].split("/"):
            segment = segment.replace("~1", "/").replace("~0", "~")
            value = value[int(segment)] if isinstance(value, list) else value[segment]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise EvidenceError("SOURCE_POINTER_UNRESOLVED") from exc
    return value


def bound_fact(fact, sources):
    """Machine verification for JSON facts; PDF interpretation needs separate review."""
    require(fact.get("source_id") in sources, "FACT_SOURCE_UNKNOWN")
    receipt, raw = sources[fact["source_id"]]
    require(receipt["status"] == "ELIGIBLE", "FACT_SOURCE_INELIGIBLE")
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise EvidenceError("NON_JSON_FACT_REQUIRES_SEPARATE_SOURCE_REVIEW") from exc
    values, bindings = fact.get("values", {}), fact.get("bindings", {})
    require(values and set(values) == set(bindings), "FACT_BINDING_COVERAGE")
    for key, value in values.items():
        require(canonical(pointer(body, bindings[key])) == canonical(value), "FACT_VALUE_MISMATCH:" + key)
    derived = receipt["representation"].startswith("DERIVED")
    return dict(values=values, source_sha256=receipt["sha256"], bindings=bindings,
                availability=receipt["available_not_after"],
                verification="EXACT_JSON_FIELDS_OF_DERIVED_ANNOTATION" if derived else "EXACT_JSON_FIELDS",
                derivation=receipt.get("derivation"),
                interpretation="MANUAL_SOURCE_REVIEW_ASSERTION; original-source reopening is separate" if derived else "SOURCE_REPORTED_FACT; authenticity and causal interpretation require separate review")


def verified_actuals(record, event, repo):
    binding = (record.get("actuals_binding") or {}).get("website_source")
    if repo is None or not binding:
        return "SOURCE_NOT_REOPENED", None
    commit = binding["commit"]
    require(re.fullmatch(r"[a-f0-9]{40}", commit), "IMMUTABLE_COMMIT_REQUIRED")
    path = f"output/data/weeks/{event['season']}_w{event['week']:02d}.json"
    require(binding["path"] == path and re.fullmatch(r"/players/[0-9]+", binding["pointer"]), "WEEK_PLAYER_PATH_REQUIRED")
    raw = subprocess.check_output(["git", "-C", str(repo), "show", f"{commit}:{path}"])
    require(digest(raw) == binding["raw_sha256"], "ACTUALS_BODY_HASH")
    body = json.loads(raw)
    row = pointer(body, binding["pointer"])
    require(all(record[k] == event[k] for k in ("season", "week", "game_id")) and
            (body["season"], body["week"]) == (event["season"], event["week"]), "ACTUALS_PERIOD")
    require(row["id"] == record["player_id"] and row["game_id"] == event["game_id"] and
            {row["team"], row["opp"]} == {event["home_team"], event["away_team"]} and
            row["team"] == record["actuals_binding"]["team"], "ACTUALS_PLAYER_EVENT_TEAM")
    identity = record["actuals_binding"]
    require(identity.get("sleeper_player_id") == row["id"] and identity.get("game_id") == row["game_id"], "ACTUALS_SOURCE_IDENTITY")
    for key, value in record["actuals"].items():
        require(key in row["st"] and number(value)["state"] == "KNOWN" and
                number(row["st"][key])["state"] == "KNOWN" and value == row["st"][key], "ACTUALS_FIELD_MISMATCH:" + key)
    return "REOPENED_WEBSITE_OBSERVATION_ONLY", record["actuals"]


def appearance(record, sources, event, repo):
    """No actual is changed, no observation is automatically removed."""
    require(all(k in record for k in IDENTITY), "APPEARANCE_IDENTITY_REQUIRED")
    actuals = record.get("actuals", {})
    snaps, total = number(actuals.get("off_snp"), minimum=0), number(actuals.get("tm_off_snp"), minimum=0)
    share, flags = None, []
    for count in (snaps, total):
        if count["state"] == "KNOWN" and int(count["value"]) != count["value"]:
            count["state"], count["value"] = "INVALID", None
            if "NONINTEGER_SNAP_COUNT" not in flags:
                flags.append("NONINTEGER_SNAP_COUNT")
    threshold = record.get("diagnostic_snap_share_below", 0.5)
    require(type(threshold) in (int, float) and 0 <= threshold <= 1, "DIAGNOSTIC_THRESHOLD_INVALID")
    if snaps["state"] == total["state"] == "KNOWN" and total["value"] > 0:
        if snaps["value"] > total["value"]:
            flags.append("SNAP_DEFINITION_OR_IDENTITY_CONFLICT")
        else:
            share = snaps["value"] / total["value"]
            if share < threshold:
                flags.append("LOW_SNAP_EXPOSURE_REVIEW_ONLY")
    else:
        flags.append("SNAP_EXPOSURE_UNKNOWN")
    exit_fact = None
    if record.get("exit_evidence"):
        exit_fact = bound_fact(record["exit_evidence"], sources)
        values = exit_fact["values"]
        require(all(values.get(k) == record[k] for k in IDENTITY), "EXIT_IDENTITY_MISMATCH")
        require(values.get("kind") == "injury_exit" and values.get("exit_status") in {"left_game", "did_not_return"}, "EXIT_FACT_REQUIRED")
        flags.append("SOURCE_BOUND_REPORTED_INJURY_EXIT")
    admission, checked = verified_actuals(record, event, repo)
    return {**{k: record[k] for k in IDENTITY}, "actuals": checked, "claimed_actuals": actuals, "actuals_admission": admission, "snap_share": share,
            "flags": flags, "injury_exit": exit_fact, "automatic_exclusion": False,
            "actuals_binding": record.get("actuals_binding"), "diagnostic_snap_share_below": threshold,
            "actuals_changed": False, "meaning": "DIAGNOSTIC_ONLY; low exposure does not prove injury"}


def wind(value):
    if value is None:
        return {"state": "UNKNOWN", "raw": None, "metres_per_second": None}
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)(?:\s+to\s+(\d+(?:\.\d+)?))?\s*(mph|km/h|kph|m/s|kt|knots)\s*", str(value), re.I)
    if not match:
        return {"state": "UNSUPPORTED_FORMAT", "raw": value, "metres_per_second": None}
    low, high = float(match[1]), float(match[2] or match[1])
    require(low <= high, "WIND_RANGE_REVERSED")
    scale = {"mph": 0.44704, "km/h": 1/3.6, "kph": 1/3.6, "m/s": 1, "kt": 0.514444, "knots": 0.514444}[match[3].lower()]
    return {"state": "KNOWN", "raw": value, "metres_per_second": [low * scale, high * scale]}


def quantity(item, allowed_units, minimum=None, maximum=None):
    if not isinstance(item, dict):
        return {"state": "UNKNOWN", "value": None, "unit": None}
    unit = item.get("unitCode", item.get("uom"))
    result = number(item.get("value"), minimum=minimum, maximum=maximum)
    if result["state"] == "KNOWN" and unit not in allowed_units:
        result = {"state": "UNSUPPORTED_UNIT", "value": None}
    return dict(result, unit=unit)


def interval(value):
    require(isinstance(value, str) and "/" in value, "VALID_INTERVAL_REQUIRED")
    first, second = value.split("/", 1)
    start = period_clock(first)
    if second.startswith("P"):
        m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?", second)
        require(m is not None and any(m.groups()), "UNSUPPORTED_DURATION")
        d, h, minute, sec = [float(v or 0) for v in m.groups()]
        end = start + timedelta(days=d, hours=h, minutes=minute, seconds=sec)
    else:
        end = period_clock(second)
    require(end > start, "EMPTY_VALID_INTERVAL")
    return start, end


def weather(event, spec, sources, cutoff_utc):
    start, end = clock(event["kickoff_utc"]), clock(spec["valid_until_utc"])
    require(end > start, "WEATHER_WINDOW_REQUIRED")
    require(clock(cutoff_utc) < start, "WEATHER_PRE_GAME_CUTOFF_REQUIRED")
    require(spec.get("roof_state", "unknown") in STATES, "ROOF_STATE_INVALID")
    roof = spec.get("roof_state", "unknown")
    # A caller-provided roof label remains unverified unless its fact is bound.
    roof_fact = bound_fact(spec["roof_evidence"], sources) if spec.get("roof_evidence") else None
    if roof_fact:
        require(roof_fact["values"].get("venue_id") == event["venue_id"] and roof_fact["values"].get("roof_state") == roof, "ROOF_IDENTITY_MISMATCH")
        if roof in {"open", "closed"}:
            require(roof_fact["values"].get("game_id") == event["game_id"], "ROOF_GAME_IDENTITY_REQUIRED")
    exposure = "UNKNOWN_FIELD_EXPOSURE" if not roof_fact else "CLOSED_ROOF_OUTDOOR_WIND_NOT_DIRECTLY_APPLICABLE" if roof == "closed" else "OPEN_AIR_CONTEXT" if roof in {"open", "fixed_open_air"} else "UNMODELED_FIELD_EXPOSURE"
    receipt, raw = sources[spec["hourly_source_id"]]
    point_receipt, point_raw = sources[spec["points_source_id"]]
    require(all(urlsplit(r["url"]).hostname == "api.weather.gov" for r in (receipt, point_receipt)), "NWS_ENDPOINT_REQUIRED")
    points, body = json.loads(point_raw), json.loads(raw)
    coords = points.get("geometry", {}).get("coordinates")
    require(isinstance(coords, list) and len(coords) == 2 and all(type(x) in (int, float) for x in coords), "POINT_LOCATION_REQUIRED")
    require(abs(coords[0] - event["longitude"]) <= 0.0001 and abs(coords[1] - event["latitude"]) <= 0.0001, "WEATHER_LOCATION_MISMATCH")
    require(points.get("properties", {}).get("forecastHourly") == receipt["url"], "FORECAST_LOCATION_LINK_MISMATCH")
    props, periods = body.get("properties", {}), []
    updated = props.get("updateTime") or props.get("generatedAt")
    require(updated is not None, "FORECAST_UPDATE_CLOCK_REQUIRED")
    age = (clock(cutoff_utc) - period_clock(updated)).total_seconds()
    for key in ("generatedAt", "updateTime"):
        if props.get(key):
            require(period_clock(props[key]) <= clock(receipt["available_not_after"]), "FORECAST_REVISION_AFTER_FIRST_CAPTURE")
    max_age = spec["max_forecast_age_seconds"]
    require(type(max_age) in (int, float) and math.isfinite(max_age) and max_age >= 0, "FORECAST_AGE_POLICY_REQUIRED")
    eligible = all(r["status"] == "ELIGIBLE" for r in (receipt, point_receipt)) and 0 <= age <= max_age
    for i, p in enumerate(props.get("periods", [])):
        a, z = period_clock(p["startTime"]), period_clock(p["endTime"])
        require(z > a, "EMPTY_HOURLY_PERIOD")
        if a >= end or z <= start:
            continue
        t = number(p.get("temperature"));unit = p.get("temperatureUnit")
        c = t["value"] if unit == "C" else (t["value"] - 32) * 5/9 if unit == "F" and t["state"] == "KNOWN" else None
        if t["state"] == "KNOWN" and unit not in {"C", "F"}:
            t = dict(t, state="UNSUPPORTED_UNIT")
        periods.append({"source_pointer": f"/properties/periods/{i}", "start": p["startTime"], "end": p["endTime"],
                        "temperature": dict(t, unit=unit, celsius=c), "wind": wind(p.get("windSpeed")),
                        "wind_direction": p.get("windDirection"), "precipitation_probability": quantity(p.get("probabilityOfPrecipitation"), {"wmoUnit:percent"}, 0, 100),
                        "conditions": p.get("shortForecast")})
    coverage = start
    previous_end = None
    for p in sorted(periods, key=lambda p: period_clock(p["start"])):
        a, z = period_clock(p["start"]), period_clock(p["end"])
        require(previous_end is None or a >= previous_end, "OVERLAPPING_HOURLY_PERIODS")
        previous_end = z
        if a > coverage:
            break
        coverage = max(coverage, z)
    grid = {}
    if spec.get("grid_source_id"):
        gr, gb = sources[spec["grid_source_id"]]
        require(urlsplit(gr["url"]).hostname == "api.weather.gov", "NWS_ENDPOINT_REQUIRED")
        require(points.get("properties", {}).get("forecastGridData") == gr["url"], "GRID_LOCATION_LINK_MISMATCH")
        gp = json.loads(gb).get("properties", {})
        identifiers = ("gridId", "gridX", "gridY")
        grid_identity_known = all(k in gp and k in points.get("properties", {}) for k in identifiers)
        if grid_identity_known:
            require(all(gp[k] == points["properties"][k] for k in identifiers), "GRID_BODY_IDENTITY_MISMATCH")
        gu = gp.get("updateTime")
        for key in ("generatedAt", "updateTime"):
            if gp.get(key):
                require(period_clock(gp[key]) <= clock(gr["available_not_after"]), "GRID_REVISION_AFTER_FIRST_CAPTURE")
        grid_age = (clock(cutoff_utc) - period_clock(gu)).total_seconds() if gu else None
        grid_eligible = grid_identity_known and gr["status"] == "ELIGIBLE" and grid_age is not None and 0 <= grid_age <= max_age
        for key, units in {"windGust": {"wmoUnit:km_h-1", "wmoUnit:m_s-1"}, "quantitativePrecipitation": {"wmoUnit:mm"}, "probabilityOfPrecipitation": {"wmoUnit:percent"}}.items():
            series = gp.get(key) or {};selected = []
            for i, row in enumerate(series.get("values", [])):
                a, z = interval(row["validTime"])
                if a < end and z > start:
                    selected.append(dict(quantity(dict(row, uom=series.get("uom")), units, 0, 100 if key == "probabilityOfPrecipitation" else None), valid_time=row["validTime"], source_pointer=f"/properties/{key}/values/{i}"))
            grid[key] = {"source_eligible": grid_eligible, "source_age_seconds": grid_age,
                         "grid_body_identity": "MATCHED" if grid_identity_known else "UNKNOWN",
                         "source_sha256": gr["sha256"], "values": selected, "aggregation": "NONE; interval precipitation is not an hourly rate"}
    return {"status": "ELIGIBLE_CONTEXT" if eligible and coverage >= end else "INELIGIBLE_OR_INCOMPLETE_CONTEXT",
            "periods": periods, "grid": grid, "forecast_updated_at": updated, "source_age_seconds": age,
            "full_window_covered": coverage >= end, "roof_state": roof, "roof_evidence": roof_fact,
            "field_exposure": exposure, "outdoor_values_zeroed": False,
            "coordinate_scope": "Matched NWS requested point; caller venue coordinate identity retained separately",
            "hourly_source_sha256": receipt["sha256"], "points_source_sha256": point_receipt["sha256"]}


def relationship(claim, injured, target, event):
    if not target:
        return None
    needed = ("player_id", "team", "position", "game_id", "season", "week")
    require(all(k in target and k in injured for k in needed), "INJURY_TARGET_FIELDS")
    teams = {event["home_team"], event["away_team"]}
    require(all(t["team"] in teams and all(t[k] == event[k] for k in ("game_id","season","week"))
                for t in (target, injured)), "INJURY_TARGET_EVENT_TEAM")
    same = target["team"] == injured["team"]
    own = target["player_id"] == injured["player_id"]
    role = injured["position"]
    ok = {"own_player": same and own and target["position"] == role, "teammate": same and not own,
          "quarterback": same and not own and role == "QB",
          "offensive_line": same and not own and role in {"LT","RT","OT","G","OG","LG","RG","C","OL","T"},
          "defender": not same and not own and role in {"DE","DT","NT","DL","LB","OLB","ILB","CB","DB","S","FS","SS","EDGE"}}
    require(ok.get(claim), "INJURY_RELATION_CONFLICT")
    return claim


def build_sidecar(request, root, *, repo=None):
    cutoff, event = request["cutoff_utc"], request["event"]
    clock(cutoff);clock(event["kickoff_utc"])
    require(event["home_team"] != event["away_team"], "TEAM_IDENTITY_CONFLICT")
    require(event.get("neutral_site") is None or type(event["neutral_site"]) is bool, "NEUTRAL_SITE_STATE")
    sources = {}
    for source_id, desc in request["sources"].items():
        sources[source_id] = source_receipt(dict(desc, source_id=source_id), root, cutoff, desc["max_age_seconds"])
    event_fact = bound_fact(request["event_evidence"], sources) if request.get("event_evidence") else None
    if event_fact:
        require(all(event_fact["values"].get(k) == event[k] for k in ("game_id", "season", "week", "home_team", "away_team", "venue_id")), "EVENT_IDENTITY_MISMATCH")
        require(clock(event_fact["values"].get("kickoff_utc")) == clock(event["kickoff_utc"]), "EVENT_KICKOFF_MISMATCH")
        for key in ("neutral_site", "latitude", "longitude"):
            if key in event_fact["values"]:
                require(canonical(event.get(key)) == canonical(event_fact["values"][key]), "EVENT_BOUND_FIELD_CONFLICT:" + key)
    target = bound_fact(request["target_evidence"], sources) if request.get("target_evidence") else None
    claimed_target = request.get("forecast_binding")
    if target and claimed_target:
        require(all(claimed_target.get(k) == v for k,v in target["values"].items()), "FORECAST_BINDING_CONFLICT")
    injuries = []
    for f in request.get("injury_facts", []):
        require(f.get("relation") in {"own_player", "teammate", "quarterback", "offensive_line", "defender"}, "INJURY_RELATION_REQUIRED")
        fact = bound_fact(f, sources)
        require(all(fact["values"].get(k) == event[k] for k in ("game_id", "season", "week")) and fact["values"].get("player_id") is not None, "INJURY_EVENT_PLAYER_REQUIRED")
        relation = relationship(f["relation"], fact["values"], target["values"] if target else None, event)
        injuries.append(dict(fact, relation=relation, claimed_relation=f["relation"],
                             admission="BOUND_RELATIONSHIP" if relation else "UNVERIFIED_TARGET", numerical_penalty=None))
    result = {"schema_version": VERSION, "state": "CONTEXT_ONLY_SHADOW", "effect": "NO_FITTED_EFFECT",
              "numerical_forecast": None, "production_modified": False, "cutoff_utc": cutoff,
              "clock_scope": request.get("clock_scope", "UNREGISTERED_CONTEXT_ONLY"),
              "readiness_policy": request.get("readiness_policy"),
              "event": event, "event_evidence": event_fact,
              "neutral_site_binding": "BOUND" if event_fact and "neutral_site" in event_fact["values"] else "UNVERIFIED",
              "venue_coordinate_binding": "UNVERIFIED_FOR_NUMERICAL_USE", "numerical_features": {},
              "event_binding_status": event_fact["verification"] if event_fact else "CALLER_IDENTITY_REQUIRES_SEPARATE_VERIFICATION",
              "sources": {k: v[0] for k, v in sources.items()},
              "weather": weather(event, request["weather"], sources, cutoff) if request.get("weather") else {"status": "UNAVAILABLE"},
              "injury_facts": injuries, "appearances": [appearance(a, sources, event, repo) for a in request.get("appearances", [])],
              "forecast_binding": target, "unverified_forecast_claim": claimed_target if not target else None, "model_selection": "NONE"}
    result["request_sha256"] = digest(canonical(request))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path);parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    raw = canonical(build_sidecar(json.loads(args.request.read_bytes()), args.root)) + b"\n"
    if args.output:
        with args.output.open("xb") as stream:
            stream.write(raw)
    else:
        print(raw.decode(), end="")


if __name__ == "__main__":
    main()
