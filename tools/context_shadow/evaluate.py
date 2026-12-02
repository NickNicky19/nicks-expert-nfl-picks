"""Grade reopened frozen shadow forecasts on the existing statistical outcome bindings."""
from collections import Counter, defaultdict
from math import sqrt
from statistics import mean
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import random

from replay import archive, bet, git_bytes, save
from opportunity import study, scoring
from matchup_strength_study_v1 import grade


def reopen(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def score(side, actual, status, line):
    if side not in ("over","under"):
        return side
    return grade.result(side,actual,line) if actual is not None else "dnp" if status=="dnp" else "unresolved"


def direction(point, line, margin):
    if point is None:
        return "unavailable"
    return "over" if point-line>margin else "under" if line-point>margin else "abstain"


def period(w):
    return "W6-7" if w<=7 else "W8" if w==8 else "W9-12"


def cluster(samples):
    """Pairs of numerator and denominator per cluster; estimate pooled ratio."""
    if len(samples)<2 or not sum(y for x,y in samples):
        return None
    rng=random.Random(20261202)
    boot=[]
    for _ in range(1000):
        s=rng.choices(samples,k=len(samples))
        denominator=sum(y for x,y in s)
        if denominator:
            boot.append(sum(x for x,y in s)/denominator)
    boot.sort()
    return [boot[int(.025*(len(boot)-1))],boot[int(.975*(len(boot)-1))]]


def metrics(rows, arm):
    errors=[r[arm]-r["actual"] for r in rows if r[arm] is not None and r["actual"] is not None]
    n=len(errors)
    coverage=Counter("missing_forecast" if r[arm] is None else "known" if r["actual"] is not None else
                     "dnp" if r["participation"]=="dnp" else "unknown" for r in rows)
    boards=Counter(r["attribution"] for r in rows)
    signs={k:sum(f(x) for x in errors) for k,f in (("above",lambda x:x>0),("below",lambda x:x<0),("exact",lambda x:x==0))}
    products={}
    for policy in ("strict","margin"):
        offers=[r["decisions"][arm][policy] for r in rows if r.get("decisions")]
        products[policy]={side:dict(Counter(result for chosen,result in offers if chosen==side)) for side in ("over","under","abstain","unavailable")}
    return dict(rows=len(rows),coverage=dict(coverage),attribution=dict(boards) if arm=="O1" else {"reference":len(rows)},
                games=len({r["g"] for r in rows}),mae=mean(map(abs,errors)) if n else None,
                rmse=sqrt(mean(x*x for x in errors)) if n else None,bias=mean(errors) if n else None,
                sign_count=signs,sign_percent={k:100*v/n if n else None for k,v in signs.items()},offers=products)


def pairs(rows):
    paired=[r for r in rows if r["actual"] is not None and r["O0"] is not None and r["O1"] is not None]
    intervals={}
    for policy in ("MAE","strict","margin"):
        by_game=defaultdict(list)
        for r in paired:
            if policy=="MAE":
                val=abs(r["O1"]-r["actual"])-abs(r["O0"]-r["actual"])
            else:
                if not r["decisions"]:
                    continue
                b,c=(r["decisions"][arm][policy][1] for arm in ("O0","O1"))
                if b not in ("hit","miss") or c not in ("hit","miss"):
                    continue
                val=int(c=="hit")-int(b=="hit")
            by_game[r["g"]].append(val)
        series=[(sum(v),len(v)) for v in by_game.values()]
        intervals[policy]=dict(games=len(series),n=sum(n for _,n in series),
            delta=sum(x for x,_ in series)/sum(n for _,n in series) if series else None,
            interval=[0,0] if len(series)>=2 and all(x==0 for x,_ in series) else cluster(series))
    return intervals


def grade_rankings(batches,outcomes,by_origin):
    previous_boards = {}
    for batch in batches:
        w=batch["week"]
        control_points = {}
        if not batch.get("origin"):
            board = json.loads(git_bytes(batch["ref"],"output/data/week.json"))
            started = {g["id"] for g in board["games"] if g["state"]!="pre" or study.clock(g["kickoff"])<=study.clock(batch["decision_at"])}
            previous = previous_boards.get(w,{})
            players = {p["id"]: previous.get(p["id"],p) if p["game_id"] in started else p for p in board["players"]}
            previous_boards[w] = players
            control_points = {(p["game_id"], p["id"], prop["key"]): prop for p in players.values() for prop in p["props"]}
        shared={}
        for arm,sides in batch["picks"].items():
            for side,rows in sides.items():
                for p in rows:
                    key=(w,p["game_id"],p["player_id"],p["key"])
                    actual,status,source=outcomes.get(key,(None,"unresolved","NO_BOUND_OUTCOME"))
                    result=score(side,actual,status,p["line"])
                    p.update(actual=actual,outcome_source=source,result=result)
                    identity=(w,*bet(p))
                    if identity in shared and result!=shared[identity]:
                        raise ValueError("Conflicting identical bet settlement")
                    shared[identity]=result
                    r=by_origin.get((batch.get("origin"),*key[1:]))
                    if r and r["book"]==p["line_from"] and r["line"]==p["line"]:
                        p["control_margin_same_offer"]=r["decisions"]["O0"]["margin"]
                    else:
                        prop=control_points.get(key[1:])
                        if prop and prop.get("line_from")==p["line_from"] and prop.get("line")==p["line"]:
                            control_side=direction(prop.get("adj"),p["line"],scoring.CATEGORIES[p["key"]]["lean"])
                            p["control_margin_same_offer"]=[control_side, score(control_side,actual,status,p["line"])]
                        else:
                            p["control_margin_same_offer"]=["unavailable","unavailable"]
        batch["results"]={}
        for arm,lists in batch["picks"].items():
            s={}
            for side,rows in lists.items():
                bets=set(map(bet,rows))
                ref=set(map(bet,batch["picks"]["O0"][side]))
                s[side]=dict(selected=len(rows),outcomes=dict(Counter(r["result"] for r in rows)),
                             by_category=dict(Counter(r["key"] for r in rows)),shared=len(bets&ref),replacements=len(bets-ref))
            legs=[r["result"] for r in lists["under"][:6]]
            s["first_six"]=dict(ordered_legs=legs,ticket="NO_TICKET" if len(legs)<6 else "FAIL" if "miss" in legs else
                                "ALL_HIT" if legs==["hit"]*6 else "INDETERMINATE")
            batch["results"][arm]=s
    return batches


def list_summary(batches):
    result=[]
    for label in ("W6-7","W8","W9-12"):
        panel=[b for b in batches if period(b["week"])==label]
        record={"period":label,"weeks":[b["week"] for b in panel]}
        for arm in ("O0","O1"):
            wk=[b["results"][arm] for b in panel]
            record[arm]={s:dict(sum((Counter(w[s]["outcomes"]) for w in wk),Counter())) for s in ("over","under")}
            record[arm]["tickets"]=dict(Counter(w["first_six"]["ticket"] for w in wk))
        def estimate(sample,arm,k):
            if k=="ticket":
                return mean(b["results"][arm]["first_six"]["ticket"]=="ALL_HIT" for b in sample)
            counts=sum((Counter(b["results"][arm][k]["outcomes"]) for b in sample),Counter())
            n=counts["hit"]+counts["miss"]
            return counts["hit"]/n if n else None
        intervals={}
        for k in ("over","under","ticket"):
            rng=random.Random(20261202)
            diffs=[]
            if len(panel)>1:
                for _ in range(1000):
                    weeks=rng.choices(panel,k=len(panel))
                    a,b=(estimate(weeks,arm,k) for arm in ("O0","O1"))
                    if None not in (a,b):
                        diffs.append(b-a)
            diffs.sort()
            intervals[k]=[diffs[int(.025*(len(diffs)-1))],diffs[int(.975*(len(diffs)-1))]] if diffs else None
        record["paired_week_intervals"]=intervals
        result.append(record)
    return result


def evaluate(frozen,out):
    manifest=json.loads((frozen/"FREEZE.json").read_bytes())
    for name,sha in manifest["files"].items():
        assert hashlib.sha256((frozen/name).read_bytes()).hexdigest()==sha
    out.mkdir(parents=True,exist_ok=False)
    qb={(r["origin"],r["g"],r["p"]):r for r in reopen(frozen/"points.json.gz")}
    cases=archive("graded-cases.json.gz")
    outcomes={}
    for r in cases:
        key=(r["week"],r["g"],r["p"],r["k"])
        value=(r["actual"],r["participation"],r["outcome_source"])
        if key in outcomes and outcomes[key][:2]!=value[:2]:
            raise ValueError("Inconsistent bound outcomes "+str(key))
        outcomes[key]=value
    seq_prior=archive("sequential-grades.json.gz")
    for b in seq_prior["batches"]:
        for sides in b["picks"].values():
            for picks in sides.values():
                for p in picks:
                    key=(b["week"],p["game_id"],p["player_id"],p["key"])
                    value=(p["actual"],"played" if p["actual"] is not None else "dnp" if p["result"]=="dnp" else "unresolved",p["outcome_source"])
                    if key in outcomes and outcomes[key][0]!=value[0]:
                        raise ValueError("Inconsistent sequential outcome")
                    outcomes.setdefault(key,value)
    rows=[]
    for r in cases:
        if r["tier"]!="ORIGINAL_INPUT" or r["lane"]!="COMMON":
            continue
        key=(r["origin"],r["g"],r["p"])
        c=qb.get(key) if r["k"]=="pass_yd" else None
        if c and c["control"]!=r["original"]:
            raise ValueError("Original point identity")
        item={k:r[k] for k in ("origin","week","g","p","k","pos","line","book","classification","model","source","participation","outcome_source","actual")}
        base=c["base_source"] if c else r["source"]
        item.update(O0=r["original"],O1=c["point"] if c else r["original"],attribution=c["state"] if c else "UNCHANGED_REFERENCE",
                    base_stratum="provider" if "provider" in base else "fallback" if "history" in base or "average" in base else "unavailable",decisions={})
        if r["book"] in ("dk","sleeper") and study.number(r["line"]):
            for arm in ("O0","O1"):
                d={}
                for policy,margin in (("strict",0),("margin",scoring.CATEGORIES[r["k"]]["lean"])):
                    side=direction(item[arm],r["line"],margin)
                    d[policy]=[side,score(side,r["actual"],r["participation"],r["line"])]
                item["decisions"][arm]=d
            if item["decisions"]["O0"]!=r["decisions"]["original"]:
                raise ValueError("Historical control grade drift")
        rows.append(item)
    emitted={(r["origin"],r["g"],r["p"]) for r in rows if r["k"]=="pass_yd"}
    for k,c in qb.items():
        if k in emitted:
            continue
        assert c["control"] is None and c["point"] is None
        original=next(b for b in manifest["boards"] if b["origin"]==c["origin"])
        value,status,source=outcomes.get((c["week"],c["g"],c["p"],"pass_yd"),(None,"unresolved","NO_RETAINED_CASE"))
        rows.append(dict(origin=c["origin"],week=c["week"],g=c["g"],p=c["p"],k="pass_yd",pos="QB",
            line=None,book=None,classification="UNCLASSIFIED",model=original["model"],source="NO_SAVED_POINT",
            participation=status,outcome_source=source,actual=value,O0=None,O1=None,attribution=c["state"],
            base_stratum="unavailable",decisions={}))
    index={(r["origin"],r["g"],r["p"],r["k"]):r for r in rows}
    assert len(index)==len(rows)
    groups=defaultdict(list)
    for r in rows:
        for label in (str(r["week"]),period(r["week"])):
            for stratum in ("combined",r["base_stratum"]):
                groups[label,r["k"],stratum].append(r)
    results=[dict(period=label,category=key,base=stratum,O0=metrics(v,"O0"),O1=metrics(v,"O1"),paired=pairs(v))
             for (label,key,stratum),v in sorted(groups.items())]
    weekly=grade_rankings(reopen(frozen/"lists.json.gz"),outcomes,index)
    sequential=grade_rankings(reopen(frozen/"prefixes.json.gz"),outcomes,index)
    files={name:save(out/name,data) for name,data in (("case-grades.json.gz",rows),("metrics.json.gz",results),
        ("lists-graded.json.gz",weekly),("sequential-graded.json.gz",sequential),("selections.json",list_summary(weekly)))}
    save(out/"GRADES.json",dict(files=files,outcome_archive=manifest["archive"],prefix_stops=seq_prior["stops"],
        coverage="W1-3 unavailable, W4 partial, W5 stale. W6-12 original inputs only. Ten point categories, unaltered anytime event, exact chart PPR unsupported."))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    evaluate(args.frozen,args.out)
