"""Reopen the December 13 and 14 Website archives using an offline full-history checkout.

The two editions are diagnostic statistical views of the same final games. A Git
committer clock does not prove offer availability, server publication or execution.
Run into a fresh private directory. Only the summary and the Git-derived edition correction are public.
"""
import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pull"))
import gamemodel
import grade

DATED = "22000d7e443de5324039776158a1d78f96d765f3"
CURRENT = "c7708345b171184cc67788d40654d5c0f97aef48"
CROSSED = "11bcb692ccf3814df5edce26d0e883fd80d81ed4"
START = "last_prestart_commit"
RETAINED = "retained"
COLUMNS = ("line", "lean", "adj", "line_from")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def instant(stamp):
    parsed = datetime.fromisoformat(stamp)
    check(parsed.tzinfo is not None, "timezone required")
    return parsed


def git(*args):
    return subprocess.check_output(["git", "--no-lazy-fetch", "-C", str(ROOT), *args])


def read(revision, path, locks):
    raw = git("show", revision + ":" + path)
    locks[revision + ":" + path] = hashlib.sha256(raw).hexdigest()
    return json.loads(raw)


def history():
    lines = git("log", "--reverse", "--first-parent", "--format=%H %cI", "--raw",
                "--no-abbrev", CURRENT, "--", "output/data/archive/2026_w*.json",
                "output/data/week.json").decode().splitlines()
    records = {}
    for line in lines:
        if line.startswith(":"):
            _, _, _, oid, status, path = line.split()
            check(status in ("A", "M"), "unexpected archive deletion or move")
            if path == "output/data/week.json":
                row["board"] = oid
            else:
                check("archive" not in row, "ambiguous archive revision")
                row.update(archive=oid, week=int(path[-7:-5]))
        elif line:
            sha, timestamp = line.split()
            row = records[sha] = dict(commit=sha, committed_at=timestamp)
    check(all("archive" in r and "board" in r for r in records.values()), "missing same-edition body")
    return list(records.values())


