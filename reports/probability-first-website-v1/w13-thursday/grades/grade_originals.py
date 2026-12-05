"""Rebuild the immutable Thursday event grades and first pending full-slate snapshot.

python path/to/grade_originals.py verify
python path/to/grade_originals.py extract SOURCE_DIRECTORY FRESH_OUTPUT_DIRECTORY
Every extract input is checked against SOURCE_LOCK.json. Verify works offline using
the published event-specific witnesses. Raw sources are opened only for extract.
"""
from collections import Counter
import csv
import gzip
import hashlib
import html
import json
import lzma
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "pull"))
import grade
import scoring

EVENT = "401873096"
GAME = "2026_13_KC_LA"
DATA = HERE.parent
FIELDS = {"pass_yd":"passing_yards", "pass_td":"passing_tds", "pass_cmp":"completions",
          "pass_att":"attempts", "pass_int":"passing_interceptions", "rush_att":"carries",
          "rush_yd":"rushing_yards", "rec":"receptions", "rec_yd":"receiving_yards",
          "rush_td":"rushing_tds","rec_td":"receiving_tds"}
ESPN = {"passing": {"passingYards":"pass_yd","passingTouchdowns":"pass_td","interceptions":"pass_int"},
        "rushing":{"rushingAttempts":"rush_att","rushingYards":"rush_yd","rushingTouchdowns":"rush_td"},
        "receiving":{"receptions":"rec","receivingYards":"rec_yd","receivingTouchdowns":"rec_td"}}
# Reviewed, explicitly stated reserve placements in the official transaction tables.
# A return-to-practice designation is different from an activation. W13 game-week
# reserve status, the final event and absence of contradictory appearance are required.
RESERVE = {"10214":("la_tx","11/28","TE Davis Allen on Injured Reserve"),
           "11623":("la_tx","11/10","WR Jordan Whittington to Reserve/Injured List"),
           "12487":("la_tx","10/02","TE Terrance Ferguson on Reserve/Injured"),
           "12505":("kc_tx","12/02","Jalen Royals placed on Reserve/Injured"),
           "2133":("la_tx","10/20","WR Davante Adams on Injured Reserve"),
           "8188":("kc_tx","10/12","Tyquan Thornton (WR) placed on Reserve/Injured"),
           "9493":("la_tx","11/12","WR Puka Nacua on Injured Reserve")}


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(p, value):
    p.write_text(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+"\n")


def single(items):
    if len(items)>1:
        raise ValueError("Ambiguous bound identity")
    return next(iter(items),None)


def team(name):
    return "LAR" if name=="LA" else name


