"""Reapply the two reviewed grade deltas to the immutable v2 overlay in memory."""

import argparse
import hashlib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def identity(row):
    return row["week"], row["event"], row["player"], row["category"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def build(previous, delta_bytes, receipt):
    require(digest(previous) == receipt["parent_outcome_revision"], "Wrong v2 overlay")
    require(digest(delta_bytes) == receipt["private_delta_sha256"], "Wrong component delta")
    delta = json.loads(delta_bytes)
    require(delta["predecessor_sha256"] == digest(previous), "Delta parent mismatch")
    with zipfile.ZipFile(io.BytesIO(previous)) as old:
        rows = json.loads(old.read("adjudications.json"))
        original_witnesses = old.read("SOURCE_WITNESSES.json")
    by_key = {identity(row): row for row in rows}
    require(len(by_key) == len(rows) == 8664, "Original case identity mismatch")

    source_keys = {identity(patch) for patch in delta["case_deltas"]}
    require(len(source_keys) == len(delta["case_deltas"]) == 2, "Expected two distinct deltas")
    for patch in delta["case_deltas"]:
        key = identity(patch)
        old = by_key[key]
        require(key[0] == 6 and key[-1] == "rush_rec_yd", "Wrong week or statistic")
        require(old == patch["v2"] and old["website_status"] == "WITHHOLD_SOURCE_CONFLICT",
                "Superseded case mismatch")
        require(patch["feature_admitted"] is False and patch["venue_settlement"] == "unknown",
                "Unsupported feature or settlement change")
        rec = by_key[key[:3] + ("rec_yd",)]
        rush = by_key[key[:3] + ("rush_yd",)]
        require(rec == patch["v2_receiving_component"] and rush == patch["original_rushing_component"],
                "Original component witness mismatch")
        actuals = patch["literal_weekly_fields"]
        sn = patch["pfr_offensive_snaps"]
        require(rec["proof"]["credits"]["rec_yd"] == rec["lab_value"] == int(actuals["receiving_yards"]) == 0,
                "Verified receiving component mismatch")
        require(int(rec["proof"]["off_snaps"]) == sn > 0, "Appearance mismatch")
        for field, stat, espn_key in (("rush_att", "carries", "rushingAttempts"),
                                      ("rush_yd", "rushing_yards", "rushingYards")):
            target = int(actuals[stat])
            primary = patch["workbooks"]["primary"][field]
            secondary = patch["workbooks"]["secondary"][field]
            require(primary["actual"] is None and secondary["actual"] == target, "Assertion mismatch")
            for source in (primary, secondary):
                require(source["weekly_revision"] == delta["weekly_native_blob"], "Week revision mismatch")
                require((source["Team"], source["Opponent"]) == (patch["team"], patch["opponent"]),
                        "Historical membership mismatch")
            require(target == patch["native_stat_present"][field] == int(patch["espn_final_rushing"][espn_key]),
                    "Rush witnesses disagree")
        result = int(actuals["rushing_yards"]) + int(actuals["receiving_yards"])
        require(result == patch["new_value"] == patch["qualified_lab_binding"]["revised_grade"],
                "Combined value mismatch")
        by_key[key] = {
            **old, "website_status": patch["status"],
            "proof": {"evidence_member": "W6_COMPONENT_DELTAS.json", "components": {
                "rush_yd": int(actuals["rushing_yards"]), "rec_yd": int(actuals["receiving_yards"])},
                "off_snaps": sn, "game": patch["nflverse_game"], "gsis": patch["gsis"]},
        }

    counts = Counter()
    new_rows = [by_key[identity(row)] for row in rows]
    for row in new_rows:
        admitted = row["website_status"].startswith("ADMIT")
        actual = row["lab_value"] if admitted else row["original"]
        dnp = row["website_status"] == "ADMIT_STATISTICAL_DNP" or row["original_state"] == "dnp"
        counts["dnp" if dnp else "unknown" if actual is None else "numeric"] += 1
    require(dict(counts) == receipt["website_v3"], "Outcome partition mismatch")
    dst = io.BytesIO()
    with zipfile.ZipFile(dst, "w") as out:
        for name, body in [("adjudications.json", encode(new_rows)),
                           ("SOURCE_WITNESSES.json", original_witnesses),
                           ("W6_COMPONENT_DELTAS.json", delta_bytes)]:
            member = zipfile.ZipInfo(name)
            member.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(member, body)
    return dst.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v2", type=Path)
    parser.add_argument("v3", type=Path)
    parser.add_argument("--delta", type=Path, help="Create a new v3 file from the authorized delta")
    args = parser.parse_args()
    receipt = json.loads(Path(__file__).with_name("W6_GRADE_V3.json").read_bytes())
    if args.delta:
        data = build(args.v2.read_bytes(), args.delta.read_bytes(), receipt)
        with args.v3.open("xb") as out:
            out.write(data)
    else:
        with zipfile.ZipFile(args.v3) as current:
            delta = current.read("W6_COMPONENT_DELTAS.json")
        data = build(args.v2.read_bytes(), delta, receipt)
        require(data == args.v3.read_bytes(), "Delivered v3 differs from reapplied v2 + delta")
    print(json.dumps({"partition": receipt["website_v3"], "bytes": len(data), "sha256": digest(data)}))


if __name__ == "__main__":
    main()