def membership(revisions):
    """Track transitions by player and event, without inferring reasons from disappearances."""
    last = {}
    ever = {}
    teams = defaultdict(set)
    club_sources = {}
    inactive = {}
    status = defaultdict(set)
    transitions = []
    previous_revision = None
    with subprocess.Popen(["git", "--no-lazy-fetch", "-C", str(ROOT), "cat-file", "--batch"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as stream:
        def get(oid):
            stream.stdin.write((oid + "\n").encode())
            stream.stdin.flush()
            actual, kind, length = stream.stdout.readline().decode().split()
            check(actual == oid and kind == "blob", "Git object identity")
            raw = stream.stdout.read(int(length))
            check(stream.stdout.read(1) == b"\n", "incomplete Git object")
            return raw

        for revision in revisions:
            week = revision["week"]
            if not previous_revision or previous_revision["week"] != week:
                last = {}
            docs = {}
            for name in ("archive", "board"):
                body = get(revision[name])
                revision[name + "_sha256"] = hashlib.sha256(body).hexdigest()
                docs[name] = json.loads(body)
                check((docs[name]["season"], docs[name]["week"]) == (2026, week), "wrong period")
            players = docs["archive"]["players"]
            revision["saved_at"] = docs["archive"]["saved_at"]
            revision["generated_at"] = docs["board"].get("generated_at")
            current = {(p["game_id"], p["id"]): p for p in players}
            check(len(players) == len(current), "duplicate player/game")
            for player in docs["board"]["players"]:
                key = (player.get("game_id"), player["id"])
                source = player.get("inj_report") or {}
                if source.get("fantasy") == "INACTIVE" and key in current:
                    inactive.setdefault(key, dict(event=key[0], player=key[1], first_seen=revision["commit"],
                                                  path="output/data/week.json", field="inj_report.fantasy"))
                label = player.get("injury") or source.get("status")
                if label:
                    status[str(label)].add(key)
            for key in sorted(last.keys() - current.keys()):
                transitions.append(dict(state="removed", week=week, previous=previous_revision["commit"],
                                        commit=revision["commit"], player=key[1], event=key[0],
                                        team=last[key]["team"], previous_late=last[key].get("late")))
            for key, player in current.items():
                team = player["team"]
                if key not in last and key in ever:
                    transitions.append(dict(state="reappeared", week=week, previous=ever[key],
                                            commit=revision["commit"], player=key[1], event=key[0], team=team))
                if key in last and last[key]["team"] != team:
                    transitions.append(dict(state="same_event_team_change", week=week, previous=previous_revision["commit"],
                                            commit=revision["commit"], player=key[1], event=key[0], team=team))
                teams[key[1]].add(team)
                club_sources.setdefault((key[1], team), dict(player=key[1], team=team, event=key[0],
                                                            first_seen=revision["commit"], week=week))
                ever[key] = revision["commit"]
            last = current
            previous_revision = revision
        stream.stdin.close()
        check(stream.wait() == 0, "Git read failed")
    removed = {(v["event"], v["player"]) for v in transitions if v["state"] == "removed"}
    returned = {(v["event"], v["player"]) for v in transitions if v["state"] == "reappeared"}
    distinct_team_sources = [item for item in club_sources.values() if len(teams[item["player"]]) > 1]
    counts = dict(archive_inactive_fantasy_status=len(inactive),
                  inactive_and_removed=len(removed & inactive.keys()),
                  inactive_and_returned=len(returned & inactive.keys()),
                  removed_multi_team_ids=sum(len(teams[pid]) > 1 for pid in {k[1] for k in removed}),
                  archive_editions=len(revisions), first_parent_player_games=len(ever), players=len(teams),
                  multi_team_players=sum(len(v) > 1 for v in teams.values()),
                  transitions=Counter(v["state"] for v in transitions), removed_distinct=len(removed),
                  reappeared_distinct=len(returned), removed_never_returned=len(removed - returned),
                  board_status_distinct_player_games={k:len(v) for k,v in status.items()},
                  scope="Board status labels can overlap within a player-game. A roster change does not identify a trade or confirm a DNP.")
    return counts, transitions, distinct_team_sources, list(inactive.values())


def prop_rows(archive, game_id, stats, verified, revision):
    output = {}
    for player in archive["players"]:
        if player["game_id"] != game_id or player.get("late"):
            continue
        pid = player["id"]
        entry = grade._bound_stats(archive, player, stats.get(pid), game_id=game_id)
        for prop in player["props"]:
            if prop.get("line_from") not in ("dk", "sleeper") or prop["key"] == "anytime_td":
                continue
            key = (game_id, pid, prop["key"])
            check(key not in output, "duplicate player market")
            value = verified.get((game_id, pid)) if prop["key"] == "pass_int" else None
            actual, result = grade._prop_result(prop, prop.get("lean") or "over", entry, value)
            status = {"hit":"win", "miss":"loss", "unresolved":"unknown"}.get(result, result)
            output[key] = dict(commit=revision, archive_saved_at=archive["saved_at"], player_id=pid,
                               game_id=game_id, name=player["name"], team=player["team"], pos=player["pos"],
                               key=prop["key"], line=prop["line"], line_from=prop["line_from"],
                               proj=prop.get("proj"), adj=prop.get("adj"), lean=prop.get("lean"),
                               observed=actual, grade=status if prop.get("lean") else "none")
    return output


def line_changes(before, after):
    rows = []
    for key in sorted(before.keys() | after.keys()):
        original, retained = before.get(key), after.get(key)
        if not original or not retained:
            changes = ["absent_later" if original else "present_only_later"]
        else:
            changes = [name for name in COLUMNS if original[name] != retained[name]]
        if changes:
            a = (original or {}).get("grade", "absent")
            b = (retained or {}).get("grade", "absent")
            rows.append(dict(identity=key, earlier=original, retained=retained, changes=changes,
                             grade_changed=a != b and bool({a,b} - {"none","absent"})))
    return rows


def game_terms(game, final):
    check(all(game[k] == final[k] for k in ("id","home","away")), "event mismatch")
    h, a = final["home_score"], final["away_score"]
    spread, total = gamemodel.grade(game, game["ours"], h, a)
    price_h, price_a = (game["odds"]["ml_" + k] for k in ("home","away"))
    p = game["ours"]["home_win"]
    result = dict(game=game, spread=spread, total=total,
                  outright="tie" if h == a else "hit" if (p > .5) == (h > a) else "miss")
    if not all(type(value) in (int, float) and abs(value) >= 100 for value in (price_h, price_a)):
        return result
    decimal_h, decimal_a = (1 + (v / 100 if v > 0 else -100 / v) for v in (price_h, price_a))
    market = decimal_a / (decimal_h + decimal_a)
    ev_h, ev_a = p * decimal_h - 1, (1 - p) * decimal_a - 1
    home_bet = ev_h > ev_a
    result.update(book_favorite="tie" if h == a else "hit" if (market > .5) == (h > a) else "miss",
                  no_vig_home=market, hypothetical_edge=max(ev_h, ev_a),
                  hypothetical_net_units=0 if h == a else (decimal_h if home_bet else decimal_a) - 1
                  if home_bet == (h > a) else -1)
    return result


def game_summary(rows, key):
    terms = [r[key] for r in rows]
    result = {"games":len(terms)}
    for field in ("spread", "total", "outright", "book_favorite"):
        result[field] = Counter(x.get(field) or "no_decision" for x in terms)
    for field in ("model", "market"):
        sample = [(v["game"]["ours"]["home_win"] if field == "model" else v["no_vig_home"],
                   int(r["home_score"] > r["away_score"])) for r,v in zip(rows, terms)
                  if r["home_score"] != r["away_score"] and "no_vig_home" in v]
        result[field] = dict(n=len(sample), brier=sum((p-y)**2 for p,y in sample) / len(sample),
                             log_loss=-sum(math.log(p if y else 1-p) for p,y in sample) / len(sample))
    net = [x["hypothetical_net_units"] for x in terms if x.get("hypothetical_edge",0) > 1e-10]
    result["hypothetical_one_unit"] = dict(count=len(net), wins=sum(v>0 for v in net),
                                           losses=sum(v<0 for v in net), tie_refunds=net.count(0),
                                           units=sum(net), venue_settlement="UNKNOWN", executable_price="UNKNOWN")
    return result


def dated_review(revisions, locks):
    # The existing validator binds every supplemental INT field to a player and event.
    ints = {key:value for archive in grade.verified_int_outcomes().values() for key,value in archive.items()}
    check(len(ints) == 88, "interception scope")
    rows = {START:{}, RETAINED:{}}
    games = []
    weeks = {}
    for week in range(4, 15):
        path = f"output/data/archive/2026_w{week:02d}.json"
        retained = read(DATED, path, locks)
        board_path = f"output/data/weeks/2026_w{week:02d}.json" if week < 14 else "output/data/week.json"
        results = read(DATED, board_path, locks)
        stats = read(DATED, f"data/cache/stat-keys-presence-strict-v3/stats_2026_{week:02d}.json", locks)
        check(results["week"] == week and results["season"] == 2026, "final period")
        final = {g["id"]:g for g in results["games"] if g["state"] == "post" and
                 (g.get("completed") is True or (week == 4 and "completed" not in g and g["detail"] == "Final"))}
        for game in retained["games"]:
            gid = game["id"]
            if gid not in final or game.get("ours_late") or not game.get("ours"):
                continue
            origin = next(r for r in reversed(revisions) if r["week"] == week and
                          instant(r["committed_at"]) < instant(game["kickoff"]))
            original = read(origin["commit"], path, locks)
            pre = next(g for g in original["games"] if g["id"] == gid)
            check(not pre["ours_late"] and instant(pre["kickoff"]) == instant(game["kickoff"])
                  and instant(original["saved_at"]) < instant(game["kickoff"]), "pregame archive")
            games.append(dict(game_id=gid, week=week, original=origin, retained_source=DATED,
                              core=5 <= week <= 13 and gid != "401872980",
                              home_score=final[gid]["home_score"], away_score=final[gid]["away_score"],
                              earlier=game_terms(pre,final[gid]), retained=game_terms(game,final[gid])))
            for label, archive, commit in ((START, original, origin["commit"]), (RETAINED, retained, DATED)):
                rows[label].update(prop_rows(archive,gid,stats,ints,commit))
        weeks[week] = retained["saved_at"]
    return rows, games, weeks


def validate_against_audit(evidence, rows, games, changes):
    def records(file):
        with (evidence / file).open(encoding="utf-8-sig") as stream:
            return list(csv.DictReader(stream))
    source = records("NFL_Game_Audit.csv")
    by_game = {g["game_id"]:g for g in games}
    check(len(source) == len(by_game) == len(games), "game count")
    for record in source:
        game = by_game[record["game_id"]]
        check(game["original"]["commit"] == record["last_pre_start_archive_commit"], "commit chronology")
        check((game["home_score"], game["away_score"]) == (int(record["home_final"]),int(record["away_final"])),
              "final scores")
        check(game["original"]["committed_at"] == record["last_pre_start_archive_commit_utc"]
              and game["original"]["saved_at"] == record["pre_archive_saved_at"], "archive clocks")
        for prefix, key in (("original_", "earlier"), ("later_", "retained")):
            item = game[key]
            odds, model = item["game"]["odds"], item["game"]["ours"]
            for field in ("ml_home", "ml_away", "spread", "total"):
                check(float(record[prefix + field]) == odds[field], "market term " + field)
            for field in ("spread", "total"):
                check(record[prefix + field + "_pick"] == (model["lean_" + field] or "")
                      and record[prefix + field + "_grade"] == (item[field] or ""), "side or grade")
            check(float(record[prefix + "home_win"]) == model["home_win"], "home probability")
    seen = set()
    for r in records("NFL_statistical_replay.csv"):
        key = (r["game_id"],r["player_id"],r["key"])
        item = rows[r["edition"]][key]
        check((r["edition"],key) not in seen, "duplicate audit case")
        seen.add((r["edition"],key))
        for field in ("observed","line","proj","adj"):
            check(item[field] == (float(r[field]) if r[field] else None), "audit field " + field + repr(key))
        check(r["sha"] == item["commit"] and r["grade"] == item["grade"] and
              r["line_from"] == item["line_from"] and r["lean"] == (item["lean"] or ""), "audit identity")
    check(len(seen) == sum(map(len, rows.values())), "audit row count")
    for filename, changed_only in (("NFL_Prop_Archive_Changes.csv",False), ("NFL_changed_lean_results.csv",True)):
        identities = {(r["game_id"],r["player_id"],r["key" if changed_only else "market"]) for r in records(filename)}
        check(identities == {r["identity"] for r in changes if r["grade_changed"] or not changed_only}, filename)


def correction(bundle):
    """Deltas from public Website sources only. Never overwrite an issue or grade."""
    changed_terms = []
    markets = bundle["changes"]
    by_event = defaultdict(list)
    for row in markets:
        by_event[row["identity"][0]].append(row)

    def detail(doc):
        game = doc["game"]
        return dict(home_win=game["ours"]["home_win"], model_outright_grade=doc["outright"],
                    line_home=game["odds"]["spread"], total=game["odds"]["total"],
                    ml_home=game["odds"]["ml_home"], ml_away=game["odds"]["ml_away"],
                    book_favorite_grade=doc["book_favorite"], spread_side=game["ours"]["lean_spread"],
                    total_side=game["ours"]["lean_total"], spread_grade=doc["spread"],
                    total_grade=doc["total"])

    def summarize(tag, event=None):
        return Counter(x["grade"] for x in bundle["rows"][tag] if not event or x["game_id"] == event)

    for entry in bundle["games"]:
        old, new = detail(entry["earlier"]), detail(entry["retained"])
        event = entry["game_id"]
        fields = [k for k in old if old[k] != new[k]]
        if not fields and event not in by_event:
            continue
        item = dict(game_id=event, week=entry["week"], core=entry["core"],
                    kickoff=entry["earlier"]["game"]["kickoff"],
                    last_prestart_commit=entry["original"]["commit"],
                    committed_at=entry["original"]["committed_at"], saved_at=entry["original"]["saved_at"],
                    changed_fields=fields, home=entry["earlier"]["game"]["home"],
                    away=entry["earlier"]["game"]["away"], home_score=entry["home_score"],
                    away_score=entry["away_score"], earlier=old, retained=new)
        if event in by_event:
            item["market_rows"] = len(by_event[event])
            item["changed_grade_states"] = sum(x["grade_changed"] for x in by_event[event])
            item["all_prop_positions"] = {k:summarize(k,event) for k in (START, RETAINED)}
        changed_terms.append(item)

    recovered = summarize(RETAINED)
    for delta in markets:
        if delta["retained"]:
            recovered[delta["retained"]["grade"]] -= 1
        if delta["earlier"]:
            recovered[delta["earlier"]["grade"]] += 1
    check(recovered == summarize(START), "edition change list does not conserve all grades")
    boundary = next(x for x in bundle["revisions"] if x["commit"] == CROSSED)
    return dict(schema="website-archive-statistical-diagnostic-2026-12-13-v1", season=2026,
                retention_commit=DATED,
                quotation_clocks="UNKNOWN", venue_settlement="UNKNOWN",
                comparison="Same final outcomes, one position per event/player/stat. Both editions preserved.",
                earlier_rule="Latest first-parent archive change strictly before scheduled kickoff by save and commit.",
                scope="Dec 13 diagnostic only. Final games exclude late game models, late players and non-DK/Sleeper lines. No anytime-TD. Does not certify actual execution or publication time.",
                core_rule="Week 5 to 13 inclusive except 401872980, matching the dated audit subset.",
                boundary_401873007=boundary,
                grade_key="none = no lean, unknown = unresolved lean, null row = market absent",
                change_key="identity = event / player / stat. A change of book or threshold creates different terms.",
                price_units="American moneyline. line_home is the signed home handicap.",
                source_sha256=bundle["source_locks"],
                verified_passing_int_index_sha256=grade.INT_INDEX_SHA256,
                market_changes=markets, event_changes=changed_terms,
                retained=summarize(RETAINED), restored_by_deltas=recovered)


def run(destination, evidence=None):
    destination.mkdir(exist_ok=False)
    revisions = history()
    roster, transitions, moves, inactive = membership(revisions)
    locks = {}
    rows, games, saved_at = dated_review(revisions, locks)
    changes = line_changes(rows[START], rows[RETAINED])
    if evidence:
        validate_against_audit(evidence, rows, games, changes)
    core = [g for g in games if g["core"]]
    crossing = read(CROSSED, "output/data/archive/2026_w06.json", locks)
    boundary = next(g for g in crossing["games"] if g["id"] == "401873007")
    report = dict(schema="website-dec14-archive-readback-v1", dated_revision=DATED, timeline_through=CURRENT,
                  verification="ROW_PARITY_WITH_SUPPLIED_AUDIT" if evidence else "GIT_RECONSTRUCTION_ONLY",
                  pregame_eligibility="Strictly earlier saved and Git commit times. External publication and original quote clocks unverified.",
                  games=len(games), core_games=len(core), roster=roster,
                  saved_at=saved_at, archive_positions={v:len(records) for v,records in rows.items()},
                  decisions={v:Counter(x["grade"] for x in records.values()) for v,records in rows.items()},
                  changes=Counter(v["changes"][0] if not v["earlier"] or not v["retained"] else "changed" for v in changes),
                  changed_grade_states=sum(v["grade_changed"] for v in changes),
                  core={k:game_summary(core,k) for k in ("earlier","retained")},
                  included={k:game_summary(games,k) for k in ("earlier","retained")},
                  changed_core_terms={k:sum(g["earlier"]["game"]["odds"][k] != g["retained"]["game"]["odds"][k]
                                            for g in core) for k in ("spread","total","ml_home","ml_away")},
                  boundary=dict(commit=CROSSED, event=boundary,
                                saved_at=crossing["saved_at"], seconds_after_scheduled_kickoff=(
                                    instant(crossing["saved_at"]) - instant(boundary["kickoff"])).total_seconds()))
    private = dict(transitions=transitions, team_changes=moves, inactive=inactive, revisions=revisions,
                   source_locks=locks, changes=changes, games=games, rows={k:list(v.values()) for k,v in rows.items()})
    compressed = gzip.compress(json.dumps(private,sort_keys=True,separators=(",",":"),allow_nan=False).encode(),mtime=0)
    report["reconstruction_sha256"] = hashlib.sha256(compressed).hexdigest()
    public = correction(private)
    correction_bytes = (json.dumps(public, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    (destination / "CORRECTION.json").write_bytes(correction_bytes)
    report["correction_sha256"] = hashlib.sha256(correction_bytes).hexdigest()
    (destination / "PRIVATE_EDITION_REVIEW.json.gz").write_bytes(compressed)
    (destination / "ARCHIVE_REVIEW.json").write_text(json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fresh_private_directory", type=Path)
    parser.add_argument("--audit-evidence", type=Path)
    args = parser.parse_args()
    run(args.fresh_private_directory, args.audit_evidence)
