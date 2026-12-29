"""Offline intake candidate. No writer, automatic refresh, odds or wagering."""
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from datetime import datetime, timezone
import math

import sources
from books import (CORE, MARKETS, PREGAME, SLEEPER_LINES, SLEEPER_MARKETS, _ref_id,
                   norm_name)


class PropRows(list):
    """Backward compatible thresholds. Callers must inspect status before any coverage claim."""
    def __init__(self):
        super().__init__()
        self.flags = set()
        self.pages = []

    @property
    def status(self):
        return next((v for v in ("failed", "identity_conflict", "partial", "stale", "unverified")
                     if v in self.flags), "loaded" if self else "empty")


class LineMap(dict):
    def __init__(self):
        super().__init__()
        self.audit = PropRows()
        self.events = {}

    @property
    def status(self):
        return self.audit.status if self.audit.flags else ("loaded" if self else "empty")


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


def _clock(row, now, max_age):
    stamp = row.get("lastUpdated") or row.get("updated_at")
    if not stamp:
        return "unverified"
    try:
        t = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        age = (now - t).total_seconds()
    except (TypeError, ValueError, OverflowError):
        return "identity_conflict"
    return "identity_conflict" if age < 0 else "stale" if max_age is not None and age > max_age else None


def game_props(game_id, *, now=None, max_age=None, retain=None):
    """One event. Retention callback is private and optional. No quoted price is inferred."""
    url = f"{CORE}/events/{game_id}/competitions/{game_id}/odds/{PREGAME}/propBets"
    out = PropRows()
    items = []
    pages = count = None
    for page in range(1, 101):
        params = {"limit": 1000}
        if page > 1:
            params["page"] = page
        try:
            data = sources.get_json(url, params)
            if retain:
                retain(url, params, data)
        except Exception:
            out.flags.add("partial" if items else "failed")
            return out
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            out.flags.add("partial" if items else "failed")
            return out
        if page == 1:
            pages, count = data.get("pageCount"), data.get("count")
        if (type(pages) != int or type(count) != int or not 0 <= pages <= 100 or count < 0
                or data.get("pageIndex") != page or data.get("pageCount") != pages
                or data.get("count") != count or (not pages and count)):
            out.flags.add("partial")
            return out
        items.extend(data["items"])
        out.pages.append((page, len(data["items"])))
        if page >= pages:
            break
    if len(items) != count:
        out.flags.add("partial")
        return out
    quotes = defaultdict(set)
    bad = set()
    now = now or datetime.now(timezone.utc)
    for item in items:
        try:
            key = MARKETS.get(item.get("type", {}).get("name"))
            if not key:
                continue
            athlete = _ref_id(item["athlete"]["$ref"], "athletes")
            uid = athlete, key
            event = item["competition"]["$ref"]
            provider = _ref_id(item["provider"]["$ref"], "casinos")
            current = item["current"]["target"]["value"]
            opened = (item.get("open") or {}).get("target", {}).get("value")
            flag = _clock(item, now, max_age)
            if (not athlete or _ref_id(event,"events") != str(game_id)
                    or _ref_id(event,"competitions") != str(game_id) or provider != PREGAME
                    or not _number(current) or opened is not None and not _number(opened)):
                flag = "identity_conflict"
            if flag:
                out.flags.add(flag)
                if flag != "unverified" or max_age is not None:
                    bad.add(uid)
                    continue
            quotes[uid].add((opened, current))
        except (AttributeError, TypeError, KeyError):
            out.flags.add("partial")
    for uid, lines in sorted(quotes.items()):
        if len(lines) != 1:
            out.flags.add("identity_conflict")
        elif uid not in bad:
            out.append((*uid, *next(iter(lines))))
    return out


