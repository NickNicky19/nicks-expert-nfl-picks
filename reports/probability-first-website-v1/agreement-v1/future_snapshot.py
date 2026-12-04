"""Prepare a W14–18 shadow body from the owned reference. Publishing and server proof are separate."""
import argparse
from pathlib import Path

from selection import SIDES, key, snapshot
import weekly_comparison_v1 as weekly


def prepare(root, week, destination):
    if not 14 <= week <= 18:
        raise ValueError("Outside registered agreement origins")
    prefix=f"output/data/weekly-comparison-v1/2026/w{week:02d}/"
    packet, raw=weekly.read(root,prefix+"REFERENCE.json")
    cfg,cfg_hash=weekly.registration(root)
    if (packet["registration_sha256"]!=cfg_hash or packet["owner"]!="Website"
        or packet["week"]!=week or packet["season"]!=2026 or packet["lane"]!="PENDING_PRIMARY_SERVER_PROOF"):
        raise ValueError("Missing compatible original reference")
    board,body=weekly.read(root,packet["board"]["path"])
    doc,ranking_body=weekly.read(root,packet["ranking"]["path"])
    if (weekly.sha(body)!=packet["board"]["sha256"] or weekly.sha(ranking_body)!=packet["ranking"]["sha256"]
        or doc["display_board_sha256"]!=weekly.sha(body) or doc["picks"]!=packet["selection"]):
        raise ValueError("Reference board or ranking binding differs")
    origin=weekly.origin_for(board,cfg)
    now=weekly.live_now()
    if (origin!=packet["origin"] or not weekly.instant(origin["preparation_start_utc"])<=weekly.instant(packet["input_available_not_after"])
        <=weekly.instant(origin["input_cutoff_utc"]) or not weekly.instant(packet["comparison_packet_issued_at"])<=now<=weekly.instant(origin["issuance_deadline_utc"])):
        raise ValueError("Outside original input or issue window")
    expected={s:[(key(v),v["adj"],v["score"]) for v in doc["picks"][s]] for s in SIDES}
    lists=snapshot(board,origin,None,{"R0":expected,"1":expected},weekly.stamp(now))
    finished=weekly.live_now()
    if finished>weekly.instant(origin["issuance_deadline_utc"]):
        raise ValueError("Missed issue deadline")
    out=dict(id="WEBSITE-STRENGTH-AGREEMENT-RANK-20261203-v1",state="PREPARED_SHADOW_REQUIRES_OWN_SERVER_PROOF",
             origin=origin,reference_sha256=weekly.sha(raw),board_sha256=weekly.sha(body),ranking_sha256=weekly.sha(ranking_body),
             original_query_clock=packet["input_available_not_after"],prepared_at=weekly.stamp(finished),lists=lists)
    with destination.open("xb") as f: f.write(weekly.canonical(out))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("repository",type=Path);p.add_argument("week",type=int);p.add_argument("fresh_destination",type=Path)
    args=p.parse_args()
    prepare(args.repository,args.week,args.fresh_destination)
