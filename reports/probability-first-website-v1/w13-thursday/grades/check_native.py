"""Validate both grades against each other and the preexisting native grader."""
import json
import math
from pathlib import Path
import sys

from grade_originals import DATA, HERE, EVENT, read, extract, calculate, sha

sys.path.insert(0,str(HERE.parents[3]/"tools"))
import weekly_comparison_v1 as weekly


def check(sources):
    evidence=extract(sources)
    assert read(HERE/"OUTCOME_WITNESSES_V1.json")==evidence
    for version in (1,2):
        for file,body in calculate(evidence,version).items():
            assert body==read(HERE/file),file
    board=read(sources/"board")
    query=read(DATA/"EVENT_QUERY_V1.json")
    selection=read(DATA/"ORDERED_ORIGINAL_V1.json")
    rows=[dict(zip(query["row_columns"],v),game_id=EVENT) for v in query["rows"]]
    packet=dict(season=2026,week=13,board={"canonical_sha256":weekly.digest(board)},
        selection=selection["picks"],rows=rows,
        first_six=dict(state="FROZEN_PREGAME_TICKET",policy_id="frozen-ordered-under-prefix",legs=selection["first_six_under"]))
    native=weekly.grade_reference(packet,board,read(sources/"stats"),{EVENT})
    v1=read(HERE/"EVENT_GRADES_V1.json")
    v2=read(HERE/"EVENT_GRADES_V2.json")
    for earlier,later in zip(v1["records"],v2["records"],strict=True):
        assert earlier["player_id"]==later["player_id"] and earlier["category"]==later["category"]
        assert earlier["actual"] is None or earlier["actual"]==later["actual"]
        assert earlier["state"]!="DNP" or later["state"]=="DNP"
    for cat,panel in native["numerical"].items():
        cases=[r for r in v2["records"] if r["category"]==cat and r["native_actual"] is not None]
        assert panel["decided"]==len(cases)
        assert math.isclose(panel["mae"],sum(abs(r["forecast_value"]-r["native_actual"]) for r in cases)/len(cases))
    td=native["event_probability"]["anytime_td"]
    original_td=[r for r in v2["records"] if r["category"]=="anytime_td" and r["available"] and r["native_actual"] is not None]
    assert td["decided"]==len(original_td)
    assert sum(p["decided"] for p in native["numerical"].values())==v1["numerical_counts"]["native"]["KNOWN"]
    assert sum(r["available"] and r["state"]=="DNP" for r in v2["records"])==16
    assert len(v2["records"])==145 and sum(r["available"] for r in v2["records"])==108
    assert native["selection_coverage"]["over"]["not_final_or_ungraded"]==12
    assert native["selection_coverage"]["under"]["not_final_or_ungraded"]==12
    return {"native_grader_version":native["grading_version"],"native_points_known":v1["numerical_counts"]["native"]["KNOWN"],
            "native_event_probabilities_known":td["decided"],"full_member_extraction_readback":"PASS",
            "v1_and_v2_frozen_forecast_and_grade_conservation":"PASS","native_MAE_by_category":"PASS"}


if __name__=="__main__":
    print(json.dumps(check(Path(sys.argv[1])),sort_keys=True))
