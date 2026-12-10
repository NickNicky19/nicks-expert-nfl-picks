"""Reopen frozen Website boards, write points and memberships, then grade from pinned outcomes."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import matchup_strength_study_v1 as study
import weekly_comparison_v1 as weekly
import weekly_selected_rankings as rankings
import grade
import scoring
import history_admission_v1 as admission
from matchup import Matchups, QUALIFIED_MEMBERSHIP
import build

DIR = ROOT / "reports/matchup-strength-2026-w1-w12-v1"
M = json.loads((DIR / "INPUT_MANIFEST.json").read_bytes())
REF = M["asof"]
CATS = tuple(k for k in scoring.CATEGORIES if k not in ("anytime_td", "fpts"))
ARMS = {"0": 0, "0.5": 0.5, "1": 1}
FEATURE = dict(path="data/history-admission-v1/inputs/925d07235a63477d80077f54fb3b71589fff3b4f628912a614e416e0c27afa16.json",
               bytes=1942165, sha256="925d07235a63477d80077f54fb3b71589fff3b4f628912a614e416e0c27afa16")
PUB = "output/data/week.json"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def blob(ref, path):
    return git("show", ref + ":" + path)


def write(out, name, obj):
    data = json.dumps(obj, allow_nan=False, separators=(",", ":"), sort_keys=True).encode() + b"\n"
    if name.endswith(".gz"):
        data = gzip.compress(data, compresslevel=5, mtime=0)
    with (out / name).open("xb") as handle:
        handle.write(data)
    return hashlib.sha256(data).hexdigest()


def read(out, name):
    raw = (out / name).read_bytes()
    return json.loads(gzip.decompress(raw) if name.endswith(".gz") else raw)


def identity(g, p, k):
    return (str(g), str(p), k)


def board_model(board, revision):
    model = (board.get("execution_model") or {}).get("model")
    if model:
        return model
    return "HISTORICAL_TAG_UNKNOWN/build_blob=" + git("rev-parse", revision + ":pull/build.py").decode().strip()


def cutoff_ok(p, week):
    values = p.get("values")
    return not isinstance(values, list) or all(
        isinstance(x, dict) and isinstance(x.get("w"), int) and isinstance(x.get("s"), int)
        and (x["s"], x["w"]) < (2026, week) for x in values
    )


def point_views(prop, week):
    if not cutoff_ok(prop, week):
        return None, None, "FUTURE_OR_UNBOUND_HISTORY", {}
    try:
        base, source = study.exact_base(prop, 2026)
        if base is None:
            return base, source, "MISSING_EXACT_BASE", {}
        if source == "reconstructed_exact_saved_history_values":
            values = prop["values"]
            if len({(x["s"], x["w"]) for x in values}) != len(values):
                return None, source, "DUPLICATE_HISTORY", {}
        if prop["key"] in ("pass_att", "pass_cmp", "pass_int", "pass_td", "rush_att", "rec") and base < 0:
            return base, source, "INVALID_NEGATIVE_COUNT_BASE", {}
        points = {key: study.alpha_forecast(base, prop.get("mf"), alpha) for key, alpha in ARMS.items()}
    except (ValueError, TypeError, KeyError) as e:
        return None, None, str(e), {}
    if points["1"] != prop.get("adj"):
        return base, source, "ALPHA1_POINT_MISMATCH", {}
    return base, source, "PARITY_PASS", points


def corrected(board, prior):
    # Later, already-admitted prior-game values. The retained W13 view is filtered by week
    # before either player's averages or the peer model are constructed. The cohort is fixed.
    w = board["week"]
    eligible = {key: rows for key, rows in prior.items() if key[0] == 2026 and 1 <= key[1] < w}
    hist = build.build_history(eligible)
    out = deepcopy(board)
    pos = {p["id"]: p["pos"] for p in out["players"]}
    mx = Matchups({k[1]: v for k, v in eligible.items()}, pos, membership_mode=QUALIFIED_MEMBERSHIP,
                  history_version=admission.MEMBERSHIP_VERSION, season=2026, input_binding=FEATURE)
    for player in out["players"]:
        for prop in player.get("props", []):
            k = prop["key"]
            if k not in CATS:
                continue
            games = hist.get(player["id"], [])
            history = [dict(s=g["season"], w=g["week"], opp=g["opp"], v=round(value, 2)) for g in games
                       if (value := scoring.stat_value(k, g["stats"])) is not None]
            avg = statistics.mean(row["v"] for row in history) if history else None
            provider = prop.get("proj") if prop.get("source") == "model" else None
            base = provider if study.number(provider) else avg if prop.get("source") == "average" and len(history) >= 2 else None
            factor, n = mx.factor(player["opp"], player["pos"], k, avg)
            prop.update(mf=factor, mf_n=n, forecast_base=base, forecast_base_source="provider_projection" if study.number(provider) else "qualified_history_average",
                        adj=round(base * factor, 2) if base is not None else None, values=history, n=len(history))
            # Over-history counts use the same saved offer for the counterfactual selector.
            if study.number(prop.get("line")):
                prop["over"] = sum(row["v"] > prop["line"] for row in history)
    return out


def batches():
    log = git("log", "--first-parent", "--format=%ct %H", REF, "--", PUB).decode().splitlines()
    times = sorted((int(x.split()[0]), x.split()[1]) for x in log)
    for spec in M["calendars"]:
        week = spec["origin"]["week"]
        origin = spec["origin"]
        schedule = {g: study.clock(t) for g, t in spec["frame"]["final_games"]}
        if origin["revision"]:
            lag = (study.clock(origin["cutoff_utc"]) - study.clock(origin["generation"])).total_seconds()
            yield week, "COMMON" if 0 <= lag <= 86400 else "OLDER_PRE_SLATE", origin["revision"], PUB, None, origin["cutoff_utc"]
        if spec["frame"]["archive"]:
            yield week, "COMPACT_ARCHIVE_CLOCK_UNVERIFIED", REF, f"output/data/archive/2026_w{week:02d}.json", None, None
        # Search backwards within the declared week when the latest revision is a wrong-week or already-started refresh.
        by_ref = defaultdict(set)
        search_floor = min(schedule.values()).timestamp() - 7 * 86400
        cache = {}
        for gid, kick in schedule.items():
            for ts, sha in reversed(times):
                if ts >= kick.timestamp(): continue
                if ts < search_floor: break
                if sha not in cache:
                    x = json.loads(blob(sha, PUB))
                    cache[sha] = (x.get("week"), x.get("generated_at"), {g["id"]:g.get("state") for g in x.get("games", [])})
                w, generated, states = cache[sha]
                if w == week and generated and study.clock(generated) < kick and states.get(gid) == "pre":
                    by_ref[sha].add(gid)
                    break
        for sha, gids in by_ref.items():
            yield week, "NATIVE_LAST_BEFORE_GAME", sha, PUB, gids, None


def sequential(out):
    """Replay the immutable ranking-pointer updates from main, one board in memory per arm."""
    import weekly_adaptive_overlay as overlay
    ptr="output/data/weekly-selected-rankings.json"
    revs=git("log","--first-parent","--reverse","--format=%H",REF,"--",ptr).decode().splitlines()
    prior={}
    last={}
    weekly_issues={}
    trace=[]
    for ref in revs:
        try:
            pointer=json.loads(blob(ref,ptr))
        except (subprocess.CalledProcessError, ValueError):
            continue
        header=json.loads(blob(ref,"output/data/"+pointer["path"]))
        w=header["week"]
        if header.get("season")!=2026 or not 1<=w<=12:continue
        if w in weekly_issues:continue
        try:
            raw=blob(ref,PUB)
            board=json.loads(raw)
            if (board["season"],board["week"])!=(2026,w):raise ValueError("STALE_POINTER_SCOPE")
            if pointer["display_board_sha256"] not in (hashlib.sha256(raw).hexdigest(),overlay.digest(board)):
                raise ValueError("STALE_DISPLAY_BOARD_BINDING")
            if pointer["sha256"]!=hashlib.sha256(blob(ref,"output/data/"+pointer["path"])).hexdigest():raise ValueError("RANKING_BODY_BINDING")
            now=header["prepared_at"]
            when=study.clock(now)
            started={g["id"] for g in board["games"] if g.get("state")!="pre" or study.clock(g["kickoff"])<=when}
            if w not in prior and started:raise ValueError("MISSING_EARLIEST_DECISION_BATCH")
            if w in last and when<=study.clock(last[w]):raise ValueError("NONINCREASING_PREPARATION_CLOCK")
            if any(not cutoff_ok(prop,w) for player in board["players"] if player["game_id"] not in started for prop in player.get("props",[]) if prop["key"] in CATS):
                raise ValueError("FUTURE_OR_UNBOUND_FEATURE_HISTORY")
            prev=prior.get(w,{})
            next_state={}
            batch={}
            for a,alpha in ARMS.items():
                current,_=study.strength_board(board,alpha)
                old_doc,old_receipt,old_players=prev.get(a,(None,None,{}))
                old={p_id:p for p_id,p in old_players.items() if p["game_id"] in started}
                if not set(old).issubset(p["id"] for p in current["players"]):raise ValueError("MISSING_PREVIOUS_STARTED_PLAYER")
                current["players"]=[old.get(p["id"],p) for p in current["players"]]
                bh=overlay.digest(current)
                doc=overlay.prepare_overlay(current,bh,[],{},website_source_sha=ref,prepared_at=now)
                ranking=rankings.prepare(current,bh,doc,overlay.digest(doc),now=now,website_source_sha=ref,previous=old_doc,previous_receipt=old_receipt)
                receipt={"sha256":overlay.digest(ranking),"published_at":pointer["published_at"]}
                byid={p["id"]:p for p in current["players"]}
                next_state[a]=(ranking,receipt,byid)
                batch[a]={s:[dict(pick,pos=byid[pick["player_id"]]["pos"],team=byid[pick["player_id"]]["team"],opp=byid[pick["player_id"]]["opp"]) for pick in ranking["picks"][s]] for s in ("over","under")}
            trace.append(dict(week=w,ref=ref,observed_ranking=pointer["sha256"],decision_at=now,published_at=pointer["published_at"],picks=batch,
                lane="CURRENT_POLICY_ON_RETAINED_POINTER_UPDATES",settlement="STATISTICAL_ONLY"))
            prior={w:next_state}
            last[w]=now
        except (ValueError,KeyError,TypeError,subprocess.CalledProcessError) as e:
            weekly_issues[w]=dict(ref=ref,reason=str(e),state="STOPPED_AT_FIRST_UNQUALIFIED_BATCH")
    return dict(batches=trace,stops=weekly_issues,limits="Retained pointer changes only. Historical serving, unchanged-pointer refreshes and original source clocks require separate proof. Prefixes are not complete weekly policies.")


def unavailable_rankable_offer(row):
    """An unavailable point can obstruct ranking only at a selectable external line."""
    rule = rankings.POLICY["categories"].get(row["k"])
    return (not row["points"] and rule is not None and row["book"] in ("dk", "sleeper")
            and study.number(row["line"]) and row["line"] >= rule["minimum_line"])


def freeze(out):
    points, boards, selections, events = [], [], [], []
    derived, _ = admission.reopen_feature_inputs(ROOT, FEATURE)
    for week, lane, ref, path, subset, cutoff in batches():
        raw = blob(ref, path)
        baseboard = json.loads(raw)
        assert (baseboard["season"], baseboard["week"]) == (2026, week)
        version = board_model(baseboard, ref) if path == PUB else f"ARCHIVE_UNATTRIBUTED_W{week:02d}"
        source = dict(revision=ref, path=path, sha256=hashlib.sha256(raw).hexdigest())
        compact = path != PUB
        snapshots = [("ORIGINAL_INPUT", baseboard)]
        if lane in ("COMMON","OLDER_PRE_SLATE"):
            snapshots.append(("LATER_CORRECTED_EVENT_MEMBERSHIP_BOARD_ROSTER_PROXY", corrected(baseboard, derived)))
        for tier, board in snapshots:
            origin = f"{week}/{lane}/{ref}/{tier}"
            decision = cutoff or board.get("generated_at") or board.get("saved_at")
            games = {g["id"]:g for g in board["games"]}
            scope = set(subset) if subset is not None else set(games)
            selected = {}
            seen = set()
            blockers = Counter()
            snapshot = dict(origin=origin, week=week, lane=lane, tier=tier, model=version, source=source, decision_at=decision,
                            generated_at=board.get("generated_at"), archived_at=board.get("saved_at"), games=sorted(scope),
                            quote_clock="UNKNOWN", server_persistence="NOT_AUTHENTICATED_BY_GIT_COMMIT_CLOCK",
                            sequential="NOT_CERTIFIED_CONTIGUOUS_PUBLISHED_DECISION_BATCH_CHAIN",selection=None)
            for player in board["players"]:
                g = games[player["game_id"]]
                if g["id"] not in scope: continue
                if player.get("late") or (not compact and (g.get("state") != "pre" or study.clock(board["generated_at"]) >= study.clock(g["kickoff"]))): continue
                for prop in player.get("props", []):
                    k = prop["key"]
                    ident = identity(g["id"], player["id"], k)
                    assert ident not in seen, ("duplicate numerical identity",origin,ident)
                    seen.add(ident)
                    if k not in CATS: continue
                    base, source_type, state, values = point_views(prop, week)
                    if state != "PARITY_PASS":blockers[state] += 1
                    row = dict(origin=origin,week=week,lane=lane,tier=tier,model=player.get("reference_model") or version,
                               g=ident[0],p=ident[1],k=k,pos=player["pos"],team=player["team"],opp=player["opp"],
                               book=prop.get("line_from"),line=prop.get("line"),period="player_game",classification=prop.get("offer_classification","UNCLASSIFIED"),
                               other_quotes={q:prop[q] for q in ("dk_open","sleeper") if q in prop},
                               original=prop.get("adj"),base=base,source=source_type,factor=prop.get("mf"),state=state,points=values)
                    points.append(row)
            if tier == "ORIGINAL_INPUT" and not subset:
                selected["ORIGINAL_BOARD_LIST"] = board.get("picks",{})
                if not compact:
                    pointer_path="output/data/weekly-selected-rankings.json"
                    exists=subprocess.run(["git","-C",str(ROOT),"cat-file","-e",ref+":"+pointer_path],capture_output=True)
                    if exists.returncode==0:
                        pointer=json.loads(blob(ref,pointer_path))
                        doc_path="output/data/"+pointer["path"]
                        raw_doc=blob(ref,doc_path)
                        document=json.loads(raw_doc)
                        if (hashlib.sha256(raw_doc).hexdigest()==pointer["sha256"]
                            and pointer["display_board_sha256"] in (hashlib.sha256(raw).hexdigest(), study.digest(board))
                            and (document["season"],document["week"])==(2026,week)):
                            selected["ORIGINAL_TYPED_DISPLAY"]=document["picks"]
                            snapshot["original_typed_display"]=dict(path=doc_path,sha256=pointer["sha256"],policy=document["policy_sha256"],
                                published_at=pointer["published_at"])
            if not compact and tier == "ORIGINAL_INPUT":
                for row in weekly.reference_rows(board,study.clock(board["generated_at"])):
                    if row["native_category"]=="anytime_td" and row["eligible_pregame"] and row["game_id"] in scope:
                        events.append(dict(row,origin=origin,week=week))
            if lane in ("COMMON","OLDER_PRE_SLATE"):
                expected={gid for gid,_ in M["calendars"][week-1]["frame"]["final_games"]}
                complete=expected==set(games) and all(g.get("state")=="pre" and study.clock(decision)<study.clock(g["kickoff"]) for g in games.values())
                selector_schema=all(any(field in p for p in board["players"]) for field in ("games_this_season","injury","snap_share","proj_ppr"))
                blocking_offers=[r for r in points if r["origin"] == origin and unavailable_rankable_offer(r)]
                if complete and selector_schema and not blocking_offers:
                    try:
                        candidate_board=deepcopy(board)
                        for player in candidate_board["players"]:
                            for prop in player.get("props",[]):
                                if prop["key"] in CATS and not point_views(prop,week)[3]:
                                    prop.pop("forecast_base",None)
                                    prop.pop("base_used",None)
                                    prop["source"]="unavailable"
                                    prop["adj"]=None
                        batch=dict(board=candidate_board,decision_at=decision,complete_board=True)
                        control=study.replay_counterfactual_boards([batch],method_id="REFERENCE",website_source_sha=ref)[0]["ranking"]
                        for name,alpha in ARMS.items():
                            picks=study.replay_strength_batches([batch],alpha=alpha,website_source_sha=ref)[0]["ranking"]["picks"]
                            if alpha==1:assert control["picks"]==picks,"CONTROL_SELECTOR_PARITY"
                            selected[name]=picks
                        snapshot["selection"]="CURRENT_POLICY_ON_HISTORICAL_INPUTS"
                        snapshot["policy_sha256"]=control["policy_sha256"]
                    except (ValueError, KeyError, TypeError) as exc:
                        for name in ARMS:selected.pop(name,None)
                        snapshot["selection"]="UNAVAILABLE: "+str(exc)
                else:
                    snapshot["selection"]=dict(complete_schedule=complete,eligibility_schema=selector_schema,failed_point_parity=dict(blockers))
            snapshot["parity_exclusions"]=dict(blockers)
            boards.append(snapshot)
            for arm, sides in selected.items():
                for side in ("over","under"):
                    selections.append(dict(origin=origin,week=week,lane=lane,tier=tier,arm=arm,side=side,
                                           picks=[{k:p.get(k) for k in ("game_id","player_id","key","line","line_from","direction","adj","score","model_version","selected_at")} for p in sides.get(side,[])]))
    artifacts = {n:write(out,n,x) for n,x in [("points.json.gz",points),("boards.json",boards),("lists.json.gz",selections),("events.json.gz",events)]}
    artifacts["sequential-freeze.json.gz"]=write(out,"sequential-freeze.json.gz",sequential(out))
    write(out,"forecast-freeze.json",artifacts)
    return artifacts


def final_inputs():
    evidence = grade.verified_int_outcomes()
    ints = {}
    index = json.loads(blob(REF,"output/data/verified-int-v1/index-v2.json"))
    for c in index["cases"]:
        key=(c["game_id"],c["player_id"])
        assert evidence[c["archive_SHA256"]][key]==c["verified_value"]
        ints[key]=c
    extra = json.loads(blob(REF,"output/data/displayed-selection-attribution-v1/ADJUDICATIONS_V1.json"))["cases"]
    answers = {}
    for spec in M["calendars"]:
        w=spec["origin"]["week"]
        path=f"output/data/weeks/2026_w{w:02d}.json"
        stats_path=f"data/cache/stat-keys-presence-strict-v3/stats_2026_{w:02d}.json"
        games=json.loads(blob(REF,path)); stats=json.loads(blob(REF,stats_path))
        assert (games["season"],games["week"])==(2026,w)
        finals={g["id"] for g in games["games"] if g.get("state")=="post" and g.get("completed") is True and study.clock(g["kickoff"])<datetime.now(timezone.utc)}
        finals.update(c["game_id"] for c in ints.values() if c["week"]==w and c["source"]["final_status"].startswith("Final"))
        answers[w]=(games,stats,finals)
    return ints,extra,answers


def outcome(row,answers,ints,extra):
    g,p,k=row["g"],row["p"],row["k"]
    games,stats,finals=answers[row["week"]]
    if g not in finals:return None,"unresolved","FINALITY_UNCONFIRMED"
    who=dict(id=p,game_id=g,team=row["team"],opp=row["opp"])
    entry=grade._bound_stats(games,who,stats.get(p),game_id=g)
    for case in extra.values():
        i=case["identity"]
        if (i["game_id"],i["player_id"],i["team"],i["opponent"],i["position"],i["week"])!=(g,p,row["team"],row["opp"],row["pos"],row["week"]):continue
        fact=case["fact"]
        if fact["participation"]=="dnp":return None,"dnp","REVIEWED_PARTICIPATION"
        if fact["statistic"]==k:return fact["value"],"played","REVIEWED_EXPLICIT_COMPONENT"
    c=ints.get((g,p))
    if k=="pass_int" and c and (c["team"],c["opponent"],c["position"],c["week"])==(row["team"],row["opp"],row["pos"],row["week"]):
        return c["verified_value"],"played","VERIFIED_THROWN_INT"
    status=grade.participation(entry)
    value=scoring.stat_value(k,entry["stats"]) if status=="played" else None
    return value,status,"NATIVE_STRICT"


def decision(value,line,margin):
    if value is None:return "unavailable"
    return "over" if value-line>margin else "under" if line-value>margin else "abstain"


def grade_all(out):
    bindings=read(out,"forecast-freeze.json")
    for name, sha in bindings.items():assert hashlib.sha256((out/name).read_bytes()).hexdigest()==sha
    ints,extra,answers=final_inputs()
    rows=read(out,"points.json.gz")
    for r in rows:
        actual,status,source=outcome(r,answers,ints,extra)
        r.update(actual=actual,participation=status,outcome_source=source,decisions={})
        if r["book"] not in ("dk","sleeper") or not study.number(r["line"]):continue
        for arm in ["original",*ARMS]:
            point=r["original"] if arm=="original" else r["points"].get(arm)
            r["decisions"][arm]={}
            for policy,margin in [("strict",0),("margin",scoring.CATEGORIES[r["k"]]["lean"])]:
                side=decision(point,r["line"],margin)
                result=(grade.result(side,actual,r["line"]) if actual is not None else "dnp" if status=="dnp" else "unresolved") if side in ("over","under") else side
                r["decisions"][arm][policy]=[side,result]
    write(out,"graded-cases.json.gz",rows)
    lookup={(r["origin"],r["g"],r["p"],r["k"]):r for r in rows}
    lists=read(out,"lists.json.gz")
    list_index={(s["origin"],s["arm"],s["side"]):s for s in lists}
    def bet(p):return tuple(p[k] for k in ("game_id","player_id","key","line_from","line","direction"))
    for s in lists:
        for pick in s["picks"]:
            r=lookup.get((s["origin"],pick["game_id"],pick["player_id"],pick["key"]))
            actual=r["actual"] if r else None
            pick["result"]=grade.result(s["side"],actual,pick["line"]) if actual is not None else "dnp" if r and r["participation"]=="dnp" else "unresolved"
            pick["control_margin_same_offer"]=(r["decisions"].get("1",{}).get("margin") if r and r["line"]==pick["line"] and r["book"]==pick["line_from"] else None)
        v=[p["result"] for p in s["picks"]]
        s["tally"]=grade.tally(v);s["selected"]=len(v);s["categories"]=dict(Counter(p["key"] for p in s["picks"]))
        control=list_index.get((s["origin"],"1",s["side"]))
        if control:
            current={bet(p) for p in s["picks"]};old={bet(p) for p in control["picks"]}
            s["overlap"]={"shared":len(old&current),"candidate_only":len(current-old),"control_only":len(old-current)}
        if s["side"]=="under" and s["arm"] in ARMS:
            prefix=v[:6]
            s["first_six"]={"legs":prefix,"result":"NO_TICKET" if len(v)<6 else "FAIL" if "miss" in prefix else "ALL_HIT" if prefix.count("hit")==6 else "INDETERMINATE"}
    write(out,"graded-lists.json.gz",lists)
    seq=read(out,"sequential-freeze.json.gz")
    for batch in seq["batches"]:
        for arms in batch["picks"].values():
            for side, picks in arms.items():
                for p in picks:
                    row=dict(g=p["game_id"],p=p["player_id"],k=p["key"],week=batch["week"],pos=p["pos"],team=p["team"],opp=p["opp"])
                    actual,status,source=outcome(row,answers,ints,extra)
                    p.update(actual=actual,outcome_source=source,result=grade.result(side,actual,p["line"]) if actual is not None else "dnp" if status=="dnp" else "unresolved")
    write(out,"sequential-grades.json.gz",seq)
    evt=defaultdict(list)
    for r in read(out,"events.json.gz"):evt[r["origin"]].append(r)
    prob={}
    for origin, erows in evt.items():
        w=erows[0]["week"];games,stats,finals=answers[w]
        who={(r["player_id"],r["game_id"]):dict(id=r["player_id"],game_id=r["game_id"],pos=r["position"],team=r["team"],opp=r["opponent"]) for r in erows}
        eval_board=dict(games,players=list(who.values()))
        prob[origin]=weekly.grade_anytime_probability(dict(rows=erows,season=2026,week=w),eval_board,stats,finals)
    write(out,"anytime.json.gz",prob)
    from historical_strength_report import report
    report(out,rows,lists,read(out,"boards.json"))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    dest=parser.parse_args().out
    dest.mkdir(parents=True,exist_ok=True)
    if any(dest.iterdir()):raise ValueError("Use a fresh output directory")
    started=time.monotonic();cpu=time.process_time()
    for path, sha in M["weekly_grader_and_analysis_git_blobs"].items():
        # CI wiring may differ on the isolated PR. Executing science modules must match.
        if path.startswith(".github/"):continue
        assert git("hash-object",path).decode().strip()==sha,path
    freeze(dest)
    grade_all(dest)
    write(dest,"cost.json",dict(process_cpu_seconds=time.process_time()-cpu,elapsed_seconds=time.monotonic()-started,
        child_cpu_seconds=sum(resource.getrusage(resource.RUSAGE_CHILDREN)[:2]),peak_RSS_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        account="Website historical analysis",excluded="checkout, dependency installation, connector preparation and B review",
        artifact_bytes_before_cost=sum(p.stat().st_size for p in dest.iterdir())))
    print((dest/"REPORT.md").read_text(),flush=True)

if __name__=="__main__":
    main()
