"""Sportsbook player prop lines: DraftKings, as carried by ESPN's odds API.

ESPN keeps each game's DraftKings props after the game ("open" and "current" lines; provider 100 is the pregame
book). A later refresh is a new observation. It must never overwrite an issued quote.

ESPN identifies players by ESPN athlete id. Sleeper only lists ESPN ids for some players, so the rest are matched
by name and team; ESPN athlete lookups are cached in data/cache/espn_athletes.json.
"""
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import sources

CORE = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl"
PREGAME = "100"   # DraftKings pregame; 200 is DraftKings live
ATHLETES = Path(__file__).resolve().parent.parent / "data" / "cache" / "espn_athletes.json"

# ESPN prop names -> our categories (full-game lines only, overtime included like our stats)
MARKETS = {
    "Total Passing Yards (incl. overtime)": "pass_yd",
    "Total Pass Completions (incl. overtime)": "pass_cmp",
    "Total Passing Attempts (incl. overtime)": "pass_att",
    "Total Passing Touchdowns (incl. overtime)": "pass_td",
    "Total Passing Interceptions (incl. overtime)": "pass_int",
    "Total Rushing Yards (incl. overtime)": "rush_yd",
    "Total Carries (incl. overtime)": "rush_att",
    "Total Receptions (incl. overtime)": "rec",
    "Total Receiving Yards (incl. overtime)": "rec_yd",
    "Total Rushing Plus Receiving Yards (incl. overtime)": "rush_rec_yd",
}


def norm_name(name):
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    name = re.sub(r"[.'’,]", "", name)
    name = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", name)
    return re.sub(r"\s+", " ", name).strip()


def _ref_id(ref, kind):
    m = re.search(rf"/{kind}/(\d+)", ref or "")
    return m.group(1) if m else None


def game_props(game_id, *, retain_quote=False):
    """[(espn_athlete_id, key, open_line, close_line)] for one game's DraftKings props. Empty if none posted."""
    url = f"{CORE}/events/{game_id}/competitions/{game_id}/odds/{PREGAME}/propBets"
    try:
        data = sources.get_json(url, {"limit": 1000})
    except Exception:
        return []
    out = []
    for item in (data or {}).get("items", []):
        key = MARKETS.get(item.get("type", {}).get("name"))
        athlete = _ref_id(item.get("athlete", {}).get("$ref"), "athletes")
        current = (item.get("current") or {}).get("target", {}).get("value")
        if not key or not athlete or current is None:
            continue
        opened = (item.get("open") or {}).get("target", {}).get("value")
        row = (athlete, key, opened, current)
        if retain_quote:
            refs = (("competition", "events", game_id), ("competition", "competitions", game_id),
                    ("provider", "casinos", PREGAME))
            if any(_ref_id((item.get(field) or {}).get("$ref"), kind) not in (None, str(expected))
                   for field, kind, expected in refs):
                continue
            # ESPN often supplies a threshold with neither price. The target
            # value and our historical Over count are never prices.
            side = item.get("current") or {}
            row += ({"game_id": game_id, "espn_id": athlete, "provider": PREGAME,
                     "market": item["type"]["name"], "period": "FULL_GAME_INCL_OT",
                     "source_updated_at": item.get("lastUpdated"), "quote_at": None,
                     "price_unit": "AMERICAN", "over": _american(side.get("overOdds")),
                     "under": _american(side.get("underOdds"))},)
        out.append(row)
    return out


