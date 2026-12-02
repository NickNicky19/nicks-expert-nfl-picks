"""Retained common snapshots and supported sequential prefixes, with independent arm histories."""
import argparse
from collections import defaultdict
from pathlib import Path
import gzip
import hashlib
import json
import subprocess
from opportunity import candidate, study
import weekly_adaptive_overlay as overlay
import weekly_selected_rankings as rankings

ARCHIVE = "13a63adf9630b4d0f4b83bdcbfcb061771a87861"
DIRECTORY = "reports/matchup-strength-2026-w1-w12-v1/native"


def git_bytes(ref, path):
    return subprocess.check_output(["git", "show", f"{ref}:{path}"])


def archive(name):
    raw = git_bytes(ARCHIVE, f"{DIRECTORY}/{name}")
    return json.loads(gzip.decompress(raw) if name.endswith(".gz") else raw)


def save(path, data):
    raw = study.canonical(data)
    if path.suffix == ".gz":
        raw = gzip.compress(raw, mtime=0)
    with path.open("xb") as f:
        f.write(raw)
    assert path.read_bytes() == raw
    return hashlib.sha256(raw).hexdigest()


def bet(p):
    return tuple(p[k] for k in ("game_id","player_id","key","line_from","line","direction"))


def rank(board, ref, now, published, previous):
    old, receipt, old_players = previous or (None, None, {})
    started = {g["id"] for g in board["games"] if g["state"] != "pre" or study.clock(g["kickoff"]) <= study.clock(now)}
    if started and old is None:
        raise ValueError("Missing started slots")
    frozen = {pid:p for pid,p in old_players.items() if p["game_id"] in started}
    if not frozen.keys() <= {p["id"] for p in board["players"]}:
        raise ValueError("Missing previously started player")
    board = dict(board, players=[frozen.get(p["id"],p) for p in board["players"]])
    bh = overlay.digest(board)
    doc = overlay.prepare_overlay(board,bh,[],{},website_source_sha=ref,prepared_at=now)
    ranking = rankings.prepare(board,bh,doc,overlay.digest(doc),now=now,website_source_sha=ref,previous=old,previous_receipt=receipt)
    return ranking["picks"], (ranking, {"sha256":overlay.digest(ranking),"published_at":published}, {p["id"]:p for p in board["players"]})


def freeze(dest):
    dest.mkdir(parents=True, exist_ok=False)
    snapshots = [x for x in archive("boards.json") if x["lane"] == "COMMON" and x["tier"] == "ORIGINAL_INPUT"]
    controls = {(r["origin"], r["side"]):r["picks"] for r in archive("lists.json.gz") if r["arm"]=="1"}
    cases, lists, sequential = [], [], []
    for s in snapshots:
        src = s["source"]
        raw = git_bytes(src["revision"],src["path"])
        assert hashlib.sha256(raw).hexdigest() == src["sha256"]
        board = json.loads(raw)
        variant, rows = candidate(board)
        cases.extend(dict(r, origin=s["origin"]) for r in rows)
        batch = dict(week=s["week"],origin=s["origin"],ref=src["revision"],decision_at=s["decision_at"],picks={})
        for arm, b in (("O0",board),("O1",variant)):
            picks,_ = rank(b,src["revision"],s["decision_at"],s["decision_at"],None)
            if arm=="O0":
                for side in ("over","under"):
                    assert list(map(bet,picks[side]))==list(map(bet,controls[s["origin"],side]))
            batch["picks"][arm]=picks
        lists.append(batch)
    previous = {}
    for batch in archive("sequential-freeze.json.gz")["batches"]:
        ref, w, now = batch["ref"],batch["week"],batch["decision_at"]
        board = json.loads(git_bytes(ref,"output/data/week.json"))
        variant,_ = candidate(board)
        record = {k:batch[k] for k in ("week","ref","decision_at","published_at","observed_ranking")}
        record["picks"]={}
        for arm,b in (("O0",board),("O1",variant)):
            picks,previous[w,arm] = rank(b,ref,now,batch["published_at"],previous.get((w,arm)))
            if arm=="O0":
                for side in ("over","under"):
                    assert list(map(bet,picks[side]))==list(map(bet,batch["picks"]["1"][side]))
            record["picks"][arm]=picks
        sequential.append(record)
    files = {name:save(dest/name,data) for name,data in (("points.json.gz",cases),("lists.json.gz",lists),("prefixes.json.gz",sequential))}
    save(dest/"FREEZE.json",dict(files=files,archive=ARCHIVE,boards=snapshots))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    freeze(parser.parse_args().output)
