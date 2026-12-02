"""Replay the Website reference and check B's two emitted laws. Run with ordinary Python."""
import argparse
import gzip
import hashlib
import json
import math
import subprocess
import sys
from collections import Counter
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import matchup_strength_study_v1 as study
import weekly_selected_rankings as rankings
from matchup_strength_study_v1 import grade

HISTORY = "13a63adf9630b4d0f4b83bdcbfcb061771a87861"
NATIVE = "reports/matchup-strength-2026-w1-w12-v1/native/"
CASE_SHA = "19ccf34b3037e1790ee3b2bf61d3357f33e63916779c2f36023a232f6a66ea18"
OUTCOME_SHA = "666885cbdc2ae7551f637b3d4a6999f15c07db956861f3f0374fad9c91b3a5ad"
B_SHA = "4847b6a6152e7db3830f93bf451e27c6127fec274b6631e7c6055bb6daaec60d"
C_GRADE_SHA = "3f045276f3e51e861cbd74986e6cc22817b76741a1838c224fb84f952166d25b"
B_METHODS = {
    "B-SIM-pass_cmp-R3_FTN_LEAF": "B-FTN-BALL-QUALITY-COMPLETION-v1:B2",
    "B-SIM-pass_cmp-DIRECT_GLM": "v2-distribution-controls-reconstruction-v2:regularized_glm_law:strict-current-inputs:weekly-kickoff-retrospective-extension-v1",
}
PICK_FIELDS = ("game_id", "player_id", "key", "line", "line_from", "direction", "adj",
               "score", "model_version", "selected_at")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git_bytes(ref, path):
    return subprocess.check_output(["git", "show", f"{ref}:{path}"], cwd=ROOT)


def native(name):
    body = git_bytes(HISTORY, NATIVE + name)
    return json.loads(gzip.decompress(body) if name.endswith(".gz") else body)


def reference_masks(row, player, prop):
    category = rankings.POLICY["categories"][prop["key"]]
    low, high = rankings.POLICY["projection_line_ratio"]
    line, n, over = row["line"], prop.get("n"), prop.get("over")
    historical_counts_ok = type(n) is int and type(over) is int and 0 <= over <= n
    masks = {}
    for alpha, point in row["points"].items():
        eligible = (rankings.eligible(player) and historical_counts_ok and
                    line >= category["minimum_line"] and low <= point / line <= high)
        gap = point - line
        side = None
        if eligible and abs(gap) > category["lean"] and abs(gap / category["scale"]) >= rankings.POLICY["minimum_score"]:
            side = "over" if gap > 0 else "under"
        masks[alpha] = {"static_and_point_ratio_eligible": eligible, "gap_side": side}
    return masks


def h1():
    boards = [b for b in native("boards.json") if (b["lane"], b["tier"]) == ("COMMON", "ORIGINAL_INPUT")]
    frozen = {(r["origin"], r["side"]): r for r in native("lists.json.gz") if r["arm"] == "1"}
    points = {(r["origin"], r["g"], r["p"], r["k"]): r for r in native("points.json.gz")
              if (r["lane"], r["tier"]) == ("COMMON", "ORIGINAL_INPUT")}
    snapshots = []
    for entry in boards:
        source = entry["source"]
        raw = git_bytes(source["revision"], source["path"])
        assert digest(raw) == source["sha256"], "historical source bytes"
        board = json.loads(raw)
        offers = []
        for player_index, player in enumerate(board["players"]):
            for prop_index, prop in enumerate(player["props"]):
                key = (entry["origin"], player["game_id"], player["id"], prop["key"])
                row = points.get(key)
                if row is None:
                    continue
                if row["state"] != "PARITY_PASS":
                    prop.pop("forecast_base", None)
                    prop.pop("base_used", None)
                    prop.update(source="unavailable", adj=None)
                if row["book"] not in ("dk", "sleeper") or not study.number(row["line"]):
                    continue
                assert (prop["line"], prop["line_from"]) == (row["line"], row["book"])
                offers.append(dict(game=row["g"], player=row["p"], category=row["k"],
                                   book=row["book"], line=row["line"], period=row["period"],
                                   classification=row["classification"], team=row["team"],
                                   opponent=row["opp"], position=row["pos"], board_order=[player_index, prop_index],
                                   reference_by_strength=reference_masks(row, player, prop)))
        batch = dict(board=board, decision_at=entry["decision_at"], complete_board=True)
        ranking = study.replay_strength_batches([batch], alpha=1, website_source_sha=source["revision"])[0]["ranking"]
        ordered = {side: [{field: r.get(field) for field in PICK_FIELDS} for r in rows]
                   for side, rows in ranking["picks"].items()}
        for side, picks in ordered.items():
            assert study.canonical(picks) == study.canonical(frozen[entry["origin"], side]["picks"]), "list parity"
            eligible = {(o["game"], o["player"], o["category"], o["book"], o["line"])
                        for o in offers if o["reference_by_strength"].get("1", {}).get("gap_side") == side}
            assert all((r["game_id"], r["player_id"], r["key"], r["line_from"], r["line"]) in eligible for r in picks)
        snapshots.append(dict(week=entry["week"], origin=entry["origin"], source=source, model=entry["model"],
                              policy=ranking["policy"], policy_sha256=ranking["policy_sha256"],
                              decision_at=entry["decision_at"], offers=offers, ordered=ordered,
                              first_six_under=ordered["under"][:6],
                              ticket_state="FROZEN_SIX" if len(ordered["under"]) >= 6 else "NO_TICKET"))
    assert [b["week"] for b in snapshots] == list(range(6, 13))
    keys = [(b["week"], o["game"], o["player"], o["category"]) for b in snapshots for o in b["offers"]]
    assert len(keys) == len(set(keys)) == 3830
    return snapshots


