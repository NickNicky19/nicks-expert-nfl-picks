"""Independent Website statistical grading supplement. Inputs and case output stay owner-local."""
import csv
import gzip
import hashlib
import html
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import pyreadr

FIELDS = {"pass_att":"attempts","pass_cmp":"completions","pass_yd":"passing_yards","pass_td":"passing_tds",
          "pass_int":"passing_interceptions","rush_att":"carries","rush_yd":"rushing_yards",
          "rec":"receptions","rec_yd":"receiving_yards"}
CODES = {"pass_att":(14,15,16,19),"pass_cmp":(15,16),"pass_yd":(15,16),"pass_td":(16,),
         "pass_int":(19,),"rush_att":(10,11),"rush_yd":(10,11,12,13),"rec":(21,22),
         "rec_yd":(21,22,23,24),"targets":(115,)}
DNP = {
    ("401873046","11635"):("chargers-week9.html","active against the texans but did not play","mcconkey was active, but had back spasms before kickoff and didn't play"),
    ("401873058","8151"):("chiefs-week10.html","9 rb kenneth walker","ruling out kenneth walker on saturday"),
    ("401873090","9487"):("jaguars-week12.html","inactive sunday: wide receiver parker washington","without their top two playmakers, receiver parker washington"),
    ("401873091","8183"):("49ers-week12.html","qb brock purdy (ankle) and wr jordan watkins (groin) were ruled out","brock purdy out with an ankle injury")}


def sha(body):
    return hashlib.sha256(body).hexdigest()


def clean(text):
    return " ".join(html.unescape(re.sub("<[^>]*>"," ",text)).lower().split())


def team(value):
    return {"LAR":"LA","WSH":"WAS","JAC":"JAX"}.get(value,value)


def csv_rows(path):
    with (gzip.open(path,"rt") if path.suffix==".gz" else path.open()) as f:
        yield from csv.DictReader(f)


def bundle(path):
    with zipfile.ZipFile(path) as z:
        data=z.read(next(n for n in z.namelist() if n.endswith(".ndjson")))
        receipt=json.loads(z.read("product-receipt.json"))
        assert sha(data)==receipt["sha256"]
        rows=[json.loads(line) for line in data.splitlines()]
        assert len(rows)==receipt["rows"]
        return rows


def indexed(rows, key):
    result={}
    for row in rows:
        k=key(row)
        if k in result: raise ValueError("Duplicate identity")
        result[k]=row
    return result


