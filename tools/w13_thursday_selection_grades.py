"""Append statistical grades for the actual Thursday W13 full-slate ranking.

The existing writer supplies its native final-game and presence-aware player
sources. The ordered original comes from the server-confirmed issuance commit.
No current ranking, network lookup, Wednesday registration or feature update.
"""
import json
from pathlib import Path
import subprocess

from classic_failure_v1 import immutable as install_immutable
import weekly_comparison_v1 as weekly

REVISION = "8534e47038645f9deb832c01528f2f48de4c3546"
RANKING = "43e4b221452080fc6ae0cbb0fcec6f12ab24d4481a29ad2ea4247b1dfd502f2f"
BOARD = "9345e6c997a02cd4d190288b5b9eddfe69d0019fa3a8c3b643cceeacf62fef1c"
ORIGIN = "ABC-COMMON-W13-20261204T004500Z-v1"
OUTPUT = "output/data/weekly-comparison-v1/2026/w13/thursday"


def original(root, path, expected):
    body = subprocess.check_output(["git", "show", REVISION + ":" + path], cwd=root)
    weekly.require(weekly.sha(body) == expected, "THURSDAY_ORIGINAL_BYTES")
    return json.loads(body)


def native_entry(board, who, entry, kickoff, at):
    if not isinstance(entry, dict):
        return None
    presence = (entry.get("stats") or {}).get("_presence")
    if not isinstance(presence, dict):
        return None
    source = presence.get("source_context") or {}
    role = who.get("pos")
    if (not role or entry.get("pos") != role or (presence.get("original_row") or {}).get("position") != role
            or source.get("adapter") != "sleeper-week-stats-v1" or not source.get("observed_at_utc")):
        return None
    if not kickoff < weekly.instant(source["observed_at_utc"]) <= at:
        return None
    return weekly.grade._bound_stats(board, who, entry, game_id=who["game_id"])


def grade_lists(ranking, board, current, stats, at):
    for source in (board, current, ranking):
        weekly.require((source["season"], source["week"]) == (2026, 13), "THURSDAY_PERIOD")
    weekly.require(ranking["display_board_sha256"] == BOARD, "THURSDAY_RANKING_BOARD")
    players = {(p["game_id"], p["id"]): p for p in board["players"]}
    games = {game["id"]: game for game in board["games"]}
    latest = {game["id"]: game for game in current["games"]}
    weekly.require(len(latest) == len(current["games"]), "THURSDAY_DUPLICATE_GAME")
    output = {}
    for side in ("over", "under"):
        rows = []
        for rank, pick in enumerate(ranking["picks"][side], 1):
            gid, pid = pick["game_id"], pick["player_id"]
            who = players[gid, pid]
            weekly.require(pick["direction"] == side and pick["line_from"] in ("dk", "sleeper")
                           and weekly.number(pick["line"]), "THURSDAY_ORIGINAL_OFFER")
            old, game = games[gid], latest.get(gid)
            actual, status = None, "pending_game"
            if game is None:
                status = "missing_game_evidence"
            elif (old["home"], old["away"]) != (game["home"], game["away"]):
                status = "conflicting_game_identity"
            elif game.get("completed") is True and game.get("state") == "post" and weekly.instant(game["kickoff"]) < at:
                bound = native_entry(board, who, stats.get(pid), weekly.instant(game["kickoff"]), at)
                actual, status = weekly.grade._prop_result(pick, side, bound)
            rows.append(dict(rank=rank, player_id=pid, name=who["name"], game_id=gid, category=pick["key"],
                             direction=side, line=pick["line"], line_from=pick["line_from"],
                             actual=actual, result=status, venue_settlement="UNVERIFIED"))
        weekly.require(len(rows) == 12 and len({r["player_id"] for r in rows}) == 12, "THURSDAY_RANK_SCOPE")
        output[side] = rows
    legs = output["under"][:6]
    outcomes = [leg["result"] for leg in legs]
    ticket = "FAILED" if "miss" in outcomes else "ALL_HIT" if outcomes == ["hit"] * 6 else "UNRESOLVED"
    return dict(origin=ORIGIN, original_revision=REVISION, original_board_sha256=BOARD,
                original_ranking_sha256=RANKING, schema_version="w13-thursday-statistical-list-grades-v1",
                grader_version=weekly.grade.GRADING_VERSION, original_quote_times="UNKNOWN",
                lists=output, first_six=dict(legs=legs, statistical_ticket=ticket, venue_settlement="UNVERIFIED"))


def append(root="."):
    latest_path = "output/data/week.json"
    current, body = weekly.read(root, latest_path)
    if (current["season"], current["week"]) != (2026, 13):
        latest_path = "output/data/weeks/2026_w13.json"
        if not weekly.safe_path(root, latest_path).is_file():
            return dict(state="PENDING_W13_FINAL_SOURCE")
        current, body = weekly.read(root, latest_path)
    stats_path = "data/cache/stat-keys-presence-strict-v3/stats_2026_13.json"
    if not weekly.safe_path(root, stats_path).is_file():
        return dict(state="PENDING_W13_STRICT_STATS")
    stats, stats_body = weekly.read(root, stats_path)
    board = original(root, "output/data/week.json", BOARD)
    ranking = original(root, "output/data/weekly-selected-rankings/" + RANKING + ".json", RANKING)
    result = grade_lists(ranking, board, current, stats, weekly.live_now())
    result["sources"] = dict(final_games_path=latest_path, final_games_sha256=weekly.sha(body),
                             native_stats_path=stats_path, native_stats_sha256=weekly.sha(stats_body),
                             grader_code_sha256=weekly.sha(Path(weekly.grade.__file__).read_bytes()))
    path = OUTPUT + "/GRADE-" + weekly.digest(result) + ".json"
    target = weekly.safe_path(root, path)
    body = weekly.canonical(result)
    install_immutable(target, body)
    weekly.require(target.read_bytes() == body, "THURSDAY_GRADE_READBACK")
    return dict(path=path, state="APPENDED_OR_REOPENED_IDENTICAL", sha256=weekly.sha(body))


if __name__ == "__main__":
    print(json.dumps(append(), sort_keys=True))
