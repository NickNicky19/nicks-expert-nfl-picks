"""Category estimates from the retained forecast freeze and case grades."""
from collections import Counter,defaultdict
from math import sqrt
import json
import random
from statistics import mean

from historical_strength_2026 import ARMS, CATS, grade, study, write


def interval(groups):
    keys=sorted(groups)
    if len(keys)<2:return None
    rng=random.Random(20261201)
    totals=[(sum(groups[k]),len(groups[k])) for k in keys]
    estimates=[]
    for _ in range(1000):
        sample=rng.choices(totals,k=len(keys))
        estimates.append(sum(x for x,n in sample)/sum(n for x,n in sample))
    estimates.sort()
    return [estimates[24],estimates[974]]


def measures(rows,arm):
    def point(r):return r["original"] if arm=="original" else r["points"].get(arm)
    avail=[r for r in rows if study.number(point(r))]
    known=[r for r in avail if r["actual"] is not None]
    errors=[point(r)-r["actual"] for r in known]
    mse=mean(x*x for x in errors) if errors else None
    result=dict(expected=len(rows),available=len(avail),unavailable=len(rows)-len(avail),known=len(known),
                dnp=sum(r["participation"]=="dnp" for r in avail),unknown=sum(r["actual"] is None and r["participation"]!="dnp" for r in avail),
                games=len({r["g"] for r in known}),weeks=sorted({r["week"] for r in known}),
                MAE=mean(abs(x) for x in errors) if errors else None,MSE=mse,RMSE=sqrt(mse) if mse is not None else None,bias=mean(errors) if errors else None)
    assert result["known"]+result["unknown"]+result["dnp"]==len(avail)
    for policy in ("margin","strict"):
        decisions=[(r,r["decisions"][arm][policy]) for r in rows if arm in r["decisions"]]
        pairs=Counter()
        own={}
        for target in ("over","under","combined"):
            chosen=[v for r,(side,v) in decisions if side in ("over","under") and target in ("combined",side)]
            own[target]=dict(grade.tally(chosen),selected=len(chosen))
        for r,(side,res) in decisions:
            cside,cres=r["decisions"]["1"][policy]
            pairs[(side,res,cside,cres)]+=1
        result[policy]=dict(offers=len(decisions),no_offer=len(rows)-len(decisions),abstain=sum(pair[0]=="abstain" for _,pair in decisions),
                            unavailable=sum(pair[0]=="unavailable" for _,pair in decisions),own=own,
                            same_offers_candidate_result_control_result={"|".join(key):value for key,value in pairs.items()})
    return result


def differences(rows,arm):
    cells=defaultdict(list)
    for r in rows:
        actual=r["actual"]
        if arm not in r["points"] or actual is None:continue
        ctrl=r["points"]["1"]
        cells["MAE",r["g"]].append(abs(r["points"][arm]-actual)-abs(ctrl-actual))
        for p in ("margin","strict"):
            if not r["decisions"]:continue
            v=r["decisions"][arm][p][1];c=r["decisions"]["1"][p][1]
            if v in ("hit","miss") and c in ("hit","miss"):cells[p,r["g"]].append(int(v=="hit")-int(c=="hit"))
    out={}
    for metric in ("MAE","margin","strict"):
        g={game:values for (k,game),values in cells.items() if k==metric}
        v=[x for vals in g.values() for x in vals]
        out[metric]=dict(delta=mean(v) if v else None,interval=interval(g),games=len(g),cases=len(v))
    return out