def verify(root, version=2):
    if version not in (1,2): raise ValueError("Unknown historical revision")
    src=root/"sources"
    source_lock=json.loads((root/"source-reads.json").read_bytes())|json.loads((root/"football-sources.json").read_bytes())
    for name,b in source_lock.items():
        assert sha((src/name).read_bytes())==b["sha256"]
    grades=bundle(root/"corrected-grade-bindings-v1.zip")
    assert sha((root/"corrected-grade-bindings-v1.zip").read_bytes())=="3b4aee9ab068c3ece96a05f3803f10eaf4a495710ee0e06419a470ce6c37907e"
    bridge=indexed(bundle(root/"identity-bridge-v1.zip"),lambda r:(r["week"],r["espn_event"],r["sleeper_player"]))
    original=json.loads(gzip.decompress((root/"native/graded-cases.json.gz").read_bytes()))
    cases=indexed((r for r in original if r["tier"]=="ORIGINAL_INPUT" and r["lane"]=="COMMON"
                   and r["source"]=="literal_saved_provider_projection"),lambda r:(r["week"],r["g"],r["p"],r["k"]))
    assert len(cases)==len(grades)==8664
    refs=json.loads((root/"board-refs.json").read_bytes())
    players={}
    boards={}
    for w in range(6,13):
        b=(root/f"boards/board{w}.json").read_bytes()
        assert sha(b)==refs[f"board{w}"]["sha256"]
        boards[w]=hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
        for p in json.loads(b)["players"]: players[w,str(p["game_id"]),str(p["id"])]=p
    games=indexed((r for r in csv_rows(src/"games.csv") if r["season"]=="2026" and r["game_type"]=="REG" and r["espn"]),
                  lambda r:(int(r["week"]),r["espn"]))
    roster=list(csv_rows(src/"roster_2026.csv.gz"))
    by_espn, by_sleeper = defaultdict(set),defaultdict(set)
    sleeper_bios=json.loads((src/"sleeper-players.json").read_bytes())
    by_bio=defaultdict(set)
    by_gsis=defaultdict(list)
    for r in roster:
        if r["gsis_id"]:
            by_gsis[r["gsis_id"]].append(r)
            if r["rotowire_id"] and r["birth_date"]: by_bio[r["rotowire_id"],r["birth_date"]].add(r["gsis_id"])
            if r["espn_id"]: by_espn[r["espn_id"]].add(r["gsis_id"])
            if r["sleeper_id"]: by_sleeper[r["sleeper_id"]].add(r["gsis_id"])
    box=indexed((r for r in csv_rows(src/"stats_player_week_2026.csv.gz") if r["player_id"] and r["season_type"]=="REG"),
                lambda r:(r["game_id"],r["player_id"],team(r["team"]),team(r["opponent_team"])))
    snaps=defaultdict(list)
    for r in csv_rows(src/"snap_counts_2026.csv.gz"):
        snaps[r["game_id"],r["pfr_player_id"],team(r["team"]),team(r["opponent"])].append(r)
    plays={(r["game_id"],int(float(r["play_id"]))) for r in csv_rows(src/"play_by_play_2026.csv.gz")
           if r["season_type"]=="REG" and r["play_id"] and r["play_id"]!="NA"}
    credits=defaultdict(Counter)
    codes=defaultdict(list)
    for field,ids in CODES.items():
        for i in ids: codes[i].append(field)
    data=pyreadr.read_r(str(src/"play_stats_2026.rds"))[None]
    for cr in data[data.gsis_player_id.notna()].itertuples(index=False):
        if (cr.game_id,int(cr.play_id)) in plays:
            sums=credits[cr.game_id,cr.gsis_player_id,team(cr.team_abbr)]
            for field in codes[cr.stat_id]:
                sums[field]+=int(cr.yards) if field.endswith("_yd") else 1
    sources={}
    for f in src.glob("espn-box-*.json"):
        game=json.loads(f.read_bytes()); sources[game["header"]["id"]]=game
    def check(r):
        w,e,p,k=r["week"],r["espn_event"],r["sleeper_player"],r["category"]
        g,gid,own,opp=games.get((w,e)),r["gsis_id"],team(r["team"]),team(r["opponent"])
        player=players[w,e,p]
        prior=cases[w,e,p,k]
        assert prior["actual"]==r["registered_grade"] and (prior["participation"]=="dnp")== (r["original_grade_state"]=="dnp")
        assert r["board_git_blob"]==boards[w] and refs[f"board{w}"]["revision"]==r["forecast_revision"]
        assert team(prior["team"])==own and team(prior["opp"])==opp and prior["pos"]==r["position"]
        if r["original_grade_state"]!="unknown" or r["grade_state"]=="unknown": return "ORIGINAL",None
        if not g or (not g["home_score"] or not g["away_score"]) or {team(g["home_team"]),team(g["away_team"])}!={own,opp} or g["game_id"]!=r["nflverse_game"]:
            return "WITHHOLD_FINAL_EVENT",None
        j=bridge.get((w,e,p))
        if not j or any(j[x]!=r[x] for x in ("team","opponent","position","gsis_id","nflverse_game")): return "WITHHOLD_BRIDGE",None
        native_id=by_sleeper.get(p,set())
        alias=by_espn.get(str(player.get("espn_id")),set())
        bio=sleeper_bios.get(p,{})
        linked=by_bio.get((str(bio.get("rotowire_id")), bio.get("birth_date")),set())
        if not gid or not (native_id=={gid} or (version==2 and not native_id and linked=={gid} and not alias-{gid}) or (not native_id and alias=={gid})):
            return "WITHHOLD_PLAYER_ID",None
        if r["source_conflict"]: return "WITHHOLD_SOURCE_CONFLICT",None
        pf={rr["pfr_id"] for rr in by_gsis[gid] if rr["pfr_id"]}
        sr=snaps[g["game_id"],next(iter(pf)) if len(pf)==1 else None,own,opp]
        stats=box.get((g["game_id"],gid,own,opp))
        cr=credits.get((g["game_id"],gid,own))
        case=dict(game=g["game_id"],gsis=gid,team=own,opponent=opp,position=player["pos"],board_git_blob=boards[w],
                  box_fields=[FIELDS[x] for x in (("rush_yd","rec_yd") if k=="rush_rec_yd" else (k,))],
                  identity_method="roster_sleeper" if native_id=={gid} else ("rotowire_id_and_dob" if linked=={gid} else "board_espn_id"),
                  pfr=next(iter(pf)) if len(pf)==1 else None,source_index="SOURCE_WITNESSES.json")
        if version==1: case.pop("identity_method")
        esp=sources.get(e)
        if r["grade_state"]=="dnp":
            name,article,recap=DNP[e,p]
            if (esp["header"]["competitions"][0]["status"]["type"]["state"]=="post"
                and {team(v["team"]["abbreviation"]) for v in esp["header"]["competitions"][0]["competitors"]}=={own,opp}
                and article in clean((src/name).read_text()) and recap in clean(esp["article"]["story"])
                and not any(float(s[f] or 0)>0 for s in sr for f in ("offense_snaps","st_snaps","defense_snaps"))
                and not any(cr.values() if cr else []) and not any(float(stats[f] or 0)>0 for f in FIELDS.values() if stats)):
                return "ADMIT_STATISTICAL_DNP",dict(case,official=name,recap=f"espn-box-{e}.json")
            return "WITHHOLD_DNP_CONFLICT",None
        if stats is None or cr is None: return "WITHHOLD_BOX_OR_CREDIT",None
        components=("rush_yd","rec_yd") if k=="rush_rec_yd" else (k,)
        if any(stats[FIELDS[x]] in ("","NA") or float(stats[FIELDS[x]])!=cr[x] for x in components):
            return "WITHHOLD_COMPONENT_DISAGREEMENT",None
        if sum(cr[x] for x in components)!=r["revised_grade"]: return "WITHHOLD_VALUE_DISAGREEMENT",None
        evidence=dict(case,credits={x:cr[x] for x in components},off_snaps=sr[0]["offense_snaps"] if len(sr)==1 else None)
        if len(sr)==1 and float(sr[0]["offense_snaps"])>0: return "ADMIT_OFFENSIVE_SNAPS",evidence
        if len(sr)==1 and float(sr[0]["offense_snaps"])==0 and any(float(sr[0][x])>0 for x in ("defense_snaps","st_snaps")):
            return "ADMIT_GAME_APPEARANCE_NONOFFENSE",evidence
        if esp and esp["header"]["competitions"][0]["status"]["type"]["state"]=="post":
            for group in esp["boxscore"]["players"]:
                if team(group["team"]["abbreviation"])!=own: continue
                for s in group["statistics"]:
                    for a in s["athletes"]:
                        if by_espn.get(str(a["athlete"]["id"]))!={gid}: continue
                        d=dict(zip(s["keys"],a["stats"]))
                        for field,code in (("receivingTargets","targets"),("receptions","rec"),("rushingAttempts","rush_att")):
                            if field in d and d[field].isdigit() and int(d[field])==cr[code]>0:
                                return "ADMIT_NAMED_OFFENSIVE_PLAY",dict(evidence,final=f"espn-box-{e}.json",positive_field=field)
        return "WITHHOLD_PARTICIPATION",None
    result=[]
    for r in grades:
        status,proof=check(r)
        result.append(dict(week=r["week"],event=r["espn_event"],player=r["sleeper_player"],category=r["category"],
                           original=r["registered_grade"],original_state=r["original_grade_state"],lab_value=r["revised_grade"],
                           lab_state=r["grade_state"],website_status=status,proof=proof,venue="UNKNOWN",feature_admitted=False))
    assert len(indexed(result,lambda r:(r["week"],r["event"],r["player"],r["category"])))==8664
    output=root/f"website-grade-overlay-v{version}.zip"
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as z:
        for name,obj in [("adjudications.json",result),("SOURCE_WITNESSES.json",source_lock)]:
            info=zipfile.ZipInfo(name);info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,json.dumps(obj,sort_keys=True,separators=(",",":")))
    with zipfile.ZipFile(output) as z: assert json.loads(z.read("adjudications.json"))==result
    print(dict(Counter(r["website_status"] for r in result)),sha(output.read_bytes()))


if __name__=="__main__":
    verify(Path(sys.argv[1]),int(sys.argv[2]) if len(sys.argv)>2 else 2)
