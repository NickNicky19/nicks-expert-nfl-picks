"""Offline Website verification. B may independently inspect or run this entry point."""
import argparse
from collections import Counter
from datetime import timedelta
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile
from context_evidence import build_sidecar, clock, weather
from evaluate import evaluate
from replay import freeze
from opportunity import candidate

ROOT=Path(__file__).resolve().parents[2]
REPORT=ROOT/"reports/context-opportunity-shadow-v1"
PIN="6894e30222fd6523c31a4bcc726deadd91375fb3"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def verify_files(directory,manifest):
    for name,h in manifest.items():
        if sha((directory/name).read_bytes())!=h:
            raise ValueError("Readback mismatch "+name)


def verify_capture():
    cap=REPORT/"w13-capture"
    receipt=json.loads((cap/"RECEIPT.json").read_bytes())
    verify_files(cap,receipt["files"])
    ctx=json.loads(gzip.decompress((cap/"context.json.gz").read_bytes()))
    packet=json.loads((cap/"qb-shadow.json").read_bytes())
    board=subprocess.check_output(["git","show",PIN+":output/data/week.json"],cwd=ROOT)
    assert sha(board)==packet["source"]["board_sha256"]
    _,rows=candidate(json.loads(board))
    assert rows==packet["points"]
    assert all(clock(packet["issued_at"])<clock(g["kickoff"]) for g in json.loads(board)["games"])
    indexed={}
    for src in ctx["source_receipts"]:
        if "body" in src:
            b=(cap/src["body"]).read_bytes()
            assert len(b)==src["bytes"] and sha(b)==src["sha256"]
            indexed[src["sha256"]]=(dict(src,status="ELIGIBLE",available_not_after=src["captured_at"]),b)
    for record in ctx["events"]:
        if "weather" not in record:
            continue
        event=record["event"]
        coords=record["coordinates"]
        assert coords["venue_id"]==event["venue_id"] and coords["name"]==event["venue_name"]
        old=record["weather"]
        sources={"points":indexed[old["points_source_sha256"]],"hourly":indexed[old["hourly_source_sha256"]]}
        spec=dict(points_source_id="points",hourly_source_id="hourly",max_forecast_age_seconds=21600,
                  valid_until_utc=(clock(event["kickoff_utc"])+timedelta(hours=4)).isoformat())
        if old["grid"]:
            hashes={v["source_sha256"] for v in old["grid"].values()}
            assert len(hashes)==1
            sources["grid"]=indexed[hashes.pop()]
            spec["grid_source_id"]="grid"
        fields=dict(event,latitude=round(coords["lat"],4),longitude=round(coords["lon"],4))
        assert weather(fields,spec,sources,record["weather_cutoff"])==old
    companions=REPORT/"w13-companions"
    verify_files(companions,json.loads((companions/"RECEIPT.json").read_bytes())["files"])
    return dict(context_events=len(ctx["events"]),weather=dict(Counter(v["weather_state"] for v in ctx["events"])),
                query_states=dict(Counter(r["state"] for r in rows)))


def main(dest,full):
    dest.mkdir(parents=True,exist_ok=False)
    bundle=REPORT/"evidence/nfl_matchup_context_package_20261202.zip"
    package=dest/"nfl_matchup_context_20261202"
    with ZipFile(bundle) as z:
        manifest=json.loads(z.read("nfl_matchup_context_20261202/DELIVERY_MANIFEST.json"))
        for item in manifest["files"]:
            raw=z.read("nfl_matchup_context_20261202/"+item["path"])
            assert sha(raw)==item["sha256"] and len(raw)==item["bytes"]
        z.extractall(dest)
    for sample in ("dart_appearance","metlife_context"):
        q=json.loads((package/"samples"/(sample+"_request.json")).read_bytes())
        sidecar=build_sidecar(q,package,repo=ROOT)
        assert sidecar["numerical_features"]=={} and sidecar["numerical_forecast"] is None
    print(json.dumps(verify_capture(),sort_keys=True))
    for directory,filename in (("frozen","FREEZE.json"),("grades","GRADES.json")):
        path=REPORT/directory
        verify_files(path,json.loads((path/filename).read_bytes())["files"])
    if full:
        subprocess.run([sys.executable,str(Path(__file__).with_name("factor_audit_v2.py")),"--ref",PIN,"--repo",str(ROOT),"--out",str(dest/"factor")],check=True)
        identity=json.loads((REPORT/"evidence/factor-identity-scope.json").read_bytes())
        verify_files(dest/"factor",identity["same_scientific_body_hashes"])
        assert json.loads((dest/"factor/factor_audit_summary.json").read_bytes())["mismatches"]==0
        freeze(dest/"frozen")
        evaluate(dest/"frozen",dest/"grades")
        for d in ("frozen","grades"):
            for path in (REPORT/d).iterdir():
                assert path.read_bytes()==(dest/d/path.name).read_bytes(), f"Replay mismatch: {d}/{path.name}"
    print("PASS")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fresh_directory",type=Path)
    parser.add_argument("--full",action="store_true")
    args=parser.parse_args()
    main(args.fresh_directory,args.full)