def summaries(rows):
    known = [r for r in rows if r["realized"] is not None]
    return dict(offers=len(rows), known=len(known), unknown=len(rows) - len(known),
                weeks=sorted({r["week"] for r in rows}), games=len({r["game"] for r in rows}),
                player_games=len({(r["game"], r["player"]) for r in rows}),
                fallback=dict(Counter(r["fallback"] for r in rows)), clocks=dict(Counter(r["clock"] for r in rows)),
                grades={s: dict(Counter(r["result"] for r in rows if r["side"] == s))
                        for s in ("over", "under", "abstain")},
                brier=mean(r["brier"] for r in known), raw_log_loss=mean(r["log_loss"] for r in known),
                zero_realized_mass=sum(r["mass"] == 0 for r in known))


def grade_emitted(row, case, outcome):
    identity = case["identity"]
    assert row["status"] == "AVAILABLE" and (identity["category"], identity["position"]) == ("pass_cmp", "QB")
    assert identity["venue"] in ("dk", "sleeper") and identity["season"] == 2026
    assert digest(study.canonical(identity)) == case["canonical_case_key"]
    assert outcome["case_id"] == case["case_id"] and outcome["outcome_version"] == "NFL-WEBSITE-PINNED-STATISTICAL-OUTCOME-v1"
    assert (outcome["actual"] is None) == (outcome["statistic_state"] == "UNKNOWN")
    probs, line = row["probabilities"], identity["line"]
    assert set(probs) == {"over", "under", "push"}
    assert all(type(p) in (int, float) and 0 <= p <= 1 for p in probs.values())
    assert abs(sum(probs.values()) - 1) <= 1e-12 and (line == int(line) or probs["push"] == 0)
    median = row["median_sibling"]
    if median is not None and probs["over"] != .5 and line % 1 == .5:
        assert (median > line) == (probs["over"] > .5), "half-point orientation against saved median"
    side = "abstain" if probs["over"] == probs["under"] else max(("over", "under"), key=probs.get)
    actual = outcome["actual"]
    if actual is None:
        realized = mass = brier = loss = None
    else:
        realized = "push" if actual == line else "over" if actual > line else "under"
        mass = probs[realized]
        brier = sum((p - int(k == realized)) ** 2 for k, p in probs.items()) / 2
        loss = -math.log(mass) if mass else math.inf
    result = "abstain" if side == "abstain" else grade.result(side, actual, line)
    return dict(week=identity["week"], game=identity["game_id"], player=identity["player_id"],
                realized=realized, side=side, result=result, mass=mass, brier=brier, log_loss=loss,
                fallback=row["fallback"], clock=row["source_clock_state"])


