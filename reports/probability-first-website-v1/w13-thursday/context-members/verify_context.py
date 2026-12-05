"""Verify the original W13 context ZIP against the pinned board. Emits public aggregates only."""
import argparse
import gzip
import hashlib
import json
from io import BytesIO
import re
import zipfile
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

ARTIFACT = "58d22ae47ad045cbc4cc8ab4cff4a99020977b263a4b3a6eb3df867c66c2abf8"
BOARD = "9345e6c997a02cd4d190288b5b9eddfe69d0019fa3a8c3b643cceeacf62fef1c"
BODY_ROOT = Path(__file__).resolve().parent.parent
CUTOFF = datetime.fromisoformat("2026-12-04T00:45:00+00:00")
MAX_AGE = 21600


def verify(condition, detail):
    if not condition:
        raise ValueError(detail)


def clock(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pointer(body, path):
    for key in path.strip("/").split("/"):
        body = body[int(key)] if isinstance(body, list) else body[key]
    return body


def interval(text):
    start, duration = text.split("/")
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?)?", duration)
    verify(match is not None, "Unexpected interval duration")
    days, hours = (int(v or 0) for v in match.groups())
    return clock(start), clock(start) + timedelta(days=days, hours=hours)


def covered(spans, start, end):
    cursor = start
    for left, right in sorted(spans):
        if left > cursor:
            break
        cursor = max(cursor, right)
    return cursor >= end


def weather_record(record, receipts, bodies):
    w = record["weather"]
    point = receipts[w["points_source_sha256"]]
    hourly = receipts[w["hourly_source_sha256"]]
    p = bodies[point["sha256"]]
    h = bodies[hourly["sha256"]]["properties"]
    coordinate = record["coordinates"]
    requested = f"https://api.weather.gov/points/{coordinate['lat']:.4f},{coordinate['lon']:.4f}"
    lon, lat = (float(v) for v in reversed(requested.rsplit("/", 1)[1].split(",")))
    point_root = "https://api.weather.gov/points/"
    verify(p["id"].startswith(point_root) and requested == point["url"] and
           [float(v) for v in p["id"][len(point_root):].split(",")] == [lat, lon] and
           p["geometry"]["coordinates"] == [lon, lat], "NWS requested point")
    verify(hourly["url"] == p["properties"]["forecastHourly"], "Hourly identity")
    cut = clock(record["weather_cutoff"])
    verify(clock(h["updateTime"]) == clock(w["forecast_updated_at"]), "Hourly revision binding")
    verify(clock(h["updateTime"]) <= clock(hourly["captured_at"]) <= cut <= CUTOFF, "Hourly revision/capture")
    verify(clock(h["generatedAt"]) <= clock(hourly["captured_at"]), "Hourly generation")
    start = clock(record["event"]["kickoff_utc"])
    end = start + timedelta(hours=4)
    spans = []
    for item in w["periods"]:
        source = pointer(bodies[hourly["sha256"]], item["source_pointer"])
        verify([source[k] for k in ("startTime", "endTime", "shortForecast", "windSpeed", "windDirection",
                                     "temperature", "temperatureUnit")] ==
               [item["start"], item["end"], item["conditions"], item["wind"]["raw"], item["wind_direction"],
                item["temperature"]["value"], item["temperature"]["unit"]], "Hourly source fields")
        rain = source["probabilityOfPrecipitation"]
        verify((rain["value"], rain["unitCode"]) ==
               (item["precipitation_probability"]["value"], item["precipitation_probability"]["unit"]), "Rain probability")
        spans.append((clock(item["start"]), clock(item["end"])))
    verify(covered(spans, start, end) and w["full_window_covered"], "Incomplete hourly window")
    verify(all(a_end <= b_start for (_, a_end), (b_start, _) in zip(sorted(spans), sorted(spans)[1:])),
           "Overlapping hourly periods")
    grid_details = {}
    grid_digest, = {g["source_sha256"] for g in w["grid"].values()}
    grid = receipts[grid_digest]
    raw_grid = bodies[grid_digest]
    verify(p["properties"]["forecastGridData"] == grid["url"] == raw_grid["properties"]["@id"], "Grid identity")
    verify(all(p["properties"][key] == raw_grid["properties"][key] for key in ("gridId", "gridX", "gridY")),
           "Point and grid identifiers")
    verify(clock(raw_grid["properties"]["updateTime"]) <= clock(grid["captured_at"]) <= cut, "Grid revision/capture")
    if raw_grid["properties"].get("generatedAt"):
        verify(clock(raw_grid["properties"]["generatedAt"]) <= clock(grid["captured_at"]), "Grid generation")
    for name, g in w["grid"].items():
        spans = []
        for item in g["values"]:
            raw = pointer(raw_grid, item["source_pointer"])
            verify((item["value"], item["valid_time"], item["unit"]) ==
                   (raw["value"], raw["validTime"], raw_grid["properties"][name]["uom"]), "Grid field binding")
            if raw["value"] is not None:
                spans.append(interval(raw["validTime"]))
        grid_details[name] = {"intervals": len(g["values"]), "full_four_hour_window_with_values": covered(spans,start,end)}
    ages = [(CUTOFF - clock(t)).total_seconds() for t in (h["updateTime"], raw_grid["properties"]["updateTime"])]
    verify(not w["outdoor_values_zeroed"] and record["event"]["field_exposure"] == "UNKNOWN", "Exposure semantics")
    return {"state_at_capture":record["weather_state"], "source_capture_complete":record["weather_cutoff"],
            "hourly_observed":hourly["captured_at"], "hourly_generation":h["generatedAt"], "hourly_revision":h["updateTime"],
            "points_observed":point["captured_at"], "grid_observed":grid["captured_at"],
            "grid_revision":raw_grid["properties"]["updateTime"], "hourly_age_seconds_at_cutoff":ages[0],
            "grid_age_seconds_at_cutoff":ages[1], "state_at_thursday_cutoff":"FRESH_CONTEXT_ONLY" if max(ages)<=MAX_AGE else "STALE_CONTEXT_ONLY",
            "hourly_periods":len(w["periods"]), "grid_fields":grid_details,
            "source_sha256":{"point":point["sha256"],"hourly":hourly["sha256"],"grid":grid_digest}}


