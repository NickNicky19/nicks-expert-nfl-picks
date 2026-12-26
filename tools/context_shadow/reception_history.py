"""Read-only companion for the original weekly Website board. Never a site writer."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import os
import subprocess
import sys
import time

from rec_under_capture import ROOT, bound, folder, lane, weekly
from weekly_comparison_v1 import digest, instant, require, sha, stamp
import build
import classic_model_v3 as model
import history_admission_v1 as hist
import matchup
import reception_admission_v1 as rec
import scoring
from replay import rank

VERSION = "WEBSITE-REC-HISTORY-PAIR-v1"
POINT = ("forecast_base", "forecast_base_source", "proj", "mf", "mf_n",
         "adj", "n", "values", "source", "factor_binding_sha256")


def prior(root, board):
    """Reopen both native and derived bodies. Restore the original summation order."""
    h = board["history_admission"]
    v, m = hist.reopen_feature_inputs(root, h["feature_input"])
    season, week = board["season"], board["week"]
    require(board["execution_model"] == model.contract(ROOT) and season == 2026
            and m["forecast_season"] == season and m["forecast_week"] == week
            and m["cutoff"] == h["forecast_cutoff_utc"]
            and instant(m["cutoff"]) <= instant(board["generated_at"])
            and h["source_index_sha256"] == m["source_index_sha256"] == hist.INDEX_SHA256
            and set(v) == {(season, j) for j in range(1, week)}, "REC_PRIOR_BINDING")
    for item in m["weekly_inputs"]:
        j = item["week"]
        path = f"data/cache/{model.CACHE}/stats_{season}_{j:02d}.json"
        native, _ = weekly.read(root, path)
        require(sha(hist.canonical(native) + b"\n") == item["native"]["raw_sha256"]
                and native.keys() == v[season, j].keys(), "REC_NATIVE")
        v[season, j] = {pid:v[season, j][pid] for pid in native}
    return v, m


def coverage(view, positions, season, week):
    # Frozen v3 counts a newly filled REC as native. Report the split here.
    buckets = hist.population_coverage(view, positions, season=season, week=week)
    c = buckets["categories"]["rec"].copy()
    restored = Counter(pid for group in view.values() for pid, row in group.items()
                       if row.get("_history_reception_v1", {}).get("state") == "SUPPLEMENTAL_KNOWN")
    c["native_known"] -= restored.total()
    c["supplemental_known"] = restored.total()
    require(c["played_rows"] == c["native_known"] + c["supplemental_known"]
            + c.get("still_unknown", 0), "REC_PARTITION")
    return c


def corrected_inputs(view, season, week, cutoff, rows, native_bound):
    require(all(s == season and 1 <= w < week for s,w in view), "REC_PERIOD")
    return rec.reconcile_receptions(view, rows, forecast_season=season,
                                    forecast_week=week, cutoff=cutoff, native_bound=native_bound)


def offer(old, point):
    require(old["line_from"] in ("dk","sleeper","ours"), "REC_BOOK")
    current = dict(old, **point)
    current["our_line"] = point["line"]
    if old["line_from"] != "ours":
        line = current["line"] = old["line"]
        require(weekly.number(line), "REC_OFFER")
        current["over"] = sum(x["v"] > line for x in point["values"])
        diff = point["adj"] - line
        margin = scoring.CATEGORIES["rec"]["lean"]
        current["lean"] = "over" if diff > margin else "under" if diff < -margin else None
    return current


def compare(root, board, observations, source, cutoff):
    original, m = prior(root, board)
    season, week = board["season"], board["week"]
    require(instant(board["generated_at"]) <= instant(cutoff)
            and instant(source["reopened_at"]) <= instant(cutoff)
            and source["corpus_sha256"] == rec.CORPUS, "REC_INPUT_CLOCK")
    repaired, audit = corrected_inputs(original, season, week, cutoff, observations, m["cutoff"])
    positions = m["current_role_proxy"]["positions"]
    before, after = [coverage(v, positions, season, week) for v in (original, repaired)]
    require(before["native_known"] == after["native_known"] and
            after["supplemental_known"] == audit["states"].get("SUPPLEMENTAL_KNOWN", 0),
            "REC_KNOWN_REPLACED")
    parent = board["history_admission"]["feature_input"]
    child = dict(parent_sha256=parent["sha256"], correction=rec.VERSION,
                 audit_sha256=digest(audit), corpus=rec.CORPUS)
    def inputs(v, version, clock, binding):
        return build.build_history(v), matchup.Matchups(
            {w:rows for (_, w),rows in v.items()}, positions,
            membership_mode=matchup.QUALIFIED_MEMBERSHIP, history_version=version,
            cutoff=clock, season=season, input_binding=binding)
    ref = inputs(original, hist.MEMBERSHIP_VERSION, m["cutoff"], parent)
    alt = inputs(repaired, rec.VERSION, cutoff, child)
    changed = deepcopy(board)
    games = {g["id"]:g for g in board["games"]}
    require(len(games) == len(board["games"]), "REC_GAME")
    rows, effects, seen = [], Counter(), set()
    for p in changed["players"]:
        game = games[p["game_id"]]
        if (p["pos"] not in hist.SKILL or game["state"] != "pre"
                or instant(game["kickoff"]) <= instant(m["cutoff"]) or p.get("late")):
            continue
        pid = p["id"]
        require(pid not in seen and {p["team"],p["opp"]} == {game["home"],game["away"]},
                "REC_TARGET_ID")
        seen.add(pid)
        def props(pair):
            history, mx = pair
            return {r["key"]:r for r in build.player_props(p,p["proj"],history[pid],season,
                    p["opp"],mx,target_player_id=pid) if r["key"] != "anytime_td"}
        baseline, candidate = props(ref), props(alt)
        saved = {r["key"]:r for r in p["props"] if r["key"] != "anytime_td"}
        require(baseline.keys() == saved.keys(), "REC_CONTROL_POPULATION")
        for key, old in saved.items():
            require(all(baseline[key][k] == old[k] for k in POINT), "REC_CONTROL_PARITY")
            if key != "rec":
                require(candidate[key]["adj"] == old["adj"], "REC_OTHER_PRODUCT")
        if "rec" not in saved:
            effects["new_fallback_outside_saved_population"] += int("rec" in candidate)
            continue
        old, point = saved["rec"], candidate["rec"]
        new = offer(old, point)
        old_base = old["forecast_base"]
        effects["points"] += 1
        for k in ("adj","forecast_base","mf","mf_n","values"):
            effects[k] += int(old[k] != new[k])
        if old["line_from"] in ("dk", "sleeper"):
            effects["offers"] += 1
            effects["offered_points_changed"] += int(old["adj"] != new["adj"])
            effects["margin_changes"] += int(old["lean"] != new["lean"])
        target = alt[1].target_bindings[point["factor_binding_sha256"]]
        trace = alt[1].factor_trace(p["opp"],p["pos"],"rec",target["target_average"])
        require(digest(trace) == target["factor_trace_sha256"], "REC_FACTOR")
        rows.append(dict(game_id=game["id"], player_id=pid, base_source=point["forecast_base_source"],
                         reference=old["adj"], corrected=point["adj"], prior_base=old_base,
                         base=point["forecast_base"], factor=point["mf"], player_games=point["mf_n"],
                         games=trace["distinct_game_count"], neutral=trace["neutral_reason"],
                         n=point["n"], target=point["factor_binding_sha256"],
                         book=old["line_from"], line=new["line"], lean=new["lean"]))
        old.update(new)
    return changed, dict(scope="SAVED_RECEPTION_POINTS", original_cutoff=m["cutoff"],
        correction_cutoff=cutoff, input_binding=child, sources=source, before=before, after=after,
        admission=audit["states"], effects=dict(effects), rows=rows)


def capture(temp, dest):
    started = time.process_time()
    info, _ = weekly.read(temp,"weekly-comparison-capture.json")
    if info["state"] not in ("PENDING_PRIMARY_SERVER_PROOF", "LATE_ORIGIN_SHADOW"):
        return
    w = info["origin"]["week"]
    if w not in (17,18):
        return
    packet, board, key = bound(ROOT,w)
    require(key == info["packet_sha256"] and packet["origin"] == info["origin"]
            and info["state"] == packet["lane"] and info["packet_path"] == folder(w)+"REFERENCE.json",
            "REC_FRESH_REFERENCE")
    lane(packet, weekly.live_now())
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(subprocess.check_output(["git", "show", revision + ":" + info["packet_path"]],
            cwd=ROOT) == weekly.canonical(packet), "REC_REVISION")
    observations, source = rec.load_retained_rec_observations()
    cutoff = stamp(weekly.live_now())
    require(instant(packet["comparison_packet_issued_at"]) <= instant(cutoff), "REC_PARENT_CLOCK")
    changed, out = compare(ROOT,board,observations,source,cutoff)
    ref = packet["website_source_sha"]
    lists = {}
    for arm, b in (("original",board), ("rec_repair",changed)):
        picks,_ = rank(b,ref,cutoff,cutoff,None)
        if arm == "original":
            require(picks == packet["selection"] or all(
                [{k:v for k,v in x.items() if k!="selected_at"} for x in picks[s]] ==
                [{k:v for k,v in x.items() if k!="selected_at"} for x in packet["selection"][s]]
                for s in ("over","under")), "REC_SELECTOR_PARITY")
        fields = ("player_id","game_id","key","line_from","line","direction","score","adj")
        lists[arm] = {s:[{k:x[k] for k in fields} for x in picks[s]] for s in ("over","under")}
        lists[arm]["first_six"] = lists[arm]["under"][:6]
        lists[arm]["ticket"] = "SIX" if len(lists[arm]["first_six"]) == 6 else "NO_TICKET"
    now = weekly.live_now()
    parent_lane = lane(packet, now)
    require(all(instant(g["kickoff"]) > now and g["state"] == "pre" for g in board["games"]), "REC_STARTED")
    out.update(version=VERSION, week=w, season=2026, data_commit=revision, production=False, reference=key,
               timing="SEPARATE_POST_DEPLOY_SHADOW_PENDING_SERVER_PROOF", reference_lane=parent_lane,
               issued_at=stamp(now), lists=lists, run=os.environ["GITHUB_RUN_ID"],
               attempt=os.environ["GITHUB_RUN_ATTEMPT"], code={f.name:sha(f.read_bytes()) for f in
                 (Path(__file__),Path(rec.__file__),Path(__file__).with_name("replay.py"))},
               cpu_before_write=time.process_time()-started)
    body = weekly.canonical(out)
    weekly.immutable_body(dest,"REC-HISTORY-"+sha(body)+".json",body)


if __name__ == "__main__":
    capture(Path(os.environ["RUNNER_TEMP"]),Path(sys.argv[1]))