def week_lines(season, week, game_ids, players, espn_ids=None, *, info=None, teams=None, **options):
    """{sleeper_id: {key: {"open": x, "close": y}}} for the given games.

    players: Sleeper id -> {"name", "team", "espn_id" (optional)}.
    espn_ids: if given, filled with Sleeper id -> ESPN athlete id for every player matched.
    """
    game_ids = tuple(game_ids)
    with ThreadPoolExecutor(8) as pool:
        per_game = list(pool.map(lambda g: game_props(g, **options), game_ids))
    out = LineMap()
    rows = []
    for game, batch in zip(game_ids, per_game):
        out.events[str(game)] = batch.status
        out.audit.flags.update(batch.flags)
        if "failed" in out.audit.flags and any(g.status != "failed" for g in per_game):
            out.audit.flags.discard("failed")
            out.audit.flags.add("partial")
        rows.extend((str(game), *r) for r in batch)
    if not rows:
        return out
    by_espn, by_name = defaultdict(set), defaultdict(set)
    for pid, player in players.items():
        if player.get("espn_id"):
            by_espn[str(player["espn_id"])].add(pid)
        if player.get("name"):
            by_name[norm_name(player["name"]), player["team"]].add(pid)
    info, teams = info or {}, teams or {}
    mapped, identities = [], defaultdict(set)
    for game, athlete, key, opened, current in rows:
        ids = by_espn.get(athlete)
        if not ids and athlete in info:
            out.audit.flags.add("unverified")
            a = info[athlete]
            ids = by_name.get((norm_name(a["name"] or ""), teams.get(a["team_id"])))
        if not ids or len(ids) != 1:
            out.audit.flags.add("identity_conflict" if ids else "partial")
            continue
        pid, = ids
        identities[pid].add((game, athlete))
        mapped.append((pid, game, athlete, key, opened, current))
    for pid, game, athlete, key, opened, current in mapped:
        player = players[pid]
        if (len(identities[pid]) != 1 or str(player.get("game_id") or game) != game
                or str(player.get("espn_id") or athlete) != athlete):
            out.audit.flags.add("identity_conflict")
            continue
        if not player.get("game_id"):
            out.audit.flags.add("unverified")
        out.setdefault(pid, {})[key] = {"open": opened, "close": current}
        if espn_ids is not None:
            espn_ids[pid] = athlete
    return out


def sleeper_lines(*, now=None, max_age=None, retain=None):
    """Sleeper contract multipliers only. Never use as straight decimal odds."""
    out = LineMap()
    params = {"dynamic": "true", "include_preseason": "true", "eg": "15.control"}
    try:
        data = sources.get_json(SLEEPER_LINES, params)
        if retain:
            retain(SLEEPER_LINES, params, data)
    except Exception:
        data = None
    if not isinstance(data, list):
        out.audit.flags.add("failed")
        return out
    now = now or datetime.now(timezone.utc)
    values = defaultdict(set)
    invalid = set()
    fields = ("sport", "subject_type", "subject_id", "wager_type", "game_id", "game_status",
              "line_type", "outcome_value", "period", "subject_position", "market_id")
    for market in data:
        ids = []
        try:
            options = market["options"]
            relevant = [o for o in options if o.get("sport") == "nfl" and o.get("subject_type") == "player"
                        and o.get("game_status") == "pre_game" and o.get("line_type") == "normal"
                        and o.get("wager_type") in SLEEPER_MARKETS
                        and (o["wager_type"] != "interceptions" or o.get("subject_position") == "QB")]
            if not relevant:
                continue
            ids = [(str(o.get("subject_id")), SLEEPER_MARKETS[o["wager_type"]]) for o in relevant]
            sides = {o["outcome"]: o for o in relevant}
            o = relevant[0]
            line = o.get("outcome_value")
            if (len(relevant) != 2 or len(options) != 2 or set(sides) != {"over", "under"}
                    or not all(all(x.get(k) == o.get(k) for k in fields) for x in relevant)
                    or not o.get("subject_id") or not _number(line)
                    or o.get("period") not in (None, "full_game", "game")):
                invalid.update(ids)
                out.audit.flags.add("identity_conflict")
                continue
            flags = {_clock(x, now, max_age) for x in relevant}
            if market.get("lastUpdated") or market.get("updated_at"):
                flags.add(_clock(market, now, max_age))
            if not o.get("game_id"):
                flags.add("unverified")
            flags.discard(None)
            out.audit.flags.update(flags)
            if flags - {"unverified"} or (flags and max_age is not None):
                invalid.update(ids)
                continue
            if any(type(x.get("payout_multiplier")) is bool for x in options):
                raise ValueError
            multipliers = tuple(float(sides[s]["payout_multiplier"]) for s in ("over", "under"))
            if not all(math.isfinite(v) and v > 0 for v in multipliers):
                raise ValueError
            values[ids[0]].add((o.get("game_id"), line, *multipliers))
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
            invalid.update(ids)
            out.audit.flags.add("partial")
    for (pid, key), pairs in sorted(values.items()):
        if len(pairs) != 1 or (pid, key) in invalid:
            out.audit.flags.add("identity_conflict")
            continue
        _, line, over, under = next(iter(pairs))
        out.setdefault(pid, {})[key] = dict(line=line, over=over, under=under)
    return out
