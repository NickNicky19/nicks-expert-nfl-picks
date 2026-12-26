"""Derive event relationships and pre-slate ranked companions from the actual saved packet."""
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
from opportunity import candidate, study
from replay import git_bytes, rank, save
from context_evidence import digest

OL = {"LT","RT","T","C","G","LG","RG","OT","OG","OL"}
DEF = {"DE","DT","NT","DL","LB","ILB","OLB","CB","DB","S","FS","SS","EDGE"}


def companions(capture_dir, dest):
    dest.mkdir(parents=True,exist_ok=False)
    input_receipt=json.loads((capture_dir/"RECEIPT.json").read_bytes())
    for name,sha in input_receipt["files"].items():
        if digest((capture_dir/name).read_bytes())!=sha:
            raise ValueError("Capture hash mismatch")
    context=json.loads(gzip.decompress((capture_dir/"context.json.gz").read_bytes()))
    packet=json.loads((capture_dir/"qb-shadow.json").read_bytes())
    bound=packet["source"]
    raw=git_bytes(bound["board_ref"],bound["board_path"])
    if digest(raw)!=bound["board_sha256"]:
        raise ValueError("Board hash mismatch")
    board=json.loads(raw)
    current=datetime.now(timezone.utc)
    verified={e["game_id"]:e["event"] for e in context["events"] if e["event_state"]=="QUALIFIED_EVENT_FIELDS"}
    people={(p["game_id"],p["id"]):p for p in board["players"]}
    relations=[]
    for target in board["players"]:
        if target["pos"]!="QB" or target["game_id"] not in verified:
            continue
        game=verified[target["game_id"]]
        teams={game["home_team"],game["away_team"]}
        if {target["team"],target["opp"]}!=teams:
            continue
        facts=[]
        for i,r in enumerate(context["restrictions"]):
            if r["game_id"]!=target["game_id"]:
                continue
            p=people.get((r["game_id"],r["player_id"]))
            if not p or p["pos"]!=r["position"] or p["team"]!=r["team"] or {p["team"],p["opp"]}!=teams:
                continue
            relation=None
            if r["team"]==target["team"]:
                if r["player_id"]==target["id"]:
                    relation="own_player"
                elif r["position"]=="QB":
                    relation="teammate_quarterback"
                elif r["position"] in OL:
                    relation="offensive_line"
                else:
                    relation="teammate"
            elif r["position"] in DEF:
                relation="opposing_defender"
            if relation:
                facts.append(dict(relation=relation,restriction_index=i,injured_player=r["player_id"]))
        relations.append(dict(game_id=target["game_id"],target=target["id"],facts=facts,
            availability_change="UNKNOWN_WITHOUT_COMPARABLE_PRIOR_STATUS",restriction_effect="UNKNOWN",
            empty_relation_semantics="No supported report on this board; absences do not establish fitness"))
    name="relations.json.gz"
    files={name:save(dest/name,dict(context_sha256=input_receipt["files"]["context.json.gz"],relations=relations))}
    block=None
    if packet["points"] and all(g["state"]=="pre" and current<study.clock(g["kickoff"]) for g in board["games"]):
        variant,rows=candidate(board)
        if rows!=packet["points"]:
            block="INCOMPLETE_PACKET_OR_POINT_MISMATCH"
        else:
            sides={}
            stamp=current.isoformat()
            for arm,b in (("O0",board),("O1",variant)):
                picks,_=rank(b,bound["board_ref"],stamp,stamp,None)
                sides[arm]=dict(picks=picks,first_six_under=picks["under"][:6],ticket="FROZEN_SIX" if len(picks["under"])>=6 else "NO_TICKET")
            files["selections.json.gz"]=save(dest/"selections.json.gz",dict(issued_at=stamp,scope=packet["track"],
                point_issue=packet["issued_at"],point_packet_sha256=input_receipt["files"]["qb-shadow.json"],
                status="SEPARATELY_CLOCKED_PRE_SLATE_SHADOW",all_other_categories="REFERENCE",arms=sides))
    else:
        block="NO_QUALIFIED_FULL_PRE_SLATE_PACKET"
    save(dest/"RECEIPT.json",dict(files=files,ranking_gap=block,observed_at=datetime.now(timezone.utc).isoformat(),
        attribution=dict(Counter(r["state"] for r in packet["points"])),available_points=sum(r["point"] is not None for r in packet["points"])))


if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("capture",type=Path)
    ap.add_argument("out",type=Path)
    args=ap.parse_args()
    companions(args.capture,args.out)

    # Optional post-deployment companion. Failure must not discard other captures.
    import os
    import subprocess
    import sys
    if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_TEMP"):
        try:
            subprocess.run([sys.executable, str(Path(__file__).with_name("rec_under_capture.py")),
                            str(args.out)], check=True, timeout=12)
        except (OSError, subprocess.SubprocessError) as exc:
            print("Reception SHADOW unavailable", type(exc).__name__, file=sys.stderr)
        # Allow the older captures to finish first. Leave time to package them
        # even if this optional child fails. Stage outside the uploaded tree.
        import tempfile
        try:
            c = json.loads((args.capture / "RECEIPT.json").read_bytes())
            elapsed = c["wall"] + (datetime.now(timezone.utc) -
                                      datetime.fromisoformat(c["materialized_at"])).total_seconds()
            if 0 <= elapsed < 118:
                with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as staging:
                    subprocess.run([sys.executable, str(Path(__file__).with_name("reception_history.py")),
                                    staging], check=True, timeout=35)
                    for file in Path(staging).glob("REC-HISTORY-*.json"):
                        if digest(file.read_bytes()) != file.stem[len("REC-HISTORY-"):]:
                            raise ValueError("Reception history hash mismatch")
                        os.link(file, args.out / file.name)
            else:
                print("Reception history SHADOW skipped for time", file=sys.stderr)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            print("Reception history SHADOW unavailable", type(exc).__name__, file=sys.stderr)
