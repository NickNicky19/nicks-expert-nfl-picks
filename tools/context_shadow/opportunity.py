"""Frozen Website shadow passing-yard candidate. Never mutate the published board."""
from collections import Counter, defaultdict
from copy import deepcopy
from statistics import mean
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matchup_strength_study_v1 as study
from matchup_strength_study_v1 import scoring

VERSION = "WEBSITE-QB-OPPORTUNITY-v1"


def values(prop, season, week):
    rows = {}
    counts = Counter()
    for row in prop.get("values") or []:
        if row.get("s") != season:
            continue
        w = row.get("w")
        if type(w) != int or w >= week:
            raise ValueError("Prior-week boundary violated")
        if w < 1 or not row.get("opp") or not study.number(row.get("v")):
            continue
        counts[w] += 1
        rows[(w, row["opp"])] = row["v"]
    return {k: v for k, v in rows.items() if counts[k[0]] == 1}


def candidate(board):
    variant = deepcopy(board)
    season, week = board["season"], board["week"]
    peers = defaultdict(list)
    targets = []
    seen = set()
    for p in variant["players"]:
        if p["pos"] != "QB":
            continue
        if p["id"] in seen:
            raise ValueError("Duplicate QB identity")
        seen.add(p["id"])
        props = {prop["key"]: prop for prop in p["props"]}
        yards = values(props.get("pass_yd", {}), season, week)
        attempts = values(props.get("pass_att", {}), season, week)
        pairs = [(k, yards[k], attempts[k]) for k in yards if k in attempts and
                 attempts[k] >= 0 and int(attempts[k]) == attempts[k]]
        for k, y, a in pairs:
            others = [(oy, oa) for ok, oy, oa in pairs if ok != k]
            if not others:
                continue
            other_y, other_a = map(sum, zip(*others))
            if other_a > 0:
                peers[k[1]].append((p["id"], k[0], y, a, other_y / len(others),
                                    other_a / len(others), other_y / other_a))
        targets.append((p, props, yards))
    records = []
    for p, props, yards in targets:
        yp, ap = props.get("pass_yd", {}), props.get("pass_att", {})
        base, y_source = study.exact_base(yp, season)
        att, a_source = study.exact_base(ap, season)
        avg = mean(yards.values()) if yards else 0
        lo, hi = (avg / 2, avg * 2) if avg else (scoring.CATEGORIES["pass_yd"]["min_pick"] or 0.5, float("inf"))
        pool = [r for r in peers[p["opp"]] if lo <= r[4] <= hi]
        control = yp.get("adj")
        rec = dict(g=p["game_id"], p=p["id"], name=p["name"], team=p["team"], opp=p["opp"],
                   week=week, control=control, point=control, base=base, base_source=y_source,
                   attempt_base=att, attempt_base_source=a_source, peers=[[r[0], r[1]] for r in pool])
        if not study.number(control):
            state = "UNAVAILABLE_CONTROL"
        elif not pool or base is None or base < 0 or att is None or att <= 0:
            state = "CONTROL_FALLBACK"
        else:
            n = len(pool)
            workload = base / att * sum(a-m for _, _, y, a, _, m, r in pool) / (n + 8)
            efficiency = att * sum(y-a*r for _, _, y, a, _, m, r in pool) / (sum(row[3] for row in pool) + 8*mean(row[5] for row in pool))
            point = round(max(.75*base, min(1.25*base, base + workload + efficiency)), 2)
            rec.update(point=point, workload_yards=workload, efficiency_yards=efficiency)
            yp.update(adj=point, our_line=scoring.round_to_half(point), lean=None)
            if yp.get("line_from") == "ours":
                yp["line"] = yp["our_line"]
            elif yp.get("line_from") in ("dk", "sleeper") and study.number(yp.get("line")):
                gap = point - yp["line"]
                margin = scoring.CATEGORIES["pass_yd"]["lean"]
                yp["lean"] = "over" if gap > margin else "under" if gap < -margin else None
            state = "NATIVE_OPPORTUNITY"
        records.append(dict(rec, state=state))
    return variant, records
