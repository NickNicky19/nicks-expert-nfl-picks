"""Freeze C's pre-slate agreement policies against the retained Website inputs. No outcome input."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import matchup_strength_study_v1 as strength
import weekly_selected_rankings as ranking

ARMS = {"0": 0, "0.5": 0.5, "1": 1}
SIDES = ("over", "under")


def read(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def key(item):
    return (item["game_id"], item["player_id"], item["key"], item["line_from"], item["line"], item["direction"])


def own_list(rows, side, priority):
    seen = set()
    picks = []
    for row in sorted((r for r in rows if r["direction"] == side), key=priority):
        if row["player_id"] in seen:
            continue
        seen.add(row["player_id"])
        picks.append(row)
        if len(picks) == ranking.POLICY["top_n"]:
            break
    return picks


def point_set(prop, season):
    base, _ = strength.exact_base(prop, season)
    if not strength.number(base) or not strength.number(prop.get("mf")):
        return {}
    points = {name: strength.alpha_forecast(base, prop["mf"], alpha) for name, alpha in ARMS.items()}
    if points["1"] != prop.get("adj"):
        raise ValueError("issued point mismatch")
    return points


def snapshot(board, origin, points_by_key, expected, decision_at):
    policy = ranking.policy_for(board)
    if any(g["state"] != "pre" or strength.clock(g["kickoff"]) <= strength.clock(decision_at) for g in board["games"]):
        raise ValueError("only complete pre-slate boards with zero previously occupied slots")
    candidates = defaultdict(list)
    omissions = Counter()
    for player in board["players"]:
        if not ranking.eligible(player):
            continue
        for prop in player["props"]:
            rule = policy["categories"].get(prop["key"])
            line = prop.get("line")
            if not rule or prop.get("line_from") not in ("dk", "sleeper") or not ranking.number(line):
                continue
            if line < rule["minimum_line"] or type(prop.get("over")) is not int or type(prop.get("n")) is not int or not 0 <= prop["over"] <= prop["n"]:
                continue
            ident = player["game_id"], player["id"], prop["key"]
            points = points_by_key.get(ident, {}) if points_by_key is not None else point_set(prop, board["season"])
            values = dict(points)
            values["R0"] = prop.get("adj")
            for arm, value in values.items():
                if not ranking.number(value):
                    continue
                if not policy["projection_line_ratio"][0] <= value / line <= policy["projection_line_ratio"][1]:
                    continue
                gap = value - line
                score = gap / rule["scale"]
                if abs(gap) <= rule["lean"] or abs(score) < policy["minimum_score"]:
                    continue
                side = "over" if gap > 0 else "under"
                item = dict(game_id=ident[0], player_id=ident[1], key=ident[2], name=player["name"],
                            direction=side, line=line, line_from=prop["line_from"], score=score, adj=value)
                candidates[arm].append(item)
                if arm == "R0":
                    if all(ranking.number(points.get(a)) for a in ARMS):
                        sign = 1 if side == "over" else -1
                        margin = min(sign * (points[a] - line) / rule["scale"] for a in ARMS)
                        candidates["R0_common"].append(dict(item, weakest_margin=margin))
                    else:
                        omissions[side] += 1
    lists = {a:{s:own_list(candidates[a], s, ranking.order) for s in SIDES}
             for a in (*ARMS, "R0", "R0_common")}
    for arm, comparison in expected.items():
        for side in SIDES:
            got = [(key(v), v["adj"], v["score"]) for v in lists[arm][side]]
            if got != comparison[side]:
                raise ValueError(f"control/list/score parity failed: {origin} {arm} {side}")
    memberships = Counter(key(row) for a in ARMS for side in SIDES for row in lists[a][side])
    for row in candidates["R0_common"]:
        row["top12_votes"] = memberships[key(row)]
    for arm, field in (("R1","top12_votes"), ("R2","weakest_margin")):
        lists[arm] = {s: own_list(candidates["R0_common"], s, lambda v: (-v[field], *ranking.order(v))) for s in SIDES}
    overlap = {}
    for s in SIDES:
        overlap[s] = {n: len(set.intersection(*(set(map(key,lists[a][s][:capacity])) for a in ARMS)))
                      for n,capacity in (("top12",12),("first6",6))}
    return dict(origin=origin,decision_at=decision_at,policy=policy["version"],picks=lists,
                candidate_counts={a:dict(Counter(x["direction"] for x in candidates[a])) for a in (*ARMS,"R0","R0_common")},
                otherwise_eligible_full_without_three_values=dict(omissions),same_strength_overlap=overlap)


def main(private, out):
    boards = read(private / "native/boards.json")
    points = defaultdict(dict)
    for r in read(private / "native/points.json.gz"):
        if r["lane"]=="COMMON" and r["tier"]=="ORIGINAL_INPUT" and 9 <= r["week"] <= 12:
            points[r["origin"]][r["g"],r["p"],r["k"]] = r["points"]
    expected = defaultdict(lambda:defaultdict(lambda: {"over":[],"under":[]}))
    # Only pre-existing identity, values and order are read from this published CSV.
    for r in csv.DictReader((private / "native/ORDERED_MEMBERSHIPS.csv").open()):
        if r["lane"]=="COMMON" and r["tier"]=="ORIGINAL_INPUT" and 9 <= int(r["week"]) <= 12 and r["arm"] in ARMS:
            identity = (r["game_id"],r["player_id"],r["category"],r["book"],float(r["line"]),r["side"])
            expected[r["origin"]][r["arm"]][r["side"]].append((identity,float(r["point"]),float(r["score"])))
    refs = read(private/"board-refs.json")
    results = {}
    for label in ("board9","board10","board11","board12","morning","thursday"):
        source=refs[label]
        path=private/"boards"/(label+".json")
        if hashlib.sha256(path.read_bytes()).hexdigest()!=source["sha256"]:
            raise ValueError("wrong board bytes")
        board=read(path)
        if label.startswith("board"):
            original, = [s for s in boards if s["week"]==board["week"] and s["tier"]=="ORIGINAL_INPUT" and s["lane"]=="COMMON"]
            origin=original["origin"];exp=dict(expected[origin]); exp["R0"]=exp["1"]
            result=snapshot(board,origin,points[origin],exp,original["decision_at"])
        else:
            doc=read(private/(label+"-ranking.json"))
            if doc["display_board_sha256"]!=source["sha256"]:
                raise ValueError("wrong original ranking")
            exp={s:[(key(v),v["adj"],v["score"]) for v in doc["picks"][s]] for s in SIDES}
            result=snapshot(board,label,None,{"R0":exp,"1":exp},doc["prepared_at"])
        results[label]=dict(result,source=source)
    with out.open("x") as f:
        json.dump(results,f,separators=(",",":"),allow_nan=False);f.write("\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs",type=Path);parser.add_argument("out",type=Path)
    args=parser.parse_args();main(args.inputs,args.out)
