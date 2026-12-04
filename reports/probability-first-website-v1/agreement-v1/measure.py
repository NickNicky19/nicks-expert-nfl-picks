"""Grade already frozen lists and compare saved point arms. No training or candidate selection."""
import collections
import gzip
import hashlib
import json
import math
import statistics
import sys
import zipfile
from pathlib import Path

C=collections.Counter
D=collections.defaultdict
REVISIONS=("registered","lab_later","website_checked")


def rate(c):
    n=c["hit"]+c["miss"]
    return c["hit"]/n if n else None


def result(side, actual, line, dnp):
    if side not in ("over","under"): return "abstain"
    if dnp: return "statistical_dnp"
    if actual is None: return "unknown"
    if actual==line: return "push"
    return "hit" if (actual>line)==(side=="over") else "miss"


def run(root,out):
    src=json.loads(gzip.decompress((root/"native/graded-cases.json.gz").read_bytes()))
    all_cases={(r["week"],r["g"],r["p"],r["k"]):r for r in src if r["tier"]=="ORIGINAL_INPUT" and r["lane"]=="COMMON"}
    assert len(all_cases)==10517
    with zipfile.ZipFile(root/"website-grade-overlay-v2.zip") as z: checked=json.loads(z.read("adjudications.json"))
    grades={(r["week"],r["event"],r["player"],r["category"]):r for r in checked}
    dnp={key[:3] for key,r in grades.items() if r["website_status"]=="ADMIT_STATISTICAL_DNP"}
    def actual(k,rev):
        base=all_cases[k]; data=grades.get(k)
        if rev=="registered": return base["actual"],base["participation"]=="dnp"
        if data and (rev=="lab_later" or data["website_status"].startswith("ADMIT")):
            return data["lab_value"],data["lab_state"]=="dnp"
        if base["actual"] is None and k[:3] in dnp: return None,True
        return base["actual"],base["participation"]=="dnp"
    frozen=json.loads((out/"FROZEN_LISTS.json").read_bytes())
    tally,weekly,same,turnover= D(C),D(C),D(C),D(C)
    per_game=D(lambda:D(C))
    per_slot=[]
    for w in range(9,13):
        b=frozen[f"board{w}"]
        for arm,lists in b["picks"].items():
            for side,picks in lists.items():
                fullkeys={(x["game_id"],x["player_id"],x["key"],x["line_from"],x["line"]) for x in b["picks"]["R0"][side]}
                for rev in REVISIONS:
                    prefix=[]
                    for pos,x in enumerate(picks):
                        key=(w,x["game_id"],x["player_id"],x["key"])
                        r=all_cases[key]
                        assert (r["book"],r["line"])==(x["line_from"],x["line"])
                        v,n=actual(key,rev); state=result(side,v,r["line"],n)
                        counts=(rev,arm,side,"top12")
                        tally[counts][state]+=1;weekly[(w,)+counts][state]+=1
                        per_game[counts][(w,r["g"])][state]+=1
                        ctrl=r["decisions"]["1"]["margin"][0]
                        same[(rev,arm,side)][ctrl+"/"+result(ctrl,v,r["line"],n)]+=1
                        identical=(*key[1:],r["book"],r["line"]) in fullkeys
                        per_slot.append(dict(week=w,origin=b["origin"],revision=rev,arm=arm,side=side,rank=pos+1,
                            first_six=pos<6,player=key[2],game=key[1],category=key[3],source=r["source"],book=r["book"],
                            market_period=r["period"],line=r["line"],point=x["adj"],grade=state,statistical_actual=v,
                            statistical_dnp=n,venue_settlement="unknown",R0_selected=identical,R0_margin=ctrl,
                            R0_margin_grade=result(ctrl,v,r["line"],n)))
                        turnover[(w,arm,side)]["retained" if identical else "replacement"]+=int(rev=="registered")
                        if pos<6:
                            prefix.append(state);counts=(rev,arm,side,"legs6");tally[counts][state]+=1;weekly[(w,)+counts][state]+=1
                    ticket=("no_ticket" if len(prefix)<6 else "failed" if "miss" in prefix else "all_hit" if prefix==["hit"]*6 else "incomplete")
                    counts=(rev,arm,side,"tickets");tally[counts][ticket]+=1;weekly[(w,)+counts][ticket]+=1
    settlement={}
    for row in per_slot:
        identity=tuple(row[k] for k in ("week","origin","revision","game","player","category","book","market_period","line","side"))
        assert settlement.setdefault(identity,row["grade"])==row["grade"]
    assert len(per_slot)==4*7*24*3
    (root/"website-graded-policy-slots-v1.json.gz").write_bytes(gzip.compress(json.dumps(per_slot,separators=(",",":")).encode(),mtime=0))
    paired=[]
    for rev in REVISIONS:
        for alt in ("0","0.5","R1","R2"):
            a=(rev,alt,"under","top12");b=(rev,"R0","under","top12")
            delta=rate(tally[a])-rate(tally[b]);jg=[]
            gamekeys=per_game[a].keys()|per_game[b].keys()
            for g in gamekeys:
                sub=rate(tally[a]-per_game[a].get(g,C()))-rate(tally[b]-per_game[b].get(g,C()))
                jg.append(sub)
            jse=math.sqrt((len(jg)-1)/len(jg)*sum((v-statistics.mean(jg))**2 for v in jg))
            paired.append(dict(revision=rev,arm=alt,product="top12_under",delta_vs_R0=delta,
                leave_one_week_out={w:rate(tally[a]-weekly[(w,)+a])-rate(tally[b]-weekly[(w,)+b]) for w in range(9,13)},
                distinct_union_games=len(jg),delete_one_game_jackknife_SE=jse,retrospective=True))
    def fmt(d,keys):
        return [dict(zip(keys,k),counts=dict(v)) for k,v in d.items()]
    policies=dict(cumulative=fmt(tally,["revision","arm","side","product"]),
                  weekly=fmt(weekly,["week","revision","arm","side","product"]),paired=paired,
                  control_on_all_candidate_selected=fmt(same,["revision","arm","side"]),
                  top12_overlap_with_full=fmt(turnover,["week","arm","side"]),
                  scope="Four exposed complete pre-slate snapshots. Statistical results only. Weekly tickets retain unresolved leg states; a miss establishes failure. Game SE descriptive; first-six conclusions have four blocks. No prospective or sequential result.")
    (out/"POLICY_RESULTS.json").write_text(json.dumps(policies,separators=(",",":"))+"\n")
    metrics=D(C);directions=D(C);paired_error=D(lambda:D(list))
    for key,r in all_cases.items():
        w,g,p,k=key; source="provider" if key in grades else "fallback"
        assert (source=="provider")== (r["source"]=="literal_saved_provider_projection")
        for rev in REVISIONS:
            v,n=actual(key,rev)
            for arm,point in r["points"].items():
                for block in (str(w),"W6-12","W6-7" if w<=7 else "W8" if w==8 else "W9-12"):
                    m=metrics[(block,source,k,arm,rev)]
                    m["available"]+=1
                    if n: m["dnp"]+=1
                    elif v is None: m["unknown"]+=1
                    else:
                        err=point-v;m["known"]+=1;m["abs"]+=abs(err);m["squared"]+=err*err;m["signed"]+=err
                        m["above" if err>0 else "below" if err<0 else "exact"]+=1
                    if r["book"] in ("sleeper","dk"):
                        for prod in ("strict","margin"):
                            side=r["decisions"][arm][prod][0]; state=result(side,v,r["line"],n)
                            directions[(block,source,k,arm,rev,prod)][side+"/"+state]+=1
                if v is not None and arm!="0":
                    paired_error[(source,k,arm,rev)][g].append(abs(point-v)-abs(r["points"]["0"]-v))
    numerical=[]
    for key,m in metrics.items():
        known=m["known"]
        numerical.append(dict(zip(("period","base","category","strength","revision"),key),
            available=m["available"],known=known,unknown=m["unknown"],statistical_dnp=m["dnp"],
            MAE=m["abs"]/known if known else None,RMSE=math.sqrt(m["squared"]/known) if known else None,
            signed_error=m["signed"]/known if known else None,above=m["above"],below=m["below"],exact=m["exact"]))
    differences=[]
    for key,groups in paired_error.items():
        su=sum(map(sum,groups.values()));n=sum(map(len,groups.values()))
        jack=[(su-sum(v))/(n-len(v)) for v in groups.values() if len(v)<n]
        deviations=sum((v-statistics.mean(jack))**2 for v in jack) if len(jack)>1 else None
        differences.append(dict(zip(["base","category","strength","revision"],key),known=n,games=len(groups),
            delta_MAE_vs_same_base_no_adjustment=su/n,delete_one_game_jackknife_SE=math.sqrt((len(jack)-1)/len(jack)*deviations) if deviations is not None else None))
    (out/"POINT_AND_DIRECTION_RESULTS.json.gz").write_bytes(gzip.compress(json.dumps(dict(numerical=numerical,
        offered_directions=fmt(directions,["period","base","category","strength","revision","product"]),
        paired_numerical=differences),separators=(",",":")).encode(),mtime=0))
    for rev in REVISIONS:
        print(rev, [(a,dict(tally[rev,a,"over","top12"]),dict(tally[rev,a,"under","top12"]),dict(tally[rev,a,"under","tickets"])) for a in ("0","0.5","R0","R1","R2")])


if __name__=="__main__":
    run(Path(sys.argv[1]),Path(__file__).resolve().parent)
