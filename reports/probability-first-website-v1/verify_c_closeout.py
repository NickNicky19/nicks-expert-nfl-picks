"""Check C's consumed reference masks/lists and B-output results against Website receipts."""
import argparse
import gzip
import json
import math
from pathlib import Path

from verify_bindings import B_METHODS, digest, native

REVIEW = Path(__file__).resolve().parent
C_HEAD = "ca000fdbb69e9bc2b8480c396b0c92b7d5030848"
HASHES = {
    "fixture.json.gz": "5163e8e61f5d4039959fad7b32c26f6097eea1279be90278538d8a5e260cc73b",
    "ordered-lists.json.gz": "7c312fc79d5b064dfd37ad90201b50061c696f4fbf5b26cca547dc42c8a9fb97",
    "list-grades.json.gz": "9a356f285959dd062279dea6481aeb1ec1a2396ffdf339501c18138811804371",
    "H2-saved-comparisons.json.gz": "db3cf5cbdc0048c5f57e1d2cd9bb42f45899a77b807410b5be80ac226de8dfb5",
}


def verify(directory):
    bodies = {}
    for name, expected in HASHES.items():
        raw = (directory / name).read_bytes()
        assert digest(raw) == expected
        bodies[name] = json.loads(gzip.decompress(raw))
    with gzip.open(REVIEW / "H1_WEBSITE_REFERENCE.json.gz") as stream:
        boards = [b for b in json.load(stream) if 9 <= b["week"] <= 12]
    fixture = bodies["fixture.json.gz"]
    offers = [(b["week"], o) for b in boards for o in b["offers"]]
    points = [r for r in native("points.json.gz") if r["lane"] == "COMMON" and r["tier"] == "ORIGINAL_INPUT"
              and 9 <= r["week"] <= 12 and r["book"] in ("sleeper", "dk")]
    assert len(points) == len(offers) == len(fixture["eligibility"]) == 2303
    for idx, ((week, offer), point) in enumerate(zip(offers, points)):
        assert (week, offer["game"], offer["player"], offer["category"], offer["line"], offer["book"]) == (
            point["week"], point["g"], point["p"], point["k"], point["line"], point["book"])
        masks = offer["reference_by_strength"]
        expected = fixture["eligibility"][str(idx)]
        assert expected["arms"] == {s: r["static_and_point_ratio_eligible"] for s, r in masks.items()}
        assert expected["webside"] == masks["1"]["gap_side"]
    lists = {(r["week"], r["side"]): r["ids"] for r in bodies["ordered-lists.json.gz"] if r["method"] == "website"}
    assert len(lists) == 8
    for board in boards:
        origin = fixture["origins"][str(board["week"])]
        assert (origin["source"], origin["origin"], origin["decision_at"]) == (
            board["source"], board["origin"], board["decision_at"])
        for side, saved in board["ordered"].items():
            ids = lists[board["week"], side]
            assert len(ids) == len(saved) == 12
            for ordinal, pick in zip(ids, saved):
                week, offer = offers[ordinal]
                assert (week, offer["game"], offer["player"], offer["category"], offer["line"], offer["book"]) == (
                    board["week"], pick["game_id"], pick["player_id"], pick["key"], pick["line"], pick["line_from"])
    originals = {(r["week"], r["side"]): r for r in native("graded-lists.json.gz") if r["arm"] == "1"
                 and r["lane"] == "COMMON" and r["tier"] == "ORIGINAL_INPUT" and 9 <= r["week"] <= 12}
    checked_lists = set()
    for result in bodies["list-grades.json.gz"]:
        if result["method"] != "website":
            continue
        key = (result["week"], result["side"])
        assert key not in checked_lists and lists[key] == result["ids"]
        checked_lists.add(key)
        original = originals[key]
        # C uses 'void' here for statistical DNP. No bookmaker settlement was authenticated.
        labels = {"hit": "hit", "miss": "miss", "unresolved": "unknown", "dnp": "void", "push": "push"}
        assert [labels[r["result"]] for r in original["picks"]] == result["settlements"]
        ticket = original.get("first_six")
        assert (ticket["result"] if ticket else None) == result["first_six"]
    assert checked_lists == set(lists)
    website_review = json.loads((REVIEW / "B_H2_REVIEW.json").read_text())
    h2 = bodies["H2-saved-comparisons.json.gz"]["saved_H2"]
    checked = 0
    for method in B_METHODS:
        panels = website_review["frozen_nominees"][method]["panels"]
        for week, measured in panels.items():
            matches = [r for r in h2 if r["method"] == f"B::{method}::PRIMARY" and str(r["week"]).upper() == week]
            assert len(matches) == 1
            record = matches[0]
            assert record["three_state_n"] == measured["known"]
            for key, value in (("three_state_Brier", "brier"), ("three_state_log_loss", "raw_log_loss")):
                assert math.isclose(record[key], measured[value], rel_tol=0, abs_tol=1e-12)
            scope = record["conditional_decisive"]
            assert scope["available"] == measured["offers"] and scope["unknown"] == measured["unknown"]
            for side in ("over", "under"):
                tally = measured["grades"][side]
                for theirs, ours in (("wins", "hit"), ("losses", "miss"), ("unknown", "unresolved")):
                    assert scope[side][theirs] == tally.get(ours, 0)
            checked += 1
    assert checked == 14
    return dict(website_check="PASS_IN_RECORDED_SCOPE", c_commit=C_HEAD, c_body_sha256=HASHES,
                exact_H1_eval_offers=2303, three_strength_eligibility_comparisons=6909,
                reference_side_week_lists=8, ordered_reference_slots=96, reference_statistical_grades=96, first_six_memberships_and_tickets=4,
                independent_B_H2_products=2, checked_B_H2_week_and_total_panels=checked,
                excluded="C estimation, calibration, uncertainty and challenger lists remain under B's review route.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Verification requires ordinary Python with assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    result = verify(args.input)
    with args.receipt.open("x") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
