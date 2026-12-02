"""Optional context and QB shadow capture in the existing Website writer, after publication."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlsplit

import requests
import context_evidence as evidence
from opportunity import VERSION, candidate, study
from replay import save

COORDS = "https://raw.githubusercontent.com/ThompsonJamesBliss/WeatherData/master/data/stadium_coordinates.csv"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
LIMIT = 128 * 1024**2


def now():
    return datetime.now(timezone.utc)


def normalized(value):
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


class Acquisition:
    def __init__(self, dest):
        self.dest = dest
        self.began = time.monotonic()
        self.used = 0
        self.receipts = []
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "Website context research (https://github.com/NickNicky19/nicks-expert-nfl-picks)"

    def read(self, url):
        host = urlsplit(url).hostname
        if urlsplit(url).scheme != "https" or not (url == COORDS or url.startswith(ESPN+"?") or host == "api.weather.gov"):
            raise ValueError("Unregistered source")
        left = 90 - (time.monotonic()-self.began)
        if left <= .1:
            raise ValueError("ACQUISITION_WINDOW_CLOSED")
        receipt = dict(url=url, started_at=now().isoformat(), state="ATTEMPTED")
        self.receipts.append(receipt)
        try:
            with self.session.get(url,timeout=min(5,left),stream=True,allow_redirects=False) as r:
                receipt.update(http=r.status_code,date=r.headers.get("Date"),revision=r.headers.get("Last-Modified"),etag=r.headers.get("ETag"))
                if r.status_code != 200:
                    raise ValueError("HTTP_"+str(r.status_code))
                raw = bytearray()
                for chunk in r.iter_content(65536):
                    self.used += len(chunk)
                    if self.used > LIMIT or time.monotonic()-self.began > 90:
                        raise ValueError("ACQUISITION_LIMIT")
                    raw.extend(chunk)
            raw = bytes(raw)
            sha = evidence.digest(raw)
            receipt.update(state="CAPTURED",captured_at=now().isoformat(),sha256=sha,bytes=len(raw))
            if host=="api.weather.gov":
                path=self.dest/"nws"/(sha+".json")
                path.parent.mkdir(exist_ok=True)
                if not path.exists():
                    with path.open("xb") as f:
                        f.write(raw)
                if evidence.digest(path.read_bytes())!=sha:
                    raise ValueError("NWS_READBACK")
                receipt["body"]=str(path.relative_to(self.dest))
            return receipt,raw
        except (ValueError,requests.RequestException) as exc:
            receipt.update(state="UNAVAILABLE",reason=type(exc).__name__ if isinstance(exc,requests.RequestException) else str(exc),finished_at=now().isoformat())
            raise ValueError(receipt["reason"]) from exc


def coordinate_match(raw, venue):
    rows=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    found=[]
    for i,r in enumerate(rows):
        cols={normalized(k):v for k,v in r.items() if k}
        names=[cols[k] for k in ("stadium","stadiumname","name","venue","venuename") if k in cols]
        if normalized(venue) in {normalized(n) for n in names}:
            lat=next((cols[k] for k in ("latitude","lat","stadiumlatitude") if k in cols),None)
            lon=next((cols[k] for k in ("longitude","long","lon","lng","stadiumlongitude") if k in cols),None)
            if lat and lon:
                found.append((i+2,float(lat),float(lon)))
    # Shared stadiums can have two tenant rows. Only identical locations coalesce.
    if not found or len({(lat, lon) for _, lat, lon in found}) != 1:
        raise ValueError("NO_UNIQUE_VENUE_COORDINATE_ROW")
    return [row[0] for row in found], found[0][1], found[0][2]


def event_fields(event, game, board):
    comp=event["competitions"][0]
    teams={c["homeAway"]:c["team"]["abbreviation"] for c in comp["competitors"]}
    teams={k:("WAS" if v=="WSH" else v) for k,v in teams.items()}
    if (str(comp["id"])!=game["id"] or any(teams[k]!=game[k] for k in ("home","away"))
            or study.clock(comp["date"])!=study.clock(game["kickoff"]) or
            (event["season"]["year"],event["season"]["type"],event["week"]["number"])!=(board["season"],2,board["week"])):
        raise ValueError("CURRENT_EVENT_IDENTITY_CONFLICT")
    venue=comp["venue"]
    if not venue.get("id") or venue["fullName"]!=game["venue"]:
        raise ValueError("VENUE_IDENTITY_CONFLICT")
    neutral=comp.get("neutralSite")
    if type(neutral) is not bool:
        neutral=None
    return dict(game_id=game["id"],season=board["season"],week=board["week"],home_team=teams["home"],away_team=teams["away"],
                kickoff_utc=game["kickoff"],venue_id=venue["id"],venue_name=venue["fullName"],neutral_site=neutral,
                venue_indoor_flag=venue.get("indoor"),roof_decision="UNKNOWN",field_exposure="UNKNOWN")


def capture(root, dest, ref, *, late_w13=False):
    start=now()
    raw=subprocess.check_output(["git","-C",str(root),"show",ref+":output/data/week.json"])
    board=json.loads(raw)
    dest.mkdir(parents=True,exist_ok=False)
    a=Acquisition(dest)
    inputs=dict(board_sha256=evidence.digest(raw),board_ref=ref,board_path="output/data/week.json",board_generated_at=board["generated_at"])
    event_url=ESPN+f"?seasontype=2&week={board['week']}&dates={board['season']}"
    try:
        schedule_receipt,schedule=a.read(event_url)
        events=json.loads(schedule)["events"]
    except (ValueError,KeyError):
        events=[]
    try:
        coord_receipt,coords=a.read(COORDS)
    except ValueError:
        coords=b""
    records=[]
    games={g["id"]:g for g in board["games"]}
    scheduled={e["id"] for e in events}
    for gid in sorted(games.keys()|scheduled):
        game=games.get(gid)
        record=dict(game_id=gid,event_state="UNSUPPORTED",weather_state="MISSING",numerical_features={})
        records.append(record)
        try:
            matches=[(i,e) for i,e in enumerate(events) if e["id"]==gid]
            if len(matches)!=1 or not game:
                raise ValueError("SCHEDULE_OR_ISSUED_BOARD_EVENT_MISSING")
            i,event=matches[0]
            fields=event_fields(event,game,board)
            record.update(event=fields,event_state="QUALIFIED_EVENT_FIELDS",event_source_sha256=schedule_receipt["sha256"],event_pointer=f"/events/{i}/competitions/0")
            if start>=study.clock(game["kickoff"]):
                raise ValueError("STARTED_GAME")
            line,lat,lon=coordinate_match(coords,fields["venue_name"])
            record["coordinates"]=dict(venue_id=fields["venue_id"],name=fields["venue_name"],lat=lat,lon=lon,csv_lines=line,source_sha256=coord_receipt["sha256"],basis="UNIQUE_NORMALIZED_VENUE_NAME; SECONDARY_GEOGRAPHY")
            fields=dict(fields,latitude=round(lat,4),longitude=round(lon,4))
            pr,praw=a.read(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}")
            props=json.loads(praw)["properties"]
            hr,hraw=a.read(props["forecastHourly"])
            source={"points":(pr,praw),"hourly":(hr,hraw)}
            spec=dict(points_source_id="points",hourly_source_id="hourly",valid_until_utc=(study.clock(game["kickoff"])+timedelta(hours=4)).isoformat(),max_forecast_age_seconds=21600)
            try:
                gr,graw=a.read(props["forecastGridData"])
                source["grid"]=(gr,graw)
                spec["grid_source_id"]="grid"
            except ValueError as exc:
                record["grid_gap"]=str(exc)
            cutoff=now().isoformat()
            receipts={k:(dict(r,status="ELIGIBLE",available_not_after=r["captured_at"]),b) for k,(r,b) in source.items()}
            wx=evidence.weather(fields,spec,receipts,cutoff)
            record.update(weather=wx,weather_cutoff=cutoff,weather_state="QUALIFIED_CONTEXT_ONLY" if wx["status"]=="ELIGIBLE_CONTEXT" else "STALE" if wx["source_age_seconds"]>21600 else "PARTIAL")
        except (ValueError,KeyError,TypeError) as exc:
            record["gap"]=str(exc)
            if str(exc) in ("NO_UNIQUE_VENUE_COORDINATE_ROW","STARTED_GAME"):
                record["weather_state"]="UNSUPPORTED"
    restrictions=[]
    for i,p in enumerate(board["players"]):
        report=p.get("inj_report") or {}
        if not any((p.get("injury"),p.get("injury_part"),report.get("fantasy"))):
            continue
        restrictions.append(dict(game_id=p["game_id"],player_id=p["id"],team=p["team"],opponent=p["opp"],position=p["pos"],
            reported_status=p.get("injury"),body_part=p.get("injury_part"),report_date=report.get("date"),reported_designation=report.get("fantasy"),
            board_pointer=f"/players/{i}",state="BOARD_REPORTED_ONLY_CURRENT_WORKLOAD_UNKNOWN"))
    coverage=dict(expected=len(records),captured=sum("event" in r for r in records),event=dict(Counter(r["event_state"] for r in records)),
                  weather={k:sum(r["weather_state"]==k for r in records) for k in ("QUALIFIED_CONTEXT_ONLY","PARTIAL","STALE","MISSING","UNSUPPORTED")},personnel="Board-reported restrictions for the listed positions; complete team, offensive-line and defensive availability unknown",
                  restriction_rows_by_position=dict(Counter(r["position"] or "UNKNOWN" for r in restrictions)))
    stamp=now()
    age=(stamp-study.clock(board["generated_at"])).total_seconds()
    wed=study.clock(min(g["kickoff"] for g in games.values())).date()
    from datetime import time as wall_time
    wed-=timedelta(days=(wed.weekday()-2)%7)
    cutoff=datetime.combine(wed,wall_time(14,30),timezone.utc)
    deadline=cutoff+timedelta(minutes=90)
    scope="LATE_ORIGIN_CONTEXT_ONLY" if stamp>deadline else "SEPARATE_REFRESH_CONTEXT_ONLY"
    scheduled = 14 <= board["week"] <= 18 and stamp.date()==wed and stamp<=deadline
    late_exception = late_w13 and board["week"]==13 and stamp.date()==wed and stamp>deadline
    points=[]
    track="OUTSIDE_REGISTERED_FORECAST_ORIGIN"
    if scheduled or late_exception:
        if (board.get("execution_model") or {}).get("model")!="sleeper-matchup-classic-verified-history-v3":
            track="INCOMPATIBLE_CONTROL_VERSION"
        elif not 0<=age<=86400 or (scheduled and study.clock(board["generated_at"])>cutoff):
            track="BOARD_AGE_OR_CUTOFF_BLOCKED"
        else:
            _,rows=candidate(board)
            stamp=now()
            points=[r for r in rows if games[r["g"]]["state"]=="pre" and stamp<study.clock(games[r["g"]]["kickoff"])]
            track="LATE_SHADOW" if stamp>deadline else "EARLY_SHADOW" if stamp<cutoff else "SHADOW_PENDING_VERIFIED_PRE_CUTOFF_BOARD_PERSISTENCE_AND_PACKET_READBACK"
    packet=dict(schema=VERSION,season=board["season"],week=board["week"],source=inputs,source_age_seconds=age,issued_at=stamp.isoformat(),
                track=track,common_cutoff=cutoff.isoformat(),deadline=deadline.isoformat(),points=points)
    files={"context.json.gz":save(dest/"context.json.gz",dict(schema="WEBSITE-CONTEXT-CAPTURE-v1",scope=scope,inputs=inputs,
        started_at=start.isoformat(),completed_at=stamp.isoformat(),season=board["season"],week=board["week"],events=records,
        source_receipts=a.receipts,coverage=coverage,restrictions=restrictions,bytes_observed=a.used,revision_policy="Immutable per capture; no earlier origin replaced")),
        "qb-shadow.json":save(dest/"qb-shadow.json",packet)}
    save(dest/"RECEIPT.json",dict(files=files,coverage=coverage,query_rows=len(packet["points"]),available_points=sum(r["point"] is not None for r in packet["points"]),track=packet["track"],materialized_at=now().isoformat(),
        server_persistence="External Git commit readback or owned workflow artifact required",cpu=time.process_time(),wall=(now()-start).total_seconds()))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--ref",required=True)
    args=ap.parse_args()
    capture(Path("."),args.output,args.ref)