def report(out,rows,lists,boards):
    panels=defaultdict(list)
    for r in rows:
        source="PROVIDER" if r["source"] in ("literal_saved_provider_projection","provider_projection") else "HISTORY" if r["source"] in ("reconstructed_exact_saved_history_values","qualified_history_average") else "OTHER_OR_UNKNOWN"
        for stratum in ("ALL",source):
            panels[r["lane"],r["tier"],r["model"],r["k"],stratum].append(r)
    tables=[];compact=[]
    for key,group in sorted(panels.items()):
        by_week=defaultdict(list)
        for r in group:by_week[r["week"]].append(r)
        weeks=sorted(by_week)
        for arm in ["original",*ARMS]:
            if arm=="original" and key[1]!="ORIGINAL_INPUT":continue
            weekly={w:measures(by_week[w],arm) for w in weeks}
            overall=measures(group,arm)
            maes=[v["MAE"] for v in weekly.values() if v["known"]]
            loo={w:(sum(v["MAE"]*v["known"] for wk,v in weekly.items() if wk!=w and v["known"])/n if (n:=sum(v["known"] for wk,v in weekly.items() if wk!=w)) else None) for w in weeks}
            est=differences(group,arm) if arm in ("0","0.5") and key[-1]=="ALL" else None
            tables.append(dict(lane=key[0],tier=key[1],model=key[2],category=key[3],stratum=key[4],arm=arm,weekly=weekly,pooled=overall,
                               equal_week_MAE=mean(maes) if maes else None,leave_one_week_out_MAE=loo,paired_contrasts=est))
            if key[0]=="COMMON" and key[1]=="ORIGINAL_INPUT" and key[-1]=="ALL" and arm in ARMS:
                compact.append([key[2],key[3],arm,overall["weeks"],overall["known"],overall["MAE"],overall["strict"]["own"]["combined"]["hit"],overall["strict"]["own"]["combined"]["n_decided"]])
    write(out,"metrics.json.gz",tables)
    matrix=[]
    for week in range(1,13):
        for cat in (*CATS,"anytime_td","nick-chart-ppr-v1"):
            scopes=[e for e in boards if e["week"]==week]
            sel=[s for s in scopes if s["lane"]=="COMMON" and s["tier"]=="ORIGINAL_INPUT"]
            subset=[r for r in rows if r["week"]==week and r["k"]==cat and r["lane"]=="COMMON" and r["tier"]=="ORIGINAL_INPUT"]
            matrix.append(dict(week=week,category=cat,origins=[s["origin"] for s in scopes],common_available_points=sum(bool(r["points"]) for r in subset),
                common_known=sum(bool(r["points"]) and r["actual"] is not None for r in subset),
                common_offers=sum(bool(r["decisions"]) for r in subset),top_snapshot_states=[s["selection"] for s in sel] or ["UNAVAILABLE_NO_COMMON_BOARD"],
                v3_asof="Historical origin lacks authenticated complete native/roster/source-vintage closure for exact released v3",
                state="UNSUPPORTED_EXACT_CHART" if cat=="nick-chart-ppr-v1" else "FACTOR_BYPASS_SEE_ANYTIME" if cat=="anytime_td" else "NO_COMMON_BOARD" if not sel else "SEE_CASE_AND_BASE_PARTITIONS"))
    write(out,"coverage.json",matrix)
    summary=defaultdict(list)
    origins={b["origin"]:b for b in boards}
    for s in lists:
        b=origins[s["origin"]]
        if s["arm"]=="ORIGINAL_TYPED_DISPLAY":
            policy=b["original_typed_display"]["policy"]
        elif s["arm"]=="ORIGINAL_BOARD_LIST":
            policy=f"ORIGINAL_UNVERIFIED_SELECTOR_W{s['week']:02d}"
        else:
            policy=b.get("policy_sha256")
        summary[s["lane"],s["tier"],s["arm"],s["side"],b["model"],policy].append(s)
    selected=[]
    for key,ss in sorted(summary.items()):
        statuses=[p["result"] for s in ss for p in s["picks"]]
        selected.append(dict(lane=key[0],tier=key[1],arm=key[2],side=key[3],historical_model=key[4],selector=key[5],weeks=[s["week"] for s in ss],
            tally=grade.tally(statuses),selected=len(statuses),tickets=dict(Counter(s["first_six"]["result"] for s in ss if "first_six" in s)),
            week_records=[dict(week=s["week"],tally=s["tally"],selected=s["selected"],overlap=s.get("overlap"),categories=s["categories"]) for s in ss],
            warning="Own lists. Compare within matching historical model/policy periods; exposure and unknown outcomes limit inference."))
    write(out,"selection-summary.json",selected)
    lines=["# Website matchup strengths, 2026 Weeks 1–12","","Common-origin numerical and strict-side records by historical control. All historical estimates are exploratory. Quote publication clocks are unverified. The ten categories use distinct scales.","","| Historical control | Target | α | Weeks with outcomes | Known | MAE | Strict correct/decided |","|---|---|---:|---|---:|---:|---:|"]
    for m,k,a,w,n,v,h,d in compact:lines.append(f"| {m} | {k} | {a} | {','.join(map(str,w))} | {n} | {v:.4f} | {h}/{d} |" if v is not None else f"| {m} | {k} | {a} | — | 0 | — | {h}/{d} |")
    lines+=["","The artifact includes paired game intervals, weekly and leave-one-week-out MAE, source strata, full-case control comparisons, each arm’s own lists and statistical ticket outcomes. Files ending in .json.gz contain UTF-8 JSON. W1–3 have no primary main-history board. The older W5 board and per-game native views have their own horizons. Exact chart PPR is unsupported. Anytime TD is scored once per native origin. The separate fixed-proxy W12 experiment and prospective W13+ registration retain their original identities."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n")