def extract(root):
    for key, ref in read(HERE/"SOURCE_LOCK.json").items():
        if sha(root/key)!=ref["sha256"]:
            raise ValueError(f"Source differs: {key}")
    q=read(DATA/"EVENT_QUERY_V1.json")
    website_board=read(root/"board")
    assert sha(root/"board")==q["board_sha256"]
    header=read(root/"espn")["header"]
    final=single([g for g in read(root/"grade_board")["games"] if g["id"]==EVENT])
    assert final and final["completed"] and (final["away"],final["away_score"],final["home"],final["home_score"])==("KC",17,"LAR",10)
    game=header["competitions"][0]
    assert header["id"]==EVENT and header["season"]["year"]==2026 and header["season"]["type"]==2 and header["week"]==13
    assert game["status"]["type"]["completed"] and {r["team"]["abbreviation"]:r["score"] for r in game["competitors"]}=={"KC":"17","LAR":"10"}
    slate=read(root/"slate")
    assert slate["season"]["year"]==2026 and slate["week"]["number"]==13
    states={e["id"]:dict(state=e["status"]["type"]["name"],kickoff=e["date"]) for e in slate["events"]}
    csvs={}
    for key in ("weekly","roster","snaps"):
        with gzip.open(root/key,"rt") as f:
            csvs[key]=[r for r in csv.DictReader(f) if r["season"]=="2026" and r["week"]=="13"
                       and r.get("season_type",r.get("game_type"))=="REG" and
                       r.get("game_id",GAME)==GAME and team(r["team"]) in ("KC","LAR")]
    stats=read(root/"stats")
    c_rows=json.loads(lzma.decompress((root/"C_orig").read_bytes()))
    c_q=read(root/"C_query")
    assert c_q["event"]["native_event_id"]==EVENT and c_q["event"]["game_id"]==GAME
    people={p["id"]:p for p in q["players"]}
    queries={r["sleeper_id"]:r for r in c_q["rows"]}
    for f in c_rows:
        p=queries[f["sleeper_id"]]
        assert f["product"]==c_q["product"] and f["game_id"]==GAME and all(f[k]==p[k] for k in ("player_id","position","team","opponent_team"))
        if f["sleeper_id"] not in people:
            people[f["sleeper_id"]]={"id":f["sleeper_id"],"game_id":EVENT,"pos":p["position"],
                 "team":team(p["team"]),"opp":team(p["opponent_team"]),"espn_id":p["espn_player_id"],"name":None}
    espn_boxes={}
    for t in read(root/"espn")["boxscore"]["players"]:
        for group in t["statistics"]:
            category=group["name"]
            if category not in ESPN:
                continue
            for a in group["athletes"]:
                if a.get("didNotPlay") is True:
                    continue
                view=espn_boxes.setdefault((t["team"]["abbreviation"],a["athlete"]["id"]),{})
                cells=dict(zip(group["keys"],a["stats"],strict=True))
                for key,target in ESPN[category].items():
                    if cells[key] not in ("--","-",""):
                        view[target]=int(cells[key])
                if category=="passing":
                    view["pass_cmp"],view["pass_att"]=map(int,cells["completions/passingAttempts"].split("/"))
    players={}
    for pid,p in people.items():
        assert p["game_id"]==EVENT and {p["team"],p["opp"]}=={"KC","LAR"}
        rr=[r for r in csvs["roster"] if team(r["team"])==p["team"] and
            ((r["sleeper_id"] and r["sleeper_id"]==pid) or (p["espn_id"] and r["espn_id"]==p["espn_id"]))]
        r=single(rr)
        assert not r or ((not p["espn_id"] or r["espn_id"]==p["espn_id"]) and
            (not r["sleeper_id"] or r["sleeper_id"]==pid))
        if r and pid in queries:
            assert r["gsis_id"]==queries[pid]["player_id"] and r["espn_id"]==queries[pid]["espn_player_id"]
        if r and r["position"]!=p["pos"]:
            r=None
        espid=p["espn_id"] or (r and r["espn_id"])
        weekly=single([v for v in csvs["weekly"] if r and r["gsis_id"] and v["player_id"]==r["gsis_id"]
                       and team(v["team"])==p["team"] and team(v["opponent_team"])==p["opp"] and v["position"]==p["pos"]])
        snaps=single([v for v in csvs["snaps"] if r and r["pfr_id"] and v["pfr_player_id"]==r["pfr_id"]
                      and team(v["team"])==p["team"] and team(v["opponent"])==p["opp"]])
        entry=grade._bound_stats(website_board,p,stats.get(pid),game_id=EVENT)
        if pid in stats:
            assert entry and entry.get("pos")==p["pos"]
        keep={k:scoring.component(entry["stats"],k)["value"] for k in FIELDS if entry and k in entry["stats"]}
        native_part=grade.participation(entry)
        snap_counts={k:int(snaps[k]) for k in ("offense_snaps","defense_snaps","st_snaps")} if snaps else {}
        explicit=espn_boxes.get((p["team"],espid),{})
        box={k:int(weekly[f]) for k,f in FIELDS.items() if weekly and weekly[f] not in ("NA","")}
        played=native_part=="played" or sum(snap_counts.values())>0 or any(explicit.values())
        tx=None
        if pid in RESERVE:
            source,date,phrase=RESERVE[pid]
            trs=re.findall(r"<tr\b[^>]*>.*?</tr>",(root/source).read_text(),re.I|re.S)
            rows=[" ".join(html.unescape(re.sub("<[^>]+>"," ",v)).split()) for v in trs]
            assert len([v for v in rows if v.startswith(date+" ") and phrase in v])==1
            assert r and r["status"]=="RES" and not played and not weekly
            tx={"source":source,"transaction_date_2026":date,"status":"reserve/injured"}
        elif pid=="4227" and r and r["status"]=="INA":
            assert all("7 K Harrison Butker" in (root/f).read_text() for f in ("kc_inactive","la_inactive"))
            assert not played and not weekly
            tx={"source":"kc_inactive+la_inactive","status":"official inactive"}
        players[pid]=dict(name=p["name"] or (r and r["full_name"]),pos=p["pos"],team=p["team"],opp=p["opp"],espn_id=espid,
              gsis=r and r["gsis_id"],pfr_id=r and r["pfr_id"],roster_status=r and r["status"],
              native_fields=keep,native_participation=native_part,espn_fields=explicit,weekly_fields=box,
              snap_counts=snap_counts,dnp_evidence=tx,appearance="played" if played else "dnp" if tx else "unknown")
    # DNP is separate from an omitted field or absent game-log row.
    esproster=read(root/"kc_event_roster")
    assert f"/events/{EVENT}/competitions/{EVENT}/competitors/12/" in esproster["$ref"]
    assert "/teams/12" in esproster["team"]["$ref"]
    for pid in ("8195","13419","7946","8500","7591","12897"):
        p=players[pid]
        eid=p["espn_id"]
        logname="log_"+eid
        log=read(root/logname)
        assert f"/athletes/{eid}/gamelog?" in read(HERE/"SOURCE_LOCK.json")[logname]["url"]
        regular=single([x for x in log["seasonTypes"] if x["displayName"]=="2026 Regular Season"])
        result=single([x for section in regular["categories"] if section["displayName"]=="Regular Season Stats"
                       for x in section["events"] if x["eventId"]==EVENT])
        esp=log["events"].get(EVENT)
        if result:
            assert esp and esp["week"]==13 and esp["id"]==EVENT and p["team"]==esp["team"]["abbreviation"]
            assert p["opp"]==esp["opponent"]["abbreviation"] and esp["homeTeamScore"]=="10" and esp["awayTeamScore"]=="17"
            assert p["appearance"]=="played" and sum(p["snap_counts"].values())>0
            raw=dict(zip(log["names"],result["stats"],strict=True))
            fieldmap=ESPN["rushing"] | ESPN["receiving"]
            p["espn_log_fields"]={target:int(raw[source]) for source,target in fieldmap.items() if source in raw}
        else:
            assert esp is None
            p["espn_log_fields"]={}
        p["espn_log_source"]=logname
        identity=single([row for row in esproster["entries"] if str(row["playerId"])==eid and row["period"]==0])
        if p["team"]=="KC" and identity is not None:
            assert f"/athletes/{eid}?" in identity["athlete"]["$ref"]
            p["espn_did_not_play"]=identity["didNotPlay"]
            if identity["didNotPlay"] is True:
                assert p["appearance"]=="unknown" and not p["weekly_fields"] and not p["snap_counts"] and not result
    return dict(event=EVENT,game_id=GAME,result="KC 17, LAR 10",final=True,slate=states,players=players,C_originals=c_rows)