def check_panel(stats, ref):
    assert stats["known"] == ref["probability"]["n"] and stats["offers"] == ref["available"]
    assert stats["unknown"] == ref["unknown_outcomes"]
    assert stats["games"] == ref["games"] and stats["player_games"] == ref["player_games"]
    for measured, published in (("brier", "half_multiclass_Brier"), ("raw_log_loss", "raw_log_loss")):
        assert math.isclose(stats[measured], ref["probability"][published], rel_tol=0, abs_tol=1e-12)
    for side in ("over", "under"):
        counts, expected = stats["grades"][side], ref[side.upper()]
        assert sum(counts.values()) == expected["selected"]
        assert counts.get("hit", 0) + counts.get("miss", 0) == expected["decided"]
        for result_name, label in (("hit", "wins"), ("miss", "losses")):
            if expected[label] is None:
                assert expected["decided"] == 0 and counts.get(result_name, 0) == 0
            else:
                assert counts.get(result_name, 0) == expected[label]


def h2(views, b_packet, c_grade, h1_boards):
    cases_raw = (views / "comparison_inputs/cases.jsonl").read_bytes()
    outcomes_raw = (views / "grading_only/outcomes.v1.jsonl").read_bytes()
    assert digest(cases_raw) == CASE_SHA and digest(outcomes_raw) == OUTCOME_SHA
    cases = list(map(json.loads, cases_raw.splitlines()))
    outcomes = {r["case_id"]: r for r in map(json.loads, outcomes_raw.splitlines())}
    assert len({c["case_id"] for c in cases}) == len(cases) == len(outcomes) == 3474
    assert {c["case_id"] for c in cases} == outcomes.keys()
    raw_b, raw_c = b_packet.read_bytes(), c_grade.read_bytes()
    assert digest(raw_b) == B_SHA and digest(raw_c) == C_GRADE_SHA
    packet = json.loads(gzip.decompress(raw_b))
    assert packet["canonical_case_sha256"] == CASE_SHA and packet["full_case_count"] == 3474
    published = json.loads(gzip.decompress(raw_c))
    assert published["source_packet_SHA256"] == B_SHA and published["case_SHA256"] == CASE_SHA
    h1_keys = {(b["week"], o["game"], o["player"], o["position"], o["team"], o["opponent"],
                o["category"], o["book"], o["line"]) for b in h1_boards for o in b["offers"]}
    reports, masks = {}, []
    for nominee in packet["candidates"]:
        method = nominee["candidate_id"]
        if method not in B_METHODS:
            continue
        assert method not in reports and nominee["exact_procedure_id"] == B_METHODS[method]
        assert nominee["primary_output"] == "exact_count_law"
        rows, mask, nominal = [], set(), 0
        for row in nominee["rows"]:
            ordinal = row["case_ordinal"]
            assert type(ordinal) is int and 0 <= ordinal < len(cases) and ordinal not in mask
            mask.add(ordinal)
            case = cases[ordinal]
            i = case["identity"]
            nominal += (i["week"], i["game_id"], i["player_id"], i["position"], i["team"], i["opponent"],
                        i["category"], i["venue"], i["line"]) in h1_keys
            rows.append(grade_emitted(row, case, outcomes[case["case_id"]]))
        panels = {}
        for week in [*sorted({r["week"] for r in rows}), "ALL"]:
            stats = summaries([r for r in rows if week == "ALL" or r["week"] == week])
            references = [r for r in published["scores"] if r["method"] == f"B::{method}::PRIMARY" and r["week"] == week]
            assert len(references) == 1
            check_panel(stats, references[0])
            panels[str(week)] = stats
        reports[method] = dict(procedure=B_METHODS[method], panels=panels,
                               nominal_H1_identity_book_line_overlap=nominal, H1_horizon_qualified=0,
                               ordinal_commitment=digest(study.canonical(sorted(mask))))
        masks.append(mask)
    assert len(reports) == 2 and masks[0] == masks[1]
    return dict(scope="Website independent exact-threshold emitted-law review on the native H2 horizon",
                case_sha256=CASE_SHA, outcomes_sha256=OUTCOME_SHA, packet_sha256=B_SHA, c_grade_sha256=C_GRADE_SHA,
                frozen_nominees=reports, shared_offers=len(masks[0]),
                conditional_event="Full-game QB completions conditional on statistical appearance")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Verification requires ordinary Python with assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--private-views", required=True, type=Path)
    parser.add_argument("--b-packet", required=True, type=Path)
    parser.add_argument("--c-grades", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    snapshots = h1()
    review = h2(args.private_views, args.b_packet, args.c_grades, snapshots)
    (args.output / "B_H2_REVIEW.json").write_text(json.dumps(review, indent=2, sort_keys=True, allow_nan=False) + "\n")
    (args.output / "H1_WEBSITE_REFERENCE.json.gz").write_bytes(gzip.compress(study.canonical(snapshots), mtime=0))
