"""Reopen c7708345 retained records and original W13 Thursday list.

Run in the Website review checkout, with the pinned Website data and the
private grading-source exchange unpacked. No network or publication.
"""
from pathlib import Path
import argparse
import json

import dec14_outcomes as evidence
import dec14_frozen as frozen
from dec14_outcomes import check, grade, canonical, sha

DATA = Path("output/data")
THURSDAY = "8534e47038645f9deb832c01528f2f48de4c3546"
THURSDAY_BOARD = "9345e6c997a02cd4d190288b5b9eddfe69d0019fa3a8c3b643cceeacf62fef1c"
THURSDAY_ORDER = "43e4b221452080fc6ae0cbb0fcec6f12ab24d4481a29ad2ea4247b1dfd502f2f"


def write(out, name, value):
    content = canonical(value) + b"\n"
    target = out / name
    with target.open("xb") as stream:
        stream.write(content)
    check(target.read_bytes() == content, "READBACK")
    print(name, sha(content))


def thursday(finals, stats, supplemental):
    board, _ = frozen.reopen(THURSDAY, "output/data/week.json", THURSDAY_BOARD)
    ranking, _ = frozen.reopen(THURSDAY, "output/data/weekly-selected-rankings/" +
                               THURSDAY_ORDER + ".json", THURSDAY_ORDER)
    check(ranking["display_board_sha256"] == THURSDAY_BOARD and board["week"] == 13, "ORDER")
    players = {(p["game_id"],p["id"]):p for p in board["players"]}
    games = {g["id"]:g for g in board["games"]}
    results = {g["id"]:g for g in finals["games"]}
    output = {}
    for side, rows in ranking["picks"].items():
        check(len(rows) == len({p["player_id"] for p in rows}) == 12, "RANKED_PLAYERS")
        graded = []
        for rank, pick in enumerate(rows, 1):
            gid, pid, key = pick["game_id"], pick["player_id"], pick["key"]
            player, game = players[gid,pid], games[gid]
            check(gid != "401873096" and pick["direction"] == side and pick["line_from"] in ("dk","sleeper")
                  and results[gid]["completed"] is True and results[gid]["state"] == "post"
                  and all(results[gid][k] == game[k] for k in ("home","away","kickoff")), "GAME_IDENTITY")
            entry = grade._bound_stats(board,player,stats.get(pid),game_id=gid)
            presence = (entry or {}).get("stats",{}).get("_presence",{})
            context = presence.get("source_context",{})
            check(presence.get("original_row",{}).get("position") == player["pos"] == entry["pos"]
                  and context.get("adapter") == "sleeper-week-stats-v1"
                  and evidence.instant(game["kickoff"]) < evidence.instant(context["observed_at_utc"]),
                  "APPEARANCE_IDENTITY")
            actual, result = grade._prop_result(pick,side,entry)
            item = dict(rank=rank, name=player["name"], pick=pick, native_actual=actual, native_result=result,
                        observed_at=context["observed_at_utc"], venue_settlement="UNKNOWN")
            if result == "unresolved":
                fact = supplemental[2026,13,gid,pid,key]
                check(fact["team"] == player["team"] and fact["position"] == player["pos"]
                      and grade.participation(entry) == "played" and fact["state"] == "known", "PLAYER")
                actual = fact["actual"]
                result = grade.result(side,actual,pick["line"])
                item["trace_sha256"] = fact["trace_sha256"]
            graded.append(dict(item,actual=actual,result=result))
        output[side] = graded
    first = output["under"][:6]
    check(any(r["result"] == "miss" for r in first), "ORIGINAL_TICKET_OUTCOME")
    return dict(origin="ABC-COMMON-W13-20261204T004500Z-v1", original=THURSDAY,
                board=THURSDAY_BOARD, ranking=THURSDAY_ORDER, quote_times="UNKNOWN",
                grading_source=frozen.CURRENT, supplement_sha256=evidence.LOCK, lists=output,
                first_six=first, first_six_statistical="FAILED", scope="Full slate. No KC-LAR legs.")


def run(source_dir, out):
    locked = json.loads(Path("pull/dec14_adjudication_v1.json").read_bytes())
    checks = grade.supplemental_outcomes()
    for path, digest in locked["inputs"].items():
        check(sha(Path(path).read_bytes()) == digest, "EXPECTED_DATA_AT_C7708345")
    source = evidence.Sources(source_dir)
    for name in ("slate4","slate14"):
        check(source.locks[name] == locked["sources"][name], "FINAL_SOURCE_LOCK")
    def stats(season,week):
        return json.loads(Path(f"data/cache/stat-keys-presence-strict-v3/stats_{season}_{week:02}.json").read_bytes())
    def slate(season,week):
        return json.loads((DATA/("week.json" if week == 14 else f"weeks/{season}_w{week:02}.json")).read_bytes())
    # W4 lacks the modern completed boolean. The original explicit final
    # scoreboard must corroborate each legacy game, team, score and kickoff.
    def scores(season,week):
        return {g["id"]:(g["home_score"],g["away_score"]) for g in slate(season,week)["games"]
                if source.is_final(g,week)}
    previous = json.loads((DATA/"track_record.json").read_bytes())
    report = grade.grade_all(DATA/"archive",stats,(2026,14),set(scores(2026,14)),scores)
    # These are already-collected bytes. Do not label a replay clock as the
    # time of finality, issue or source observation.
    report["latest_source_observation"] = max(s["observed_at"] for s in locked["sources"].values())
    report.pop("outcomes_collected_at")
    report["original_sha256"] = locked["inputs"]["output/data/track_record.json"]
    report["original_revision"] = frozen.CURRENT
    report["revision"] = grade.ADJUDICATION_VERSION
    for before, after in zip(previous["weeks"],report["weeks"],strict=True):
        check(before["week"] == after["week"] and before["ppr"] == after["ppr"]
              and before["games"] == after["games"] and not after["adjudication"]["conflicts"],"RETAINED_INTEGRITY")
        for name in ("top_over","top_under","leans"):
            old, new = before[name], after[name]
            check(sum(new[k] for k in ("hit","miss","dnp","push","missing_outcome","void","pending_game"))
                  == new["issued"] == new["requested"]-new["unfilled"],"DENOMINATOR")
            check(all(old[k] <= new[k] for k in ("hit","miss","dnp","push")), "OLD_DECISIONS")
            check(sum(old[k] for k in grade.RESULTS) == new["issued"]-new["pending_game"],"ORIGINAL_SCOPE")
            if name != "leans":
                for p,q in zip(old["picks"],new["picks"],strict=True):
                    check(all(v == q[k] for k,v in p.items() if k not in ("result","actual"))
                          and (p["result"] == "unresolved" or (p["actual"],p["result"]) == (q["actual"],q["result"])),
                          "SAVED_BET")
    out.mkdir(parents=True,exist_ok=True)
    write(out,"RETAINED_GRADE_V1.json",report)
    write(out,"W13_THURSDAY_FINAL.json",thursday(slate(2026,13),stats(2026,13),checks))
    print({k:v for k,v in report["cumulative"]["leans"].items() if k!="by_category"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    run(args.source,args.output)