def evaluate(archive, board_body):
    public_bound = json.loads((BODY_ROOT / "CONTEXT_AND_PAGE_RECEIPT.json").read_bytes())
    native = json.loads((BODY_ROOT / "NATIVE_READBACK_V1.json").read_bytes())
    verify(sha(archive) == ARTIFACT == public_bound["artifact_sha256"], "Original ZIP digest")
    verify(sha(board_body) == BOARD == native["bodies"]["output/data/week.json"]["sha256"], "Original board digest")
    board = json.loads(board_body)
    games = {g["id"]:g for g in board["games"]}
    people = {(p["game_id"],p["id"]):p for p in board["players"]}
    with zipfile.ZipFile(BytesIO(archive)) as bundle:
        names = bundle.namelist()
        verify(len(names)==len(set(names)) and bundle.testzip() is None,"Duplicate member or CRC failure")
        members = {name:bundle.read(name) for name in names}
    def content(name):
        data = members[name]
        if name.endswith(".gz"):
            data = gzip.decompress(data)
        return json.loads(data)

    c, qb, rel = [content(name) for name in ("context.json.gz","qb-shadow.json","companions/relations.json.gz")]
    main_receipt, companion = [content(name) for name in ("RECEIPT.json","companions/RECEIPT.json")]
    for prefix, receipt in (("",main_receipt),("companions/",companion)):
        for path, expected in receipt["files"].items():
            verify(sha(members[prefix+path])==expected, "Derived member digest")
    verify(c["inputs"]==qb["source"] and c["inputs"]["board_sha256"]==BOARD and
           rel["context_sha256"]==sha(members["context.json.gz"]), "Cross-member bindings")
    receipts = {r["sha256"]:r for r in c["source_receipts"]}
    verify(len(receipts)==len(c["source_receipts"]) and sum(r["bytes"] for r in receipts.values())==c["bytes_observed"],"Source count or bytes")
    bodies = {}
    for digest, r in receipts.items():
        verify(clock(c["started_at"])<=clock(r["started_at"])<=clock(r["captured_at"])<=clock(c["completed_at"]), "Source observation chronology")
        if "body" in r:
            data=members[r["body"]]
            verify(sha(data)==digest and len(data)==r["bytes"] and r["body"]==f"nws/{digest}.json", "NWS body digest")
            bodies[digest]=json.loads(data)
    verify({r["body"] for r in receipts.values() if "body" in r}=={n for n in names if n.startswith("nws/")}, "NWS member closure")
    expected, restrictions = set(), c["restrictions"]
    for i,p in enumerate(board["players"]):
        if any((p.get("injury"),p.get("injury_part"),(p.get("inj_report") or {}).get("fantasy"))):
            expected.add(f"/players/{i}")
    verify(len(restrictions)==len(expected) and {r["board_pointer"] for r in restrictions}==expected,"Restriction cohort")
    for row in restrictions:
        player=pointer(board,row["board_pointer"])
        report=player.get("inj_report") or {}
        verify([row[k] for k in ("game_id","player_id","team","opponent","position","reported_status","body_part","report_date","reported_designation")] ==
               [player["game_id"],player["id"],player["team"],player["opp"],player["pos"],player.get("injury"),
                player.get("injury_part"),report.get("date"),report.get("fantasy")], "Board restriction fields")
        verify(not row["report_date"] or clock(row["report_date"])<=clock(board["generated_at"]), "Post-board report")
    relations = rel["relations"]
    verify({(r["game_id"],r["target"]) for r in relations}=={k for k,v in people.items() if v["pos"]=="QB"}
           and len(relations)==sum(v["pos"]=="QB" for v in people.values()),"QB cohort")
    for row in relations:
        target=people[row["game_id"],row["target"]]
        expected_facts=[]
        for i,r in enumerate(restrictions):
            if r["game_id"]!=target["game_id"] or r["team"]!=target["team"]:
                continue
            kind="own_player" if r["player_id"]==target["id"] else "teammate_quarterback" if r["position"]=="QB" else "teammate"
            expected_facts.append({"restriction_index":i,"injured_player":r["player_id"],"relation":kind})
        verify(expected_facts==row["facts"],"Restriction relationship on this offensive/specialist cohort")
        verify(row["restriction_effect"] == "UNKNOWN" and row["availability_change"] == "UNKNOWN_WITHOUT_COMPARABLE_PRIOR_STATUS",
               "Unsupported restriction effect")
    output=[]
    for item in c["events"]:
        event=item["event"]
        game=games[item["game_id"]]
        verify((game["id"],game["away"],game["home"],game["kickoff"],game["venue"]) ==
               (event["game_id"],event["away_team"],event["home_team"],event["kickoff_utc"],event["venue_name"]),
               "Issued board event crosswalk")
        verify((board["season"],board["week"])==(event["season"],event["week"]) and not item["numerical_features"],
               "Season/week/feature scope")
        vr=receipts[item["event_source_sha256"]]
        rows=[r for r in restrictions if r["game_id"]==game["id"]]
        rr=[r for r in relations if r["game_id"]==game["id"]]
        weather=weather_record(item,receipts,bodies) if "weather" in item else {
            "state_at_capture":item["weather_state"], "state_at_thursday_cutoff":item["weather_state"], "reason":item["gap"]}
        output.append({"event_id":game["id"],"away":game["away"],"home":game["home"],"kickoff_utc":game["kickoff"],
                       "venue":event["venue_name"],"venue_id":event["venue_id"],"source_reported_indoor":event["venue_indoor_flag"],
                       "source_reported_neutral_site":event["neutral_site"],"event_specific_roof":event["roof_decision"],
                       "field_exposure":event["field_exposure"], "event_source_observed":vr["captured_at"],
                       "board_restrictions":len(rows),"board_player_rows":sum(p["game_id"]==game["id"] for p in board["players"]),
                       "dated_report_rows":sum(bool(r["report_date"]) for r in rows),
                       "restriction_positions":dict(Counter(r["position"] for r in rows)),
                       "qb_relation_targets":len(rr),"relation_facts":dict(Counter(f["relation"] for r in rr for f in r["facts"])),
                       "weather":weather})
    verify(set(games)=={e["event_id"] for e in output} and len(games)==len(output), "Complete expected games")
    verify(not qb["points"] and not companion["available_points"] and not main_receipt["available_points"],"Capture scope")
    return {"version":"WEBSITE-W13-CONTEXT-MEMBER-CHECK-v1","archive_sha256":ARTIFACT,"board_sha256":BOARD,
            "board_ref":c["inputs"]["board_ref"],"board_bytes":len(board_body),"archive_bytes":len(archive),
            "zip_members":len(members),"crc":"PASS","nws_bodies_reopened":len(bodies),"nws_bytes":sum(r["bytes"] for r in receipts.values() if "body" in r),
            "other_sources_receipt_only":[{"url":r["url"],"sha256":r["sha256"],"captured_at":r["captured_at"]} for r in receipts.values() if "body" not in r],
            "all_observed_bytes":c["bytes_observed"],"board_generated":board["generated_at"],"board_persisted_not_after":native["persistence_not_after"],
            "context_observation_start":c["started_at"],"context_observation_end":c["completed_at"],
            "context_materialized":main_receipt["materialized_at"],"companions_observed":companion["observed_at"],
            "github_artifact_created_utc":public_bound["github_created"],"github_artifact_persisted_not_after":(clock(public_bound["github_created"])+timedelta(seconds=1)).isoformat(),
            "original_opportunity_origin":{"cutoff":qb["common_cutoff"],"deadline":qb["deadline"],"capture_scope":c["scope"],"track":qb["track"]},
            "thursday_cutoff":CUTOFF.isoformat(),"freshness_max_age_seconds":MAX_AGE,
            "producer_coverage":c["coverage"],"thursday_weather":dict(Counter(e["weather"]["state_at_thursday_cutoff"] for e in output)),
            "restrictions":len(restrictions),"undated_restrictions":sum(not r["report_date"] for r in restrictions),
            "qb_relation_targets":len(relations),"qb_relation_facts":dict(Counter(f["relation"] for r in relations for f in r["facts"])),
            "opportunity_points":len(qb["points"]),"companion_points":companion["available_points"],"selection_status":companion["ranking_gap"],
            "original_capture_cpu_seconds":main_receipt["cpu"],"original_capture_elapsed_seconds":main_receipt["wall"],"games":output}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("board",type=Path)
    args=p.parse_args()
    print(json.dumps(evaluate(args.archive.read_bytes(),args.board.read_bytes()),indent=2,sort_keys=True))
