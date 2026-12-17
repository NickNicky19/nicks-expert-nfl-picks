"""Reopen the provider cross-check using the repository's Python arithmetic and outcome contracts."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from math import isclose
from pathlib import Path
from statistics import mean

import historical_strength_2026 as hist
from historical_strength_report import interval

HERE = hist.DIR / "provider-check"
ARMS = tuple(hist.ARMS)


def verify_subset():
    manifest = json.loads((HERE / "MANIFEST.json").read_bytes())
    assert manifest["input"] == hist.REF
    observations = defaultdict(list)
    reviewed = defaultdict(list)
    int_values, supplemental, final_answers = hist.final_inputs()
    recorded_overrides = json.loads((HERE / "OUTCOME_BINDINGS.json").read_bytes())
    case_count = supported = known = 0
    for week in range(6, 13):
        origin = hist.M["calendars"][week - 1]["origin"]
        ref = origin["revision"]
        raw = hist.blob(ref, hist.PUB)
        board = json.loads(raw)
        assert hist.git("rev-parse", ref + ":" + hist.PUB).decode().strip() == origin["board_blob"]
        final = json.loads(hist.blob(hist.REF, f"output/data/weeks/2026_w{week:02d}.json"))
        cache = json.loads(hist.blob(hist.REF, f"data/cache/stat-keys-presence-strict-v3/stats_2026_{week:02d}.json"))
        finalgames = {g["id"] for g in final["games"] if g["completed"] is True and g["state"] == "post"}
        pre = {g["id"] for g in board["games"] if g["state"] == "pre"}
        key = lambda r: tuple(r[:3])
        frozen = json.loads((HERE / f"W{week:02d}_POINTS.json").read_bytes())
        graded = json.loads((HERE / f"W{week:02d}_NATIVE.json").read_bytes())
        expectations = {key(r): r for r in frozen}
        outcomes = {key(r): r[3:] for r in graded}
        assert len(frozen) == len(expectations) == len(graded) == len(outcomes)
        historical_build = hist.git("rev-parse", ref + ":pull/build.py").decode().strip()
        overrides = {tuple(b["key"]): b["verified"] for bucket in recorded_overrides[str(week)].values() for b in bucket["bindings"]}
        seen = set()
        for p in board["players"]:
            if p.get("late") or p["game_id"] not in pre:
                continue
            for q in p["props"]:
                if q["key"] not in hist.CATS:
                    continue
                gid, pid, cat = p["game_id"], p["id"], q["key"]
                identifier = (gid, pid, cat)
                assert identifier not in seen
                seen.add(identifier)
                _, _, _, state, base, factor, *tail = expectations[identifier]
                points, book, line = tail[:3], tail[3], tail[4]
                assert (book, line) == (q.get("line_from"), q.get("line"))
                if state != "ok":
                    assert q.get("source") != "model" or not all(hist.study.number(q.get(k)) for k in ("proj", "adj", "mf"))
                    assert outcomes[identifier] == [None, None]
                    continue
                exact_base, source, admission, native = hist.point_views(q, week)
                assert (base, factor, source, admission) == (exact_base, q["mf"], "literal_saved_provider_projection", "PARITY_PASS")
                assert points == [native[a] for a in ARMS] and points[-1] == q["adj"]
                entry = hist.grade._bound_stats(final, p, cache.get(pid), game_id=gid)
                meta = (entry or {}).get("stats", {}).get("_presence", {})
                source_position = meta.get("original_row", {}).get("position")
                status = hist.grade.participation(entry)
                valid = gid in finalgames and status == "played" and bool(meta) and source_position in (None, p["pos"])
                actual = hist.scoring.stat_value(cat, entry["stats"]) if valid else None
                reason, recorded = outcomes[identifier]
                assert recorded == actual and (actual is not None) == (reason == "explicit_native"), identifier
                supported += 1
                known += actual is not None
                model = p.get("reference_model") or (board.get("execution_model") or {}).get("model") or "UNKNOWN_TAG/build_blob=" + historical_build
                row = dict(g=gid, p=pid, k=cat, week=week, team=p["team"], pos=p["pos"], opp=p["opp"])
                official, role, _ = hist.outcome(row, final_answers, int_values, supplemental)
                published = overrides.get(identifier, recorded)
                assert ("dnp" if role == "dnp" else official) == published, identifier
                for group in (week, model):
                    reviewed[group, cat].append((official, role, points, book, line))
                    observations[group, cat].append((gid, actual, points, book, line))
        assert seen == set(expectations) == set(outcomes)
        case_count += len(seen)
    metrics = json.loads((HERE / "METRICS.json").read_bytes())
    for panel in metrics:
        rows = observations[panel["week"] or panel["model"], panel["category"]]
        for i, arm in enumerate(ARMS):
            estimates = panel["arms"][arm]
            errors = [p[i] - a for _, a, p, _, _ in rows if a is not None]
            assert len(errors) == estimates["known"]
            assert isclose(mean(map(abs, errors)), estimates["mae"], abs_tol=1e-10)
            assert isclose(mean(e * e for e in errors), estimates["mse"], abs_tol=1e-9)
            assert isclose(mean(errors), estimates["bias"], abs_tol=1e-10)
            if "paired_cluster" in estimates:
                groups = defaultdict(list)
                for gid, a, p, _, _ in rows:
                    if a is not None:
                        groups[gid].append(abs(p[i] - a) - abs(p[-1] - a))
                ref_ci = interval(groups)
                assert all(isclose(x, y, abs_tol=1e-9) for x, y in zip(ref_ci, estimates["paired_cluster"]["mae"]["interval"]))
            for policy, margin in (("strict", 0), ("margin", hist.scoring.CATEGORIES[panel["category"]]["lean"])):
                pairs = Counter()
                for gid, a, p, book, line in rows:
                    if book not in ("dk", "sleeper") or not hist.study.number(line):
                        continue
                    def grade_at(point):
                        side = hist.decision(point, line, margin)
                        result = ("unknown" if a is None else hist.grade.result(side, a, line)) if side != "abstain" else side
                        return side, result
                    pairs["/".join((*grade_at(p[i]), *grade_at(p[-1])))] += 1
                assert dict(pairs) == estimates["paired_with_full"][policy]
    for panel in json.loads((HERE / "ADJUDICATED_METRICS.json").read_bytes()):
        cases = reviewed[panel["week"] or panel["model"], panel["category"]]
        for ai, arm in enumerate(ARMS):
            summary = panel["arms"][arm]
            diff = [p[ai] - value for value, role, p, book, line in cases if value is not None]
            assert len(diff) == summary["known"] and sum(role == "dnp" for _, role, *_ in cases) == summary["dnp"]
            assert isclose(mean(map(abs, diff)), summary["mae"], abs_tol=1e-10)
            for policy, margin in (("strict", 0), ("margin", hist.scoring.CATEGORIES[panel["category"]]["lean"])):
                pairs = Counter()
                for value, role, p, book, line in cases:
                    if book not in ("dk", "sleeper") or not hist.study.number(line):
                        continue
                    def outcome_at(point):
                        side = hist.decision(point, line, margin)
                        if side == "abstain":
                            return side, side
                        result = hist.grade.result(side, value, line) if value is not None else "dnp" if role == "dnp" else "unknown"
                        return side, result
                    pairs["/".join((*outcome_at(p[ai]), *outcome_at(p[-1])))] += 1
                assert dict(pairs) == summary["paired_states"][policy]
    return dict(expected=case_count, provider_points=supported, explicit_native_outcomes=known, panels=len(metrics))


def verify_full(out):
    freeze = hist.read(out, "forecast-freeze.json")
    for path, digest in freeze.items():
        assert hashlib.sha256((out / path).read_bytes()).hexdigest() == digest
    points = hist.read(out, "points.json.gz")
    grades = hist.read(out, "graded-cases.json.gz")
    assert len(points) == len(grades)
    identities = set()
    for p, g in zip(points, grades):
        assert all(g[k] == v for k, v in p.items())
        identity = (p["origin"], p["g"], p["p"], p["k"])
        assert identity not in identities
        identities.add(identity)
        if p["points"]:
            assert p["points"] == {a: hist.study.alpha_forecast(p["base"], p["factor"], v) for a, v in hist.ARMS.items()}
            assert p["points"]["1"] == p["original"]
        if g["participation"] == "dnp":
            assert g["actual"] is None
    assert len(hist.read(out, "coverage.json")) == 144
    frozen_lists = hist.read(out, "lists.json.gz")
    graded_lists = hist.read(out, "graded-lists.json.gz")
    assert len(frozen_lists) == len(graded_lists)
    for f, g in zip(frozen_lists, graded_lists):
        assert (f["origin"], f["arm"], f["side"]) == (g["origin"], g["arm"], g["side"])
        assert len(f["picks"]) == len(g["picks"])
        for p, q in zip(f["picks"], g["picks"]):
            assert all(q[k] == v for k, v in p.items())
        if "first_six" in g:
            assert g["first_six"]["legs"] == [p["result"] for p in g["picks"][:6]]
    return dict(point_rows=len(points), selected_lists=len(frozen_lists), reopened_artifacts=len(freeze))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", type=Path, help="Run the full historical replay in a fresh directory and verify its freezes")
    args = parser.parse_args()
    print(json.dumps(verify_subset(), sort_keys=True))
    if args.full:
        import subprocess
        import sys
        subprocess.run([sys.executable, str(hist.ROOT / "tools/historical_strength_2026.py"), "--out", str(args.full)], check=True)
        print(json.dumps(verify_full(args.full), sort_keys=True))
