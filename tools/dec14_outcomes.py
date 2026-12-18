"""Reproduce the Dec 14 statistical-only revision offline from locked source bytes.

Run from the repository root at c7708345 with a reviewed source directory of
<name> and <name>.lock files. No retrieval, feature injection or forecast writes.
The source bodies are retained separately. Never convert gaps to zeros or
treat a statistical DNP as operator settlement.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pull"))
import grade
import scoring


VERSION = "dec14-statistical-adjudication-v1"
LOCK = "ca02aeadd2655abc7af78bc66ef647989f69b60b5c06cf65cf3a124c9257a7b9"
ROOT = Path("output/data")
W14 = ROOT / "weekly-comparison-v1/2026/w14/REFERENCE.json"
URL = "https://github.com/nflverse/nflverse-data/releases/download/"
SOURCES = {
    "weekly": URL + "stats_player/stats_player_week_2026.csv.gz",
    "roster_weekly": URL + "weekly_rosters/roster_weekly_2026.csv.gz",
    "snaps": URL + "snap_counts/snap_counts_2026.csv.gz",
}
COLUMNS = {
    "pass_yd": ("passing_yards", "passingYards"),
    "pass_cmp": ("completions", "completions"),
    "pass_att": ("attempts", "passingAttempts"),
    "pass_int": ("passing_interceptions", "interceptions"),
    "pass_td": ("passing_tds", "passingTouchdowns"),
    "rush_yd": ("rushing_yards", "rushingYards"),
    "rush_att": ("carries", "rushingAttempts"),
    "rec": ("receptions", "receptions"),
    "rec_yd": ("receiving_yards", "receivingYards"),
    "rush_td": ("rushing_tds", "rushingTouchdowns"),
    "rec_td": ("receiving_tds", "receivingTouchdowns"),
}
COMPOSITE = {"rush_rec_yd": ("rush_yd", "rec_yd"), "anytime_td": ("rush_td", "rec_td")}


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def instant(text):
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    check(dt.tzinfo is not None, "NAIVE_SOURCE_CLOCK")
    return dt


def norm(team):
    return {"WSH": "WAS", "LAR": "LA"}.get(team, team)


def index(rows, *keys):
    out = defaultdict(list)
    for row in rows:
        out[tuple(row[key] for key in keys)].append(row)
    return out


def unique(rows, kind):
    check(len(rows) == 1, "DUPLICATE_" + kind if rows else "MISSING_" + kind)
    return rows[0]


def value(cat, stats):
    if cat == "anytime_td":
        binary = scoring.anytime_td_event(stats)["value"]
        return None if binary is None else int(binary)
    return scoring.stat_value(cat, stats)


def literal_fields(cat, native, raw, feed):
    """Admit only literal fields and reject even one discordant known component."""
    parts = COMPOSITE.get(cat, (cat,))
    fields = {}
    for key in parts:
        column = COLUMNS[key][feed]
        token = raw.get(column)
        check(isinstance(token, str) and re.fullmatch(r"-?\d+", token), "MISSING_LITERAL_" + key)
        observed = int(token)
        check(scoring.component({key: observed}, key)["value"] == observed, "INVALID_" + key)
        old = scoring.component(native, key)
        check(old["state"] != "invalid_value", "INVALID_NATIVE_" + key)
        check(old["value"] is None or old["value"] == observed, "CONFLICT_" + key)
        fields[key] = observed
    return value(cat, fields), fields


def game_log(raw, game, week, team, opponent):
    gid = game["id"]
    event = raw.get("events", {}).get(gid, {})
    check(event.get("id") == gid and event.get("week") == week
          and norm(event["team"]["abbreviation"]) == team
          and norm(event["opponent"]["abbreviation"]) == opponent
          and instant(event["gameDate"]) == instant(game["kickoff"])
          and event["homeTeamScore"] == str(game["home_score"])
          and event["awayTeamScore"] == str(game["away_score"]), "LOG_EVENT_MISMATCH")
    row = unique([r for season in raw["seasonTypes"]
                  if season["displayName"] == "2026 Regular Season"
                  for c in season["categories"] if c["type"] == "event" and c["splitType"] == "2"
                  for r in c["events"] if r["eventId"] == gid], "ATHLETE_EVENT_LOG")
    check(len(raw["names"]) == len(set(raw["names"])) == len(row["stats"]), "LOG_COLUMNS")
    return dict(zip(raw["names"], row["stats"]))


def dnp_candidate(entry, weekly_stats, snaps, roster_status):
    # An empty Sleeper identity shell and a team-only count do not assert
    # individual participation. Any other player field must be reconciled.
    native = (entry or {}).get("stats", {})
    return (roster_status in ("INA", "ACT") and not weekly_stats and not snaps
            and not (set(native) - {"_presence", "tm_off_snp"})
            and not (entry or {}).get("participation_status"))


def dnp_entry(raw, path, espn_id):
    check(raw["$ref"].split("?")[0].endswith(path), "DNP_EVENT_TEAM_MISMATCH")
    entry = unique([r for r in raw["entries"] if str(r["playerId"]) == espn_id], "EVENT_ATHLETE")
    check(entry["period"] == 0 and entry.get("didNotPlay") is True
          and entry["athlete"]["$ref"].split("?")[0].endswith("/seasons/2026/athletes/" + espn_id),
          "NO_EXPLICIT_EVENT_DNP")
    return {"period": 0, "didNotPlay": True}


class Sources:
    def __init__(self, base):
        self.base = base
        self.locks, self.bodies, self.pins = {}, {}, {}
        self.teams, self.final = {}, {}
        for week in (4, 14):
            url = ("https://site.api.espn.com/apis/site/v2/sports/football/nfl/"
                   f"scoreboard?seasontype=2&week={week}&dates=2026")
            d = self.load(f"slate{week}", url)
            check(d["season"] == {"year": 2026, "type": 2} and d["week"]["number"] == week, "SLATE")
            for event in d["events"]:
                c = unique(event["competitions"], "EVENT")
                check(c["id"] == event["id"] and event["id"] not in self.final, "SLATE_ID")
                self.final[event["id"]] = c
                for t in c["competitors"]:
                    team = norm(t["team"]["abbreviation"])
                    check(self.teams.setdefault(team, t["id"]) == t["id"], "TEAM_MAP")
        check(len(self.teams) == len(set(self.teams.values())) == 32, "INCOMPLETE_TEAM_MAP")
        rows = self.load("roster_weekly", SOURCES["roster_weekly"])
        self.roster = index(rows, "week", "sleeper_id", "team")
        self.rot = index(rows, "week", "rotowire_id", "team")
        self.weekly = index(self.load("weekly", SOURCES["weekly"]), "game_id", "player_id")
        self.snaps = index(self.load("snaps", SOURCES["snaps"]), "game_id", "pfr_player_id")
        location = ROOT / "verified-int-v1"
        old = self.read(location / "index-v2.json")["identity_sources"]["sleeper"]
        src = location / old["path"]
        body = src.read_bytes()
        check(sha(body) == old["gzip_SHA256"] and sha(gzip.decompress(body)) == old["raw_SHA256"],
              "SLEEPER_IDENTITY_SOURCE")
        self.pins[str(src)] = sha(body)
        self.sleeper = json.loads(gzip.decompress(body))

    def read(self, path):
        data = path.read_bytes()
        self.pins[str(path)] = sha(data)
        return json.loads(data)

    def load(self, name, url):
        if name not in self.bodies:
            path = self.base / name
            lock = json.loads((self.base / (name + ".lock")).read_bytes())
            body = path.read_bytes()
            check(lock["url"] == url and lock["bytes"] == len(body)
                  and sha(body) == lock["sha256"], "SOURCE_LOCK_" + name)
            instant(lock["observed_at"])
            self.locks[name] = lock
            if name in SOURCES:
                rows = csv.DictReader(io.StringIO(gzip.decompress(body).decode("utf-8")))
                check(len(rows.fieldnames) == len(set(rows.fieldnames)), "DUPLICATE_COLUMN")
                self.bodies[name] = list(rows)
            else:
                self.bodies[name] = json.loads(body)
        check(self.locks[name]["url"] == url, "SOURCE_ID_COLLISION")
        return self.bodies[name]

    def is_final(self, game, week):
        done = game.get("completed", week == 4) is True and game["state"] == "post"
        if week in (4, 14):
            c = self.final[game["id"]]
            status = c["status"]["type"]
            check((status["completed"] is True and status["state"] == "post") == done
                  and instant(game["kickoff"]) == instant(c["date"]), "FINALITY_MISMATCH")
            for side in ("home", "away"):
                t = unique([t for t in c["competitors"] if t["homeAway"] == side], "TEAM")
                check(t["id"] == self.teams[norm(game[side])]
                      and (not done or str(game[side + "_score"]) == t["score"]), "SCORE_MISMATCH")
        return done

    def qualify(self, week, game, player, cat, entry):
        gid, pid = game["id"], player["id"]
        team, opp = norm(player["team"]), norm(player["opp"])
        event = f"2026_{week:02}_{norm(game['away'])}_{norm(game['home'])}"
        rows = self.roster[str(week), pid, team]
        method = "sleeper_id"
        if not rows:
            ss = self.sleeper.get(pid, {})
            if ss.get("rotowire_id") and ss.get("birth_date") and ss.get("player_id") == pid:
                rows = [r for r in self.rot[str(week), str(ss["rotowire_id"]), team]
                        if not r["sleeper_id"] and r["birth_date"] == ss["birth_date"]]
                method = "rotowire_and_birth_date"
        r = unique(rows, "WEEKLY_ID")
        check(r["position"] == player["pos"] and r["game_type"] == "REG" and r["season"] == "2026",
              "ROSTER_ROLE_SEASON")
        check(r["gsis_id"] and r["pfr_id"] and r["espn_id"].isdecimal(), "MISSING_PLAYER_KEY")
        b, p = self.weekly[event, r["gsis_id"]], self.snaps[event, r["pfr_id"]]
        espn = r["espn_id"]
        trace = dict(event=event, bridge=method, gsis=r["gsis_id"], pfr=r["pfr_id"], espn=espn,
                     roster_status=r["status"], player_id=pid, category=cat, game_id=gid)
        if grade.participation(entry) != "played":
            check(dnp_candidate(entry, b, p, r["status"]),
                  "MISSING_OR_CONFLICTING_PARTICIPATION")
            tid = self.teams[team]
            source = f"event-{gid}-{tid}"
            path = f"/events/{gid}/competitions/{gid}/competitors/{tid}/roster"
            data = self.load(source, "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl"
                             + path + "?limit=150")
            trace["evidence"] = dnp_entry(data, path, espn)
            return "dnp", None, source, trace
        snap = unique(p, "SNAPS")
        check(snap["season"] == "2026" and snap["game_type"] == "REG" and snap["week"] == str(week)
              and norm(snap["team"]) == team and norm(snap["opponent"]) == opp
              and sum(int(snap[k]) for k in ("offense_snaps", "defense_snaps", "st_snaps")) > 0,
              "SNAP_PARTICIPATION")
        for field in ("offense_snaps", "defense_snaps", "st_snaps"):
            trace[field] = int(snap[field])
            check(trace[field] >= 0, "INVALID_SNAP_COUNT")
        if b:
            raw = unique(b, "WEEKLY_STATS")
            check(raw["season"] == "2026" and raw["season_type"] == "REG" and raw["week"] == str(week)
                  and raw["position"] == player["pos"] and norm(raw["team"]) == team
                  and norm(raw["opponent_team"]) == opp, "WEEKLY_ROLE_EVENT")
            source, feed = "weekly", 0
        else:
            source, feed = "log-" + espn, 1
            url = ("https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/"
                   f"athletes/{espn}/gamelog?season=2026")
            raw = game_log(self.load(source, url), game, week, team, opp)
        actual, fields = literal_fields(cat, entry["stats"], raw, feed)
        trace["evidence"] = fields
        return "known", actual, source, trace


def resolve(sources, board, game, player, cat, cached, verified):
    week, gid, pid = board["week"], game["id"], player["id"]
    check(board["season"] == 2026 and {player["team"], player["opp"]} == {game["home"], game["away"]}
          and player["game_id"] == gid, "TARGET_IDENTITY")
    archived = unique([g for g in board["games"] if g["id"] == gid], "ARCHIVED_GAME")
    check(archived["home"] == game["home"] and archived["away"] == game["away"], "ARCHIVED_TEAMS")
    check(cat in scoring.POSITION_CATEGORIES[player["pos"]], "INCOMPATIBLE_ARCHIVE_ROLE")
    binding = dict(season=2026, week=week, game_id=gid, player_id=pid, team=player["team"],
                   position=player["pos"], category=cat, revision=VERSION)
    if not sources.is_final(game, week):
        return dict(binding, state="pending_game", actual=None, participation="pending_game",
                    source="website", reason="NOT_FINAL", final=False), None
    bound = grade._bound_stats(board, player, cached, game_id=gid)
    role = grade.participation(bound)
    if cached and bound is None:
        return dict(binding, state="unknown", actual=None, participation="unknown",
                    source="website", reason="NATIVE_IDENTITY_CONFLICT", final=True), None
    native = value(cat, bound["stats"]) if role == "played" else None
    source = "native"
    if cat == "pass_int" and role == "played" and (gid, pid) in verified:
        native = verified[gid, pid]
        source = "verified-int-v2"
    if native is not None:
        return dict(binding, state="known", actual=native, participation=role,
                    source=source, reason="ORIGINAL_KNOWN", final=True), None
    try:
        state, actual, source, trace = sources.qualify(week, game, player, cat, bound)
    except (ValueError, FileNotFoundError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "SUPPLEMENT_UNAVAILABLE"
        return dict(binding, state="unknown", actual=None, participation="played" if role == "played" else "unknown",
                    source="unavailable", reason=reason, final=True), None
    trace["source"] = source
    trace["source_sha256"] = sources.locks[source]["sha256"]
    return dict(binding, state=state, actual=actual, participation="played" if state == "known" else "dnp",
                source=source, reason="EXPLICIT_DNP" if state == "dnp" else "LITERAL_COMPONENTS",
                final=True, trace_sha256=sha(canonical(trace))), trace


def tally(rows, field):
    counts = Counter(r[field] for r in rows)
    return {k: counts[k] for k in ("hit", "miss", "push", "dnp", "unresolved", "pending_game")}


def grade_case(row, prop, side):
    if row["state"] in ("dnp", "pending_game"):
        return row["state"]
    return grade.result(side, row["actual"], prop["line"])


def execute(base):
    sources = Sources(base)
    registry = grade.verified_int_outcomes()
    original = sources.read(ROOT / "track_record.json")
    originals = {w["week"]: w["leans"] for w in original["weeks"]}
    cases, traces, summary, slots = {}, {}, {}, []
    ref = sources.read(W14)
    board_path = Path(ref["board"]["path"])
    frozen = sources.read(board_path)
    check(sources.pins[str(board_path)] == ref["board"]["sha256"], "FROZEN_HASH")
    frozen_keys = {(r["game_id"], r["player_id"], r["category"]) for r in ref["rows"]}
    check(len(frozen_keys) == len(ref["rows"]), "DUPLICATE_REFERENCE_ROW")
    for week in range(4, 15):
        path = ROOT / f"archive/2026_w{week:02}.json"
        archive = sources.read(path)
        check(archive["week"] == week, "ARCHIVE_WEEK")
        verified = registry.get(sources.pins[str(path)], {})
        week_data = sources.read(ROOT / (f"weeks/2026_w{week:02}.json" if week < 14 else "week.json"))
        check((week_data["season"], week_data["week"]) == (2026, week), "SCORE_WEEK")
        games = index(week_data["games"], "id")
        stats = sources.read(Path(f"data/cache/stat-keys-presence-strict-v3/stats_2026_{week:02}.json"))
        seen = set()
        for board in ([archive, frozen] if week == 14 else [archive]):
            edition = set()
            for p in board["players"]:
                gid, pid = p["game_id"], p["id"]
                for prop in p["props"]:
                    cat, side = prop["key"], prop.get("lean")
                    if cat not in scoring.PICKABLE | {"anytime_td"}:
                        continue
                    lean = (board is archive and not p.get("late") and cat != "anytime_td" and side
                            and prop["line_from"] in ("dk", "sleeper"))
                    if not lean and (week < 14 or (board is frozen and (gid, pid, cat) not in frozen_keys)):
                        continue
                    key = (week, gid, pid, cat)
                    check(key not in edition, "DUPLICATE_BOARD_CASE")
                    edition.add(key)
                    if board is frozen:
                        seen.add((gid, pid, cat))
                    game = unique(games[gid,], "GAME")
                    row, trace = resolve(sources, board, game, p, cat, stats.get(pid), verified)
                    check(cases.setdefault(key, row) == row, "CROSS_EDITION_GRADE_DISAGREEMENT")
                    if trace is not None:
                        traces[row["trace_sha256"]] = trace
                    if lean:
                        revised = grade_case(row, prop, side)
                        slots.append(dict(row, name=p["name"], side=side, line=prop["line"],
                                          line_from=prop["line_from"], grade=revised,
                                          original="unresolved" if trace is not None else revised,
                                          venue_settlement="UNKNOWN"))
        if week == 14:
            check(seen == frozen_keys, "INCOMPLETE_REFERENCE")
        group = [r for r in slots if r["week"] == week]
        old = tally(group, "original")
        check(all(old[k] == originals[week][k] for k in old if k != "pending_game"),
              f"ORIGINAL_TALLY_MISMATCH_W{week}")
        summary[week] = dict(issued=len(group), original=old, revised=tally(group, "grade"),
                             pending_or_unresolved=dict(Counter(r["reason"] for r in group
                                                          if r["grade"] in ("pending_game", "unresolved"))))
    panel = [cases[k] for k in sorted(cases)]
    admitted = [r for r in panel if "trace_sha256" in r]
    admission = dict(revision=VERSION, purpose="STATISTICAL_GRADING_ONLY",
                     source_head="c7708345b171184cc67788d40654d5c0f97aef48", sources=sources.locks,
                     inputs=sources.pins, cases=admitted, traces=traces)
    # Reopening arbitrary newer bytes through the same URL is a new revision.
    check(sha(canonical(admission) + b"\n") == LOCK, "REVISION_INPUT_OR_TRACE_DRIFT")
    return {"panel": panel, "admission": admission, "slots": slots, "summary": summary}


# This is a single reviewed, affirmative non-elevation statement, not a rule
# deriving DNP from practice-squad status, an omitted name or a current injury.
AIYUK_REVISION = "dec14-aiyuk-statistical-dnp-v1"
AP_TEXT = "75ca8a1d49e849c2fc84778d9875aa14567d630b899983d7c4bac2f8a2304932"
AP_BODY = "f1d5566656e2d18cce2fcda8cc66a7642a6ac5f5fe77ab58dc739f312267c072"


def non_elevation_evidence(article):
    check(article["id"] == 50773046 and article["source"] == "AP" and article["type"] == "Recap"
          and article["gameId"] == "401873113", "AP_RECAP_BINDING")
    check(sha(article["story"][3883:4063].encode()) == AP_TEXT, "AP_ATHLETE_EVENT_SENTENCE")
    return dict(article_id=article["id"], publisher="AP", event_specific_non_elevation=True,
                statement_path="article.story[3883:4063]", statement_sha256=AP_TEXT,
                article_publication=article["published"], article_revision=article["lastModified"])


def aiyuk_addendum(base, original):
    check(sha(canonical(original["admission"]) + b"\n") == LOCK, "WRONG_PARENT")
    s = Sources(base)
    gid, pid, eid = "401873113", "6803", "4360438"
    reference = s.read(W14)
    board = s.read(Path(reference["board"]["path"]))
    player = unique([p for p in board["players"] if p["id"] == pid and p["game_id"] == gid], "PLAYER")
    game = unique([g for g in s.read(ROOT / "week.json")["games"] if g["id"] == gid], "GAME")
    check(s.is_final(game, 14) and game["home"] == "WAS" and game["away"] == "HOU"
          and player["team"] == "WAS" and player["opp"] == "HOU" and player["pos"] == "WR",
          "FROZEN_OR_FINAL_GAME")
    row = unique(s.roster["14", pid, "WAS"], "WEEKLY_ROSTER")
    check((row["season"], row["game_type"], row["position"], row["espn_id"], row["status"],
           row["status_description_abbr"], row["gsis_id"], row["pfr_id"]) ==
          ("2026", "REG", "WR", eid, "DEV", "P07", "00-0036261", "AiyuBr00"), "PRACTICE_SQUAD_BINDING")
    event = "2026_14_HOU_WAS"
    entry = s.read(Path("data/cache/stat-keys-presence-strict-v3/stats_2026_14.json"))[pid]
    check(grade._bound_stats(board, player, entry) is entry and not set(entry["stats"]) - {"_presence"}
          and grade.participation(entry) == "unresolved"
          and not s.weekly[event, row["gsis_id"]] and not s.snaps[event, row["pfr_id"]],
          "CONFLICTING_GAME_PARTICIPATION")
    source = "w14-aiyuk-summary"
    recap = s.load(source, "https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event=" + gid)
    check(s.locks[source]["sha256"] == AP_BODY, "AP_SOURCE_VERSION")
    h = recap["header"]
    c = unique(h["competitions"], "COMPETITION")
    check(h["id"] == gid and h["season"]["year"] == 2026 and h["season"]["type"] == 2
          and h["week"] == 14 and c["id"] == gid and c["status"]["type"]["completed"] is True
          and c["status"]["type"]["state"] == "post"
          and {(t["team"]["id"], t["score"]) for t in c["competitors"]} == {("28", "22"), ("34", "19")},
          "AP_EVENT_MISMATCH")
    evidence = non_elevation_evidence(recap["article"])
    check(instant(game["kickoff"]) < instant(evidence["article_publication"]) <=
          instant(evidence["article_revision"]) <= instant(s.locks[source]["observed_at"]),
          "AP_REVISION_CLOCK")
    check(not any(a["athlete"]["id"] == eid for team in recap["boxscore"]["players"]
                  for part in team["statistics"] for a in part.get("athletes", [])), "BOX_CONFLICT")
    roster = s.load("event-401873113-28", "https://sports.core.api.espn.com/v2/sports/football/"
                    "leagues/nfl/events/401873113/competitions/401873113/competitors/28/roster?limit=150")
    check(not any(str(i["playerId"]) == eid for i in roster["entries"]), "EVENT_ROSTER_CONFLICT")
    log = s.load("log-4360438", "https://site.web.api.espn.com/apis/common/v3/sports/football/"
                 "nfl/athletes/4360438/gamelog?season=2026")
    check(gid not in log.get("events", {}), "ATHLETE_LOG_CONFLICT")
    check(grade.participation(dict(entry, participation_status="dnp",
                                   participation_source=AP_BODY)) == "dnp", "DNP_GUARD")
    cases, traces = [], {}
    for cat, side, line, book, available in [("rec", "under", 1.5, "dk", True),
                                             ("rec_yd", None, 15.5, "dk", True),
                                             ("anytime_td", None, 0.5, None, False)]:
        prior = unique([r for r in original["panel"] if (r["week"], r["player_id"], r["game_id"],
                        r["category"]) == (14, pid, gid, cat)], "PARENT_CASE")
        ref = unique([r for r in reference["rows"] if (r["player_id"], r["game_id"], r["category"]) ==
                      (pid, gid, cat)], "REFERENCE_SLOT")
        prop = unique([r for r in player["props"] if r["key"] == cat], "BOARD_PROP")
        check(prior["state"] == "unknown" and prop.get("lean") == side and ref["period"] == "player_game"
              and prop["line"] == ref["line"] == line and prop.get("line_from") == ref["line_from"] == book
              and ref["available"] is available, "AIYUK_ORIGINAL_CASE")
        trace = dict(event=event, player_id=pid, game_id=gid, category=cat, source=source,
                     source_sha256=AP_BODY, evidence=evidence, espn=eid, gsis=row["gsis_id"],
                     pfr=row["pfr_id"], roster_status="DEV/P07", bridge="sleeper_id")
        digest = sha(canonical(trace))
        traces[digest] = trace
        cases.append(dict(prior, revision=AIYUK_REVISION, side=side, line=line, line_from=book,
                          available=available, period="player_game", reason="EXPLICIT_NON_ELEVATION",
                          state="dnp", participation="dnp", source=source, trace_sha256=digest,
                          venue_settlement="UNKNOWN"))
    return dict(revision=AIYUK_REVISION, parent_sha256=LOCK, purpose="STATISTICAL_GRADING_ONLY",
                source_head=original["admission"]["source_head"], frozen_board=reference["board"]["sha256"],
                scope="W14 late frozen reference only. No new offers, winning Under, zero or venue void.",
                cases=cases, traces=traces, sources=s.locks, inputs=s.pins)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--aiyuk", action="store_true", help="Write only the separate late W14 non-elevation revision")
    args = parser.parse_args()
    results = execute(args.source)
    if args.aiyuk:
        results = {"aiyuk": aiyuk_addendum(args.source, results)}
    args.output.mkdir(exist_ok=True, parents=True)
    for name, body in results.items():
        path = args.output / (name + ".json")
        content = canonical(body) + b"\n"
        with path.open("xb") as f:
            f.write(content)
        check(path.read_bytes() == content, "READBACK_FAILED")
        print(name, len(body), sha(content))
    if "summary" in results:
        print(json.dumps(results["summary"], indent=2))


if __name__ == "__main__":
    main()