def outcome(cat,p,native=False, *, revision=2):
    part=p["native_participation"] if native else p["appearance"]
    if revision>=2 and not native and p.get("espn_did_not_play") is True:
        part="dnp"
    if part!="played":
        return None,"DNP" if part=="dnp" else "UNKNOWN_PARTICIPATION"
    components=("rush_td","rec_td") if cat=="anytime_td" else ("rush_yd","rec_yd") if cat=="rush_rec_yd" else (cat,)
    actual={}
    sources=("native_fields",) if native else ("native_fields","espn_fields","weekly_fields")
    if not native and revision>=2:
        sources+=("espn_log_fields",)
    for component in components:
        vals={p[src][component] for src in sources if p.get(src,{}).get(component) is not None}
        if len(vals)>1:
            return None,"CONFLICT"
        if vals:
            actual[component]=vals.pop()
    value=scoring.anytime_td_event(actual)["value"] if cat=="anytime_td" else scoring.stat_value(cat,actual)
    return value,"KNOWN" if value is not None else "UNKNOWN_FIELD"


def directions(point,line,margin,actual,state):
    gap=point-line
    side="over" if gap>margin else "under" if gap< -margin else None
    result=grade.result(side,actual,line) if side and actual is not None else state.lower() if side else "abstain"
    return {"side":side,"result":result,"point_equal":gap==0}


def numerical(rows,key="forecast_value"):
    errors=[x[key]-x["actual"] for x in rows if x.get(key) is not None and x["actual"] is not None]
    n=len(errors)
    return dict(total=len(rows),known=n,dnp=sum(x["state"]=="DNP" for x in rows),
                unknown=sum(x["actual"] is None and x["state"]!="DNP" for x in rows),
                mae=sum(map(abs,errors))/n if n else None,
                rmse=math.sqrt(sum(e**2 for e in errors)/n) if n else None,
                bias_prediction_minus_actual=sum(errors)/n if n else None,
                above=sum(e>0 for e in errors),below=sum(e<0 for e in errors),equal=sum(e==0 for e in errors))


