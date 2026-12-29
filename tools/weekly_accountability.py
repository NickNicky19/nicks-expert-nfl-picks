"""Offline, post-publication coverage index. No grade or model authority."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pull"))
from scoring import POSITION_CATEGORIES, component, stat_value, anytime_td_event

CATEGORIES = sorted(set().union(*POSITION_CATEGORIES.values()))


def index(rows, *keys):
    result = defaultdict(list)
    for i, row in enumerate(rows, 1):
        result[tuple(row.get(k) for k in keys)].append((i, row))
    return result


def present(value):
    return value is not None and value != ""


def inspect_player(season, week, key, stats, archive, games, finals):
    event, player = key
    rows = stats + archive
    role = rows[0][1].get("pos")
    if not all(isinstance(v, str) and v.strip() for v in key) or max(map(len, (stats, archive, games, finals))) > 1:
        return "identity_hold", None, None
    if not games:
        return "missing_game", None, None
    match = games[0][1]
    teams = {match.get("home"), match.get("away")}
    if (len(teams) != 2 or not all(map(present, teams)) or not role
            or {rows[0][1].get("team"), rows[0][1].get("opp")} != teams
            or any(any(r.get(k) != rows[0][1].get(k) for k in ("team", "opp", "pos")) for _, r in rows)
            or any(any(g.get(k) != match.get(k) for k in ("home", "away")) for _, g in finals)):
        return "identity_hold", None, None
    if not finals or finals[0][1].get("completed") is not True:
        return "final_unverified", None, None
    if not stats:
        return "missing_player", None, None
    row = stats[0][1]
    st = row.get("st") or {}
    meta = st.get("_presence") or {}
    if meta.get("kind") != "actual" or meta.get("version") != "nfl-data-presence-strict-v3":
        return "unbound_or_legacy", None, None
    src = meta.get("source_context") or {}
    raw = meta.get("original_row") or {}
    if (src.get("adapter") != "sleeper-week-stats-v1"
            or (src.get("season"), src.get("week")) != (season, week)
            or (raw.get("player_id"), raw.get("team"), raw.get("opponent"), raw.get("position"))
            != (player, row["team"], row["opp"], role)):
        return "source_hold", None, None
    try:
        clock = datetime.fromisoformat(src["observed_at_utc"])
        kick = datetime.fromisoformat(match["kickoff"])
        if (clock.tzinfo is None or clock <= kick or clock > datetime.now(timezone.utc)
                or datetime.fromisoformat(finals[0][1]["kickoff"]) != kick):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return "clock_hold", None, None
    raw_stats = raw.get("stats") or {}
    relevant = set(CATEGORIES) | {"rush_td", "rec_td", "rec_tgt", "off_snp", "tm_off_snp"}
    for k in relevant:
        if component(st, k) != component(raw_stats, k):
            return "component_hold", None, None
    for result, attempts in (("pass_cmp", "pass_att"), ("rec", "rec_tgt")):
        count, budget = [component(st, k)["value"] for k in (result, attempts)]
        if count is not None and budget is not None and count > budget:
            return "opportunity_hold", None, None
    snaps = component(st, "off_snp")["value"]
    team = component(st, "tm_off_snp")["value"]
    if snaps is None or snaps == 0:
        return "offense_unverified", None, None
    if snaps < 0 or int(snaps) != snaps or (team is not None and (snaps > team or int(team) != team)):
        return "snap_hold", None, None
    return "observed_fields_only", st, clock.isoformat()


def describe(cat, st):
    if cat == "fpts":
        return "chart_unsupported"
    if cat == "anytime_td":
        return "event_" + anytime_td_event(st)["state"].lower()
    v = stat_value(cat, st)
    if v is None:
        return "missing_component"
    fields = (["pass_att"] if cat.startswith("pass") else
              ["rec_tgt", "rush_att"] if cat == "rush_rec_yd" else
              ["rush_att"] if cat.startswith("rush") else ["rec_tgt"])
    a = [component(st, k)["value"] for k in fields]
    production = "negative" if v < 0 else "zero" if v == 0 else "positive"
    return production + ("_action_unknown" if None in a else "_with_action" if sum(a) else "_no_action")


def audit(archive, weekdata):
    season, week = (archive or weekdata)["season"], (archive or weekdata)["week"]
    if any((b["season"], b["week"]) != (season, week) for b in (archive, weekdata) if b):
        raise ValueError("season or week mismatch")
    ar, st = [index(b.get("players", []), "game_id", "id") for b in (archive, weekdata)]
    ag, sg = [index(b.get("games", []), "id") for b in (archive, weekdata)]
    for key in sorted(ar.keys() | st.keys(), key=str):
        e = (key[0],)
        reason, fields, clock = inspect_player(season, week, key, st[key], ar[key], ag.get(e, sg[e]), sg[e])
        role = (ar[key] or st[key])[0][1].get("pos")
        cells = {}
        for cat in CATEGORIES:
            if not fields:
                cells[cat] = reason
            elif cat not in POSITION_CATEGORIES.get(role, []):
                cells[cat] = "outside_role"
            else:
                cells[cat] = describe(cat, fields)
        yield dict(season=season, week=week, event=key[0], player=key[1], role=role,
                   archive_rows=[i for i, _ in ar[key]], stats_rows=[i for i, _ in st[key]],
                   state=reason, observed=clock, cells=cells)


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate JSON key")
    return result


def report(root, details=None):
    paths = sorted({p.name for folder in ("archive", "weeks")
                    for p in (root / folder).glob("????_w??.json")})
    if not paths or len(CATEGORIES) != 12:
        raise ValueError("missing weeks or invalid product set")
    for name in paths:
        inputs, bindings = [], {}
        for folder in ("archive", "weeks"):
            path = root / folder / name
            if not path.exists():
                inputs.append({})
                continue
            b = path.read_bytes()
            bindings[folder] = hashlib.sha256(b).hexdigest()
            obj = json.loads(b, object_pairs_hook=unique)
            if name != f"{obj['season']}_w{obj['week']:02d}.json":
                raise ValueError("week path mismatch")
            inputs.append(obj)
        counts, states, digest = Counter(), Counter(), hashlib.sha256()
        for row in audit(*inputs):
            data = (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
            digest.update(data)
            if details:
                details.write(data)
            counts.update(row["cells"].values())
            states[row["state"]] += 1
        print(json.dumps(dict(week=name, inputs=bindings, players=sum(states.values()),
                              states=states, cells=counts, sha256=digest.hexdigest()), sort_keys=True))


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "output/data"
    if len(sys.argv) == 2:
        with Path(sys.argv[1]).open("xb") as details:
            report(root, details)
    else:
        report(root)
