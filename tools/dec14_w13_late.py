"""Read only the issued W13 Wednesday late shadow, preserving its native grades.

Run with tools on PYTHONPATH. No dispatch, reselection, forecast or cohort change.
The supplement tests only previously unresolved exact matches in the existing
December 14 adjudication ledger. This never changes a primary origin.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

import dec14_frozen as f

w, require = f.w, f.require
ISSUED = "f6238136ac4ea4c9d5c0e94d8244eba7e4ddbb0f"
PATH = "output/data/weekly-comparison-v1/2026/w13/"
REFERENCE = "1ca251e554c4345ca14b3fd78c9f6a021e323501b34d503eb78a75e648eb8fbd"
SHADOW = "e09235aec440a5ba618621861968316ca4c2023713ebf50153ec703a58afdae8"
NATIVE = "b7efa45d125d7c27ac87e5a2bfc9f41378006d92bd77f58eb5b5db65dcc5b8a8"
STRENGTH = "23f25887ccc795bc3841aaa8d37cb83d4a84cb4d8aa550ade89780037deb6706"
ADMISSION = "ca02aeadd2655abc7af78bc66ef647989f69b60b5c06cf65cf3a124c9257a7b9"


def matched_cases(packet, cases):
    raw = (w.ROOT / "pull/dec14_adjudication_v1.json").read_bytes()
    require(w.sha(raw) == ADMISSION, "Unrecognized supplemental revision")
    ledger = json.loads(raw)
    require(ledger["source_head"] == f.CURRENT and ledger["purpose"] == "STATISTICAL_GRADING_ONLY"
            and ledger["revision"] == "dec14-statistical-adjudication-v1", "Incorrect scope")
    by_key = {f.key(r): r for r in cases["numerical"][2]}
    additions, counts = {}, Counter()
    for record in ledger["cases"]:
        if (record["season"], record["week"]) != (2026, 13):
            continue
        k = f.key(record)
        old = by_key.get(k)
        if old is None:
            counts["absent_from_numerical_panel"] += 1
            continue
        source = packet["rows"][old["reference_index"]]
        if (record["team"], record["position"]) != (source["team"], source["position"]):
            counts["incompatible_role_or_team"] += 1
            continue
        if old["state"] != "unknown":
            counts["native_already_graded"] += 1
            continue
        digest = record["trace_sha256"]
        evidence = ledger["traces"][digest]
        require(record["final"] and record["revision"] == ledger["revision"] and k not in additions
                and f.key(evidence) == k and record["source"] == evidence["source"]
                and ledger["sources"][record["source"]]["sha256"] == evidence["source_sha256"]
                and w.sha(json.dumps(evidence, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()) == digest,
                "Unbound or duplicate supplemental case")
        f.overlay(("unknown", None), record)
        additions[k] = record
        counts[record["state"]] += 1
    return additions, counts


def run(out):
    packet, _ = f.reopen(ISSUED, PATH + "REFERENCE.json", REFERENCE)
    require((packet["season"], packet["week"]) == (2026, 13)
            and packet["lane"] == "LATE_ORIGIN_SHADOW" and packet["actual_owner_packets"] == ["Website"]
            and packet["strength_shadow"]["sha256"] == SHADOW, "Different issuance")
    board, ranking, shadow = (f.reopen(ISSUED, packet[t]["path"], packet[t]["sha256"])[0]
                              for t in ("board", "ranking", "strength_shadow"))
    require(shadow["shared_board"] == packet["board"] and ranking["picks"] == packet["selection"]
            and packet["first_six"]["legs"] == ranking["picks"]["under"][:6]
            and [a["alpha"] for a in shadow["arms"]] == [0, .5, 1], "Different frozen policy")
    reference = {(r["game_id"], r["player_id"], r["native_category"]): r
                 for r in packet["rows"] if r["native_category"] in f.CATS}
    for arm in shadow["arms"]:
        points = {f.key(p): p for p in arm["points"]}
        require(len(points) == len(arm["points"]) and points.keys() == reference.keys(), "Arm population")
        for k, p in points.items():
            r = reference[k]
            require(r["available"] and p["available"] and p["exact_base"] == r["exact_base"]
                    and p["base_source"] == r["base_source"] and p["control_factor"] == r["mf"]
                    and p["original_control_point"] == r["forecast_value"]
                    and (arm["alpha"] != 1 or p["point"] == r["forecast_value"]), "Original control mismatch")
        for side in f.SIDES:
            picks = arm["ranking"]["picks"][side]
            require(len({p["player_id"] for p in picks}) == len(picks) <= 12, "Capacity / repeated player")
            if arm["alpha"] == 1:
                require(list(map(f.selected, picks)) == list(map(f.selected, ranking["picks"][side])), "Ranking")
            for p in picks:
                k = f.key(p)
                require(f.selected(p) == (*k, side, reference[k]["line_from"], reference[k]["line"],
                                          points[k]["point"]), "Original line/point")
        require(arm["first_six"]["legs"] == arm["ranking"]["picks"]["under"][:6], "First six changed")
    saved = [f.reopen(f.CURRENT, PATH + kind + h + ".json", h)[0]
             for kind, h in (("GRADE-", NATIVE), ("STRENGTH-GRADE-", STRENGTH))]
    bindings = saved[0]["input_bindings"]
    require(bindings == saved[1]["input_bindings"] and bindings["packet_sha256"] == REFERENCE
            and saved[1]["frozen_strength_sha256"] == SHADOW, "Grade binding")
    results, stats = (f.reopen(f.CURRENT, bindings[k + "_path"], bindings[k + "_sha256"])[0]
                      for k in ("final_games", "native_stats"))
    finals = {g["id"] for g in results["games"] if g["completed"] and g["state"] == "post"}
    require(sorted(finals) == bindings["qualified_final_games"]
            and finals == {g["id"] for g in board["games"]} and (results["season"], results["week"]) == (2026, 13),
            "Event qualification")
    args = packet, board, shadow["arms"], stats, finals
    native, original = f.compare(*args, verified=saved)
    extra, counts = matched_cases(packet, original)
    revised, after = f.compare(*args, extra=extra)
    for before_arm, after_arm in zip(original["numerical"], after["numerical"], strict=True):
        for a, b in zip(before_arm, after_arm, strict=True):
            require(f.key(a) == f.key(b) and (a["point"], a["line_from"], a["line"]) ==
                    (b["point"], b["line_from"], b["line"])
                    and all(a.get(k, {}).get("side") == b.get(k, {}).get("side") for k in ("strict","ordinary"))
                    and (b["state"], b["actual"]) == f.overlay((a["state"], a["actual"]), extra.get(f.key(a))),
                    "Changed forecast or unauthorized correction")
    require(original["event"] == after["event"], "Unexpected event override")
    report = dict(schema="website-dec14-w13-late-statistical-comparison-v1", season=2026, week=13,
                  packet_revision=ISSUED, reference_sha256=REFERENCE, board=packet["board"], ranking=packet["ranking"],
                  shadow_sha256=SHADOW, origin=packet["origin"], lane=packet["lane"],
                  comparison_packet_issued_at=packet["comparison_packet_issued_at"],
                  actual_owner_packets=packet["actual_owner_packets"], primary="MISSED", primary_activation=False,
                  grade_revision=f.CURRENT, original_grade_sha256=NATIVE, strength_grade_sha256=STRENGTH,
                  input_bindings=bindings, native_grade_parity=True,
                  source_admission_sha256=ADMISSION, adjudication_subset=counts,
                  matched_trace_sha256=sorted(x["trace_sha256"] for x in extra.values()),
                  scope="Wednesday late Website-only. Exact same points, books, thresholds and list order. Only previously unknown W13 numerical matches receive ledger evidence. Quote clocks and venue settlement unknown. One exposed week. Game intervals are descriptive.",
                  editions={"native": native, "subset_supplement": revised})
    return w.immutable(out, "W13_LATE_RESULTS_V1.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    print(run(parser.parse_args().out))