def tally(rows,policy):
    counts={}
    for side in ("over","under"):
        offers=[r for r in rows if r[policy]["side"]==side]
        counts[side]=dict(Counter(r[policy]["result"] for r in offers),selected=len(offers))
    counts["abstain"]=sum(r[policy]["side"] is None for r in rows)
    counts["point_equal"]=sum(r[policy]["point_equal"] for r in rows)
    counts["expected"]=len(rows)
    return counts


def event_summary(rows):
    available=[r for r in rows if r["available"]]
    known=[r for r in available if r["actual"] is not None]
    return dict(expected=len(rows),available=len(available),unavailable=len(rows)-len(available),known=len(known),
        yes=sum(bool(r["actual"]) for r in known),no=sum(not r["actual"] for r in known),
        unknown=sum(r["state"]!="DNP" and r["actual"] is None for r in available),
        dnp=sum(r["state"]=="DNP" for r in available),
        brier=sum((r["forecast_value"]-r["actual"])**2 for r in known)/len(known) if known else None,
        log_loss=sum(-math.log(r["forecast_value"] if r["actual"] else 1-r["forecast_value"]) for r in known)/len(known) if known else None,
        probability="uncalibrated P(rushing or receiving TD); venue settlement unavailable")


def calculate(w,revision=2):
    q=read(DATA/"EVENT_QUERY_V1.json")
    binding=read(DATA/"m3"/"ORIGINAL_REVIEW.json")
    ranked=read(DATA/"ORDERED_ORIGINAL_V1.json")
    people=w["players"]
    rows=[]
    for raw in q["rows"]:
        r=dict(zip(q["row_columns"],raw,strict=True))
        p=people[r["player_id"]]; actual,state=outcome(r["category"],p,revision=revision)
        native,original_state=outcome(r["category"],p,native=True)
        row=dict(r,name=p["name"],game_id=EVENT,actual=actual,state=state,
                 native_actual=native,native_state=original_state)
        if r["available"] and r["category"]!="anytime_td" and r["line"] is not None:
            for label,margin in [("strict",0),("margin",scoring.CATEGORIES[r["category"]]["lean"])]:
                row[label]=directions(r["forecast_value"],r["line"],margin,actual,state)
        rows.append(row)
    numbers=[r for r in rows if r["category"]!="anytime_td"]
    events=[r for r in rows if r["category"]=="anytime_td"]
    assert (len(rows),len(numbers),sum(r["available"] for r in events))==(145,98,10)
    bycat={c:numerical([r for r in numbers if r["category"]==c]) for c in sorted({x["category"] for x in numbers})}
    bybase={}
    for source in sorted({x["base_source"] for x in numbers}):
        bybase[source]={}
        for c in bycat:
            panel=[r for r in numbers if r["category"]==c and r["base_source"]==source]
            bybase[source][c]={"website":numerical(panel),"exact_unadjusted_base":numerical(panel,"exact_base")}
    offer_panel={}
    for label,allowed in [("external",("dk","sleeper")),("internal_reference",("ours",))]:
        panel=[r for r in numbers if r["line_from"] in allowed]
        offer_panel[label]={k:tally(panel,k) for k in ("strict","margin")}
        offer_panel[label]["by_category"]={c:{k:tally([r for r in panel if r["category"]==c],k) for k in ("strict","margin")} for c in bycat}
    rec={r["player_id"]:r for r in numbers if r["category"]=="rec"}
    compared=[]
    for original in w["C_originals"]:
        pid=original["sleeper_id"]; player=people[pid]; web=rec.get(pid)
        assert original["position"]==player["pos"] and original["player_id"]==player["gsis"]
        actual,state=outcome("rec",player,revision=revision)
        cr=dict(sleeper_id=pid,name=player["name"],gsis=original["player_id"],forecast_id=original["forecast_id"],
                forecast_value=original["expected_mean"],C_attribution=original["attribution"],prior_mixture=original["prior_mixture"],
                actual=actual,state=state,website=web and web["forecast_value"],website_base=web and web["exact_base"],
                line=web and web["line"],line_from=web and web["line_from"])
        if web and cr["line_from"] in ("dk","sleeper"):
            for k,m in (("strict",0),("margin",scoring.CATEGORIES["rec"]["lean"])):
                cr[k]=directions(cr["forecast_value"],cr["line"],m,actual,state)
                cr["website_"+k]=web[k]
        compared.append(cr)
    shared=[r for r in compared if r["website"] is not None]; matched_offers=[r for r in shared if "strict" in r]
    comparison=dict(product=binding["product"],C_native_originals=len(compared),website_reception_points=len(rec),
        C_eligible_roster=binding["coverage"],C_only=[r["sleeper_id"] for r in compared if r["website"] is None],
        website_only=sorted(set(rec)-{r["sleeper_id"] for r in compared}),overlaps=len(shared),
        C_all=numerical(compared),C_shared=numerical(shared),website_shared=numerical(shared,"website"),
        same_external_thresholds={k:tally(matched_offers,k) for k in ("strict","website_strict","margin","website_margin")},
        C_original_observed_utc=binding["source_observation_utc"],C_issued_utc=binding["issued_at"],
        C_original_read_back_utc=binding["producer_original_readback_utc"],C_expired_utc=binding["expires_at"],
        website_input_available_not_after=q["input_available_not_after"],website_persisted_not_after=q["persisted_not_after"],
        status=binding["qualification"],calibrated_probabilities=None,records=compared)
    # First snapshot is only valid while every selected game is explicitly scheduled.
    # Future statistical revisions go through the separate registered weekly grading route.
    pending={}
    for side,legs in ranked["picks"].items():
        pending[side]=[]
        for pick in legs:
            schedule=w["slate"][pick["game_id"]]
            assert schedule["state"]=="STATUS_SCHEDULED" and pick["game_id"]!=EVENT
            pending[side].append({k:pick[k] for k in ("rank","game_id","player_id","key","name","line","line_from","direction","adj","kickoff_utc")}|
                                 {"state":"NOT_FINAL","actual":None,"statistical_grade":None,"venue_settlement":"UNKNOWN"})
    assert [p['player_id'] for p in ranked["first_six_under"]]==[p["player_id"] for p in pending["under"][:6]]
    assert [len(pending[s]) for s in ("over","under")]==[12,12]
    lists=dict(origin=ranked["origin"],ranking_sha256=ranked["ranking_sha256"],picks=pending,
               first_six=pending["under"][:6],all_six_hit=None,ticket_state="PENDING_ALL_SIX",games_selected=len({r["game_id"] for picks in pending.values() for r in picks}))
    counts=dict(Counter(r["state"] for r in numbers))
    counts["native"]=dict(Counter(r["native_state"] for r in numbers))
    return {f"EVENT_GRADES_V{revision}.json":dict(origin=q["origin"],game_id=EVENT,season=2026,week=13,
        grade_revision=f"THU-STATISTICAL-20261205-v{revision}",venue_settlement="UNVERIFIED_ALL_ROWS",
        numerical_counts=counts,expected=145,available=108,unavailable=37,
        exact_chart_ppr="UNSUPPORTED_NO_ISSUED_ROWS",ordinary_and_strict=offer_panel,numerical_by_category=bycat,
        numerical_by_base=bybase,event_probability=event_summary(events),records=rows),
        f"C_SCIENTIFIC_ORIGINAL_V{revision}.json":comparison,"FULL_SLATE_PENDING_V1.json":lists}


if __name__=="__main__":
    if sys.argv[1:2]==["extract"] and len(sys.argv)==4:
        src,dest=map(Path,sys.argv[2:])
        dest.mkdir(exist_ok=False)
        witnesses=extract(src)
        write(dest/"OUTCOME_WITNESSES_V1.json",witnesses)
        for name,body in (calculate(witnesses,1)|calculate(witnesses,2)).items():
            write(dest/name,body)
    elif sys.argv[1:]==["verify"]:
        witnesses=read(HERE/"OUTCOME_WITNESSES_V1.json")
        documents=calculate(witnesses,1)|calculate(witnesses,2)
        for name,body in documents.items():
            if read(HERE/name)!=body:
                raise ValueError(f"Reproduced grades differ: {name}")
        print("PASS: 145 Website rows, 17 C originals, two ordered 12-leg lists and first six")
    else:
        raise SystemExit(__doc__)