def _load_athletes():
    try:
        return json.loads(ATHLETES.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _fetch_athlete(season, espn_id):
    try:
        a = sources.get_json(f"{CORE}/seasons/{season}/athletes/{espn_id}")
    except Exception:
        return espn_id, None
    return espn_id, {"name": a.get("displayName"), "team_id": _ref_id(a.get("team", {}).get("$ref"), "teams")}


def athlete_lookup(season, espn_ids):
    """ESPN athlete id -> {name, team_id}, fetching (in parallel) only ids not already cached."""
    cache = _load_athletes()
    missing = [i for i in espn_ids if i not in cache]
    if missing:
        with ThreadPoolExecutor(8) as pool:
            for espn_id, info in pool.map(lambda i: _fetch_athlete(season, i), missing):
                if info:
                    cache[espn_id] = info
        ATHLETES.parent.mkdir(parents=True, exist_ok=True)
        ATHLETES.write_text(json.dumps(cache, separators=(",", ":"), sort_keys=True))
    return cache


def espn_team_codes(season, week, observed_states=None):
    """ESPN team id -> team code (Sleeper's), from that week's scoreboard."""
    codes = {}
    for e in sources.scoreboard(season, week).get("events", []):
        if observed_states is not None:
            observed_states[e["id"]] = e["competitions"][0]["status"]["type"]["state"]
        for c in e["competitions"][0]["competitors"]:
            codes[c["team"]["id"]] = sources.team_code(c["team"]["abbreviation"])
    return codes


def week_lines(season, week, game_ids, players, espn_ids=None, *, event_by_team=None, observed_states=None):
    """{sleeper_id: {key: {"open": x, "close": y}}} for the given games.

    players: Sleeper id -> {"name", "team", "espn_id" (optional)}.
    espn_ids: if given, filled with Sleeper id -> ESPN athlete id for every player matched.
    """
    with ThreadPoolExecutor(8) as pool:
        read = partial(game_props, retain_quote=True) if event_by_team is not None else game_props
        per_game = list(pool.map(read, game_ids))
    rows = [r for g in per_game for r in g]
    if not rows:
        return {}
    by_espn = {str(p["espn_id"]): pid for pid, p in players.items() if p.get("espn_id")}
    by_name = {(norm_name(p["name"]), p["team"]): pid for pid, p in players.items() if p.get("name")}
    unknown = sorted({a for a, *_ in rows if a not in by_espn})
    info = athlete_lookup(season, unknown) if unknown else {}
    teams = espn_team_codes(season, week, observed_states)
    out = {}
    for athlete, key, opened, current, *extra in rows:
        pid = by_espn.get(athlete)
        if not pid and athlete in info:
            a = info[athlete]
            pid = by_name.get((norm_name(a["name"] or ""), teams.get(a["team_id"])))
        if pid:
            if extra and (event_by_team.get(players[pid]["team"]) != extra[0]["game_id"]
                          or (players[pid].get("espn_id") and str(players[pid]["espn_id"]) != athlete)):
                continue
            out.setdefault(pid, {})[key] = {"open": opened, "close": current, **(extra[0] if extra else {})}
            if espn_ids is not None:
                espn_ids[pid] = athlete
    return out


# ---------------------------------------------------------------- Sleeper Picks

SLEEPER_LINES = "https://api.sleeper.app/lines/available"
SLEEPER_MARKETS = {
    "passing_yards": "pass_yd", "pass_completions": "pass_cmp", "passing_attempts": "pass_att",
    "passing_touchdowns": "pass_td", "interceptions": "pass_int", "rushing_yards": "rush_yd",
    "rushing_attempts": "rush_att", "receptions": "rec", "receiving_yards": "rec_yd",
    "rushing_and_receiving_yards": "rush_rec_yd",
}


def sleeper_lines():
    """{sleeper_id: {key: {"line": x, "over": payout, "under": payout}}} for NFL games not yet started.

    Sleeper Picks takes lines down at kickoff, so these only exist before each game. The scheduled build saves them
    then, and they stay frozen with the rest of the game's entries.
    """
    data = sources.get_json(SLEEPER_LINES, {"dynamic": "true", "include_preseason": "true", "eg": "15.control"}) or []
    out = {}
    for market in data:
        opts = market.get("options") or []
        if not opts or opts[0].get("sport") != "nfl" or opts[0].get("subject_type") != "player":
            continue
        o = opts[0]
        key = SLEEPER_MARKETS.get(o.get("wager_type"))
        if not key or o.get("line_type") != "normal" or o.get("game_status") != "pre_game":
            continue
        if key == "pass_int" and o.get("subject_position") != "QB":
            continue  # defensive interceptions use the same market name
        # Never pair two different subjects, periods or events as one quote.
        identity = ("sport", "subject_id", "subject_type", "game_id", "wager_type",
                    "line_type", "game_status", "period")
        by_side = {x.get("outcome"): x for x in opts if all(x.get(k) == o.get(k) for k in identity)}
        line = by_side.get("over", o).get("outcome_value")
        if line is None:
            continue
        def mult(side):
            item = by_side.get(side, {})
            value = item.get("payout_multiplier")
            return float(value) if item.get("outcome_value") == line and value is not None else None
        out.setdefault(str(o["subject_id"]), {})[key] = {
            "line": line, "over": mult("over"), "under": mult("under"),
            "player_id": str(o["subject_id"]), "source_event_id": o.get("game_id"),
            "market": o["wager_type"], "period": o.get("period"), "quote_at": None,
            "price_unit": "SLEEPER_PAYOUT_MULTIPLIER"}
    return out


# ---------------------------------------------------------------- game lines

def _american(x):
    try:
        price = float(x)
        return int(price) if price.is_integer() and abs(price) >= 100 else None
    except (TypeError, ValueError, OverflowError):
        return None


def game_odds(game_id):
    """DraftKings' pregame game lines for one game (frozen at kickoff), or None.

    spread is the home team's (negative = home favored); implied points split the total by the spread.
    """
    try:
        data = sources.get_json(f"{CORE}/events/{game_id}/competitions/{game_id}/odds")
    except Exception:
        return None
    item = next((i for i in (data or {}).get("items", []) if i.get("provider", {}).get("id") == PREGAME), None)
    if not item or item.get("overUnder") is None or item.get("spread") is None:
        return None
    if any(_ref_id(item.get("$ref"), kind) not in (None, str(game_id)) for kind in ("events", "competitions")):
        return None
    home, away = item.get("homeTeamOdds") or {}, item.get("awayTeamOdds") or {}
    spread, total = float(item["spread"]), float(item["overUnder"])
    opened = ((home.get("open") or {}).get("pointSpread") or {}).get("american")
    return {
        "game_id": game_id, "provider": PREGAME, "period": "FULL_GAME",
        "price_unit": "AMERICAN", "source_updated_at": item.get("lastUpdated"), "quote_at": None,
        "spread_home_price": _american(home.get("spreadOdds")), "spread_away_price": _american(away.get("spreadOdds")),
        "over_price": _american(item.get("overOdds")), "under_price": _american(item.get("underOdds")),
        "spread": spread, "total": total, "details": item.get("details"),
        "spread_open": float(opened) if opened not in (None, "") else None,
        "ml_home": _american(home.get("moneyLine")), "ml_away": _american(away.get("moneyLine")),
        "home_pts": round((total - spread) / 2, 1), "away_pts": round((total + spread) / 2, 1),
    }
