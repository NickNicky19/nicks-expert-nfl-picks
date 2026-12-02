#!/usr/bin/env python3
"""Read-only reconstruction and descriptive diagnostics for retained v3 factors.

This checker never fetches sources, changes a forecast, grades an outcome, or
fits a model. It reads one immutable Git commit and writes audit results outside
the repository. The production scoring/presence contract is loaded from that
commit; factor construction and cohort selection are independently implemented.
Snap thresholds are diagnostic flags, not proposed eligibility rules or injury
labels. A successful result does not certify original external source truth,
complete historical coverage, or predictive superiority.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import time

DEFAULT_REF = "6894e30222fd6523c31a4bcc726deadd91375fb3"
SKILL = {"QB", "RB", "WR", "TE"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def played(entry):
    stats = entry.get("stats") or {}
    native = any(type(stats.get(k)) in (int, float) and
                 math.isfinite(stats[k]) and stats[k] > 0
                 for k in ("gp", "off_snp"))
    proof = entry.get("_history_admission_v1", {})
    return native or (proof.get("version") == "verified-history-admission-v1"
                      and proof.get("participation_state") == "source_verified_played"
                      and bool(proof.get("participation_evidence")))


def position(entry, proxy):
    role = entry.get("_history_membership_v1", {})
    admitted = entry.get("_history_admission_v1", {})
    if entry.get("_history_membership_conflict_v1"):
        return None, "CONFLICT_RETAINED_ROLE_OR_EVENT"
    if role.get("position_state") == "RETAINED_EVENT_POSITION" and role.get("position") in SKILL:
        return role["position"], "RETAINED_EVENT_POSITION"
    if admitted.get("position_state") == "SOURCE_EVENT_POSITION" and admitted.get("position") in SKILL:
        return admitted["position"], "SOURCE_EVENT_POSITION"
    if entry.get("pos") in SKILL:
        return entry["pos"], "PROVIDER_WEEK_ROW_POSITION"
    return proxy, "CURRENT_ROSTER_PROXY_NOT_HISTORICAL_AUTHENTICATION"


def snap_diagnostic(stats, component):
    numerator = component(stats, "off_snp")["value"]
    denominator = component(stats, "tm_off_snp")["value"]
    if numerator is None or denominator is None:
        return {"snap_state": "UNKNOWN_COMPONENT", "snap_share": None,
                "off_snp": numerator, "tm_off_snp": denominator}
    if denominator <= 0:
        return {"snap_state": "NONPOSITIVE_DENOMINATOR", "snap_share": None,
                "off_snp": numerator, "tm_off_snp": denominator}
    if numerator > denominator:
        return {"snap_state": "PLAYER_EXCEEDS_TEAM", "snap_share": None,
                "off_snp": numerator, "tm_off_snp": denominator}
    return {"snap_state": "VALID_REPORTED_RATIO", "snap_share": numerator / denominator,
            "off_snp": numerator, "tm_off_snp": denominator}


class GitReader:
    def __init__(self, repo, ref):
        self.repo, self.ref = str(Path(repo).resolve()), ref
        if not re.fullmatch(r"[0-9a-f]{40}", ref):
            raise ValueError("An immutable full commit SHA is required")
        self.checked = {}

    def blob(self, path):
        if path.startswith("/") or ".." in Path(path).parts:
            raise ValueError("Repository-relative path required")
        return subprocess.check_output(["git", "-C", self.repo, "show", f"{self.ref}:{path}"])

    def checked_json(self, desc):
        body = self.blob(desc["path"])
        if len(body) != desc["bytes"] or hashlib.sha256(body).hexdigest() != desc["sha256"]:
            raise ValueError(f"Retained byte/hash mismatch: {desc['path']}")
        raw = gzip.decompress(body) if desc["path"].endswith(".gz") else body
        if "raw_sha256" in desc and (len(raw) != desc["raw_bytes"] or
                                       hashlib.sha256(raw).hexdigest() != desc["raw_sha256"]):
            raise ValueError(f"Decoded byte/hash mismatch: {desc['path']}")
        self.checked[desc["path"]] = {"bytes": len(body), "sha256": desc["sha256"],
                                     "decoded_bytes": len(raw)}
        return json.loads(raw)


def write_json(path, value):
    Path(path).write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n")


def write_csv(path, rows):
    if not rows:
        Path(path).write_text("")
        return
    with Path(path).open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def audit(repo, ref, out):
    wall_start, cpu_start = time.perf_counter(), time.process_time()
    reader = GitReader(repo, ref)
    out = Path(out).resolve()
    if out == Path(repo).resolve() or Path(repo).resolve() in out.parents:
        raise ValueError("Audit output must be outside the source repository")
    out.mkdir(parents=True, exist_ok=True)
    board_bytes = reader.blob("output/data/week.json")
    board = json.loads(board_bytes)
    desc = board["history_admission"]
    manifest = reader.checked_json(desc["feature_input"])
    bundle = reader.checked_json(desc["factor_bundle"])
    scoring_source = reader.blob("pull/scoring.py")
    scoring = {"__name__": "pinned_audit_scoring_contract"}
    exec(compile(scoring_source, "pinned_scoring_contract.py", "exec"), scoring)
    stat, component = scoring["stat_value"], scoring["component"]
    categories = scoring["CATEGORIES"]
    season, forecast_week = board["season"], board["week"]
    weeks, native = {}, {}
    for item in manifest["weekly_inputs"]:
        if item["season"] != season or not 1 <= item["week"] < forecast_week:
            raise ValueError("Retained input violates the same-season prior-week rule")
        if item["week"] in weeks:
            raise ValueError("Duplicate retained history week")
        weeks[item["week"]] = reader.checked_json(item["derived"])
        native[item["week"]] = reader.checked_json(item["native"])
    if manifest["cutoff"] != bundle["cutoff"] or desc["forecast_cutoff_utc"] != bundle["cutoff"]:
        raise ValueError("Manifest/factor/board cutoff mismatch")
    if bundle["input_binding"] != desc["feature_input"]:
        raise ValueError("Factor input binding mismatch")

    mismatches = []

    def check(condition, kind, **details):
        if not condition:
            mismatches.append({"kind": kind, **details})

    target_history, peer_history, expected_membership_exclusions = defaultdict(list), defaultdict(list), []
    positions = manifest["current_role_proxy"]["positions"]
    for week, rows in sorted(weeks.items()):
        for pid, entry in rows.items():
            common = {"player_id": pid, "season": season, "week": week,
                      "team": entry.get("team"), "opponent": entry.get("opp"),
                      "stats": entry.get("stats") or {}}
            if played(entry):
                target_history[pid].append(common)
            pos, basis = position(entry, positions.get(pid))
            if pos not in SKILL or not entry.get("opp") or not played(entry):
                reason = ("CONFLICT_RETAINED_ROLE_OR_EVENT" if basis == "CONFLICT_RETAINED_ROLE_OR_EVENT"
                          else "UNKNOWN_POSITION" if pos not in SKILL
                          else "MISSING_OPPONENT" if not entry.get("opp")
                          else "PARTICIPATION_UNKNOWN")
                expected_membership_exclusions.append({"player_id": pid, "season": season,
                                                      "week": week, "reason": reason})
                continue
            retained = entry.get("_history_membership_v1", {})
            admitted = entry.get("_history_admission_v1", {})
            observation = {"player_id": pid, "season": season, "week": week,
                           "team": entry.get("team"), "opponent": entry["opp"], "position": pos,
                           "membership_basis": basis,
                           "event_id": retained.get("event_id") or admitted.get("event_id"),
                           "admission_observation_id": admitted.get("observation_id"),
                           "feature_stats_sha256": digest(entry["stats"])}
            peer_history[pid].append({**common, "position": pos, "membership_basis": basis,
                                      "observation": observation})
    check(sorted(map(canonical, expected_membership_exclusions)) ==
          sorted(map(canonical, bundle["membership_exclusions"])), "MEMBERSHIP_EXCLUSIONS")
    check(set(peer_history) == set(bundle["observations"]), "OBSERVATION_PLAYER_POPULATION")
    for pid, rows in peer_history.items():
        check([r["observation"] for r in rows] == bundle["observations"].get(pid),
              "OBSERVATION_BINDINGS", player_id=pid)

    # Independent cohort selection uses reloaded feature rows, not trace membership.
    # Serialized JSON key order differs from the original in-memory player order.
    # Membership is compared order-independently, then arithmetic is also replayed
    # in the saved order for exact Python floating-point parity.
    faced = defaultdict(list)
    for pid, rows in peer_history.items():
        for i, row in enumerate(rows):
            faced[(row["opponent"], row["position"])].append((pid, i))
    derived_trace = {}
    trace_counts = Counter()
    unique_peer_uses = {}
    factor_rows = []
    expected_exclusion_counts = dict(Counter(r["reason"] for r in expected_membership_exclusions))
    for trace_sha, trace in zip(bundle["record_sha256"], bundle["records"]):
        check(digest(trace) == trace_sha, "TRACE_HASH", trace_sha256=trace_sha)
        key, target_avg = trace["category"], trace["target_average"]
        lower, upper = ((target_avg * .5, target_avg * 2) if target_avg else
                        (categories[key]["min_pick"] or .5, math.inf))
        included, excluded = [], []
        for pid, i in faced.get((trace["opponent"], trace["position"]), []):
            rows = peer_history[pid]
            obs = rows[i]["observation"]
            binding = {k: obs[k] for k in ("player_id", "season", "week", "event_id")}
            binding["observation_ref"] = [pid, i]
            if len(rows) < 2:
                excluded.append({**binding, "reason": "NO_OTHER_GAMES"})
                continue
            values = [stat(key, r["stats"]) for r in rows]
            other = [v for j, v in enumerate(values) if j != i and v is not None]
            if values[i] is None:
                excluded.append({**binding, "reason": "ACTUAL_COMPONENT_UNKNOWN"})
                continue
            if not other:
                excluded.append({**binding, "reason": "OTHER_GAME_COMPONENTS_UNKNOWN"})
                continue
            avg = ((sum(values) - values[i]) / (len(values) - 1) if all(v is not None for v in values)
                   else sum(other) / len(other))
            if avg <= 0:
                excluded.append({**binding, "reason": "NONPOSITIVE_OTHER_GAME_AVERAGE", "other_average": avg})
                continue
            if not lower <= avg <= upper:
                excluded.append({**binding, "reason": "OUTSIDE_FIXED_SIMILARITY_RANGE", "other_average": avg})
                continue
            included.append({**binding, "actual": values[i], "other_average": avg,
                             "other_known": len(other), "other_unknown": len(rows)-1-len(other),
                             "other_games": [{"observation_ref": [pid, j], "value": v}
                                             for j, v in enumerate(values) if j != i and v is not None]})
        included_ok = sorted(map(canonical, included)) == sorted(map(canonical, trace["included"]))
        excluded_ok = sorted(map(canonical, excluded)) == sorted(map(canonical, trace["excluded"]))
        check(included_ok, "PEER_MEMBERSHIP_OR_VALUES", trace_sha256=trace_sha)
        check(excluded_ok, "PEER_EXCLUSIONS", trace_sha256=trace_sha)
        if included != trace["included"]:
            trace_counts["serialization_player_order_differs"] += 1
        lookup = {(r["player_id"], r["week"]): r for r in included}
        ordered = [lookup[(r["player_id"], r["week"])] for r in trace["included"]
                   if (r["player_id"], r["week"]) in lookup]
        # Production uses repeated +=, not built-in sum. Python versions can
        # optimize floating-point sum differently; preserve the actual operation.
        actual = expected = 0.0
        for row in ordered:
            actual += row["actual"]
            expected += row["other_average"]
        n = len(ordered)
        raw = actual / expected if n and expected > 0 else None
        shrunk = 1 + (raw - 1) * n / (n + 8) if raw is not None else 1.0
        clipped = min(1.25, max(.75, shrunk))
        factor = round(clipped, 3) if raw is not None else 1.0
        calculated = {"actual_total": actual, "expected_total": expected,
                      "player_game_n": n, "raw_ratio": raw, "shrunk_factor": shrunk,
                      "clipped_factor": clipped, "factor": factor,
                      "distinct_game_count": len({(r["season"], r["week"]) for r in ordered}),
                      "prior_games": 8, "shrinkage_numerator": n, "shrinkage_denominator": n+8,
                      "clip_bounds": [.75, 1.25],
                      "neutral_reason": "NO_QUALIFYING_EVIDENCE" if raw is None else None,
                      "exclusion_counts": dict(Counter(r["reason"] for r in excluded)),
                      "membership_exclusion_counts": expected_exclusion_counts,
                      "known_event_ids": sorted({r["event_id"] for r in ordered if r.get("event_id")})}
        for field, value in calculated.items():
            check(value == trace.get(field), "FACTOR_ARITHMETIC_OR_METADATA",
                  trace_sha256=trace_sha, field=field, expected=value, saved=trace.get(field))
        diag = Counter()
        game_player_counts = Counter((r["season"], r["week"]) for r in ordered)
        diag["multi_player_same_game_groups"] = sum(v > 1 for v in game_player_counts.values())
        for row in ordered:
            pid, i = row["observation_ref"]
            observation = peer_history[pid][i]
            snap = snap_diagnostic(observation["stats"], component)
            diag["peer_observations"] += 1
            diag["peer_" + snap["snap_state"].lower()] += 1
            if snap["snap_share"] is not None:
                diag["peer_snap_below_50pct"] += snap["snap_share"] < .5
                diag["peer_snap_below_25pct"] += snap["snap_share"] < .25
            diag["peer_only_one_other_known"] += row["other_known"] == 1
            diag["peer_with_unknown_other_components"] += row["other_unknown"] > 0
            diag["peer_current_roster_proxy"] += observation["membership_basis"] == "CURRENT_ROSTER_PROXY_NOT_HISTORICAL_AUTHENTICATION"
            diag["peer_missing_exact_event_id"] += row["event_id"] is None
            for j, other_row in enumerate(peer_history[pid]):
                if j == i or stat(key, other_row["stats"]) is None:
                    continue
                s = snap_diagnostic(other_row["stats"], component)
                diag["other_known_snap_below_50pct_uses"] += s["snap_share"] is not None and s["snap_share"] < .5
                diag["other_known_snap_unknown_or_invalid_uses"] += s["snap_share"] is None
            usekey = (pid, row["season"], row["week"], key)
            if usekey not in unique_peer_uses:
                unique_peer_uses[usekey] = {"player_id": pid, "season": row["season"], "week": row["week"],
                    "team": observation["team"], "opponent": observation["opponent"],
                    "position": observation["position"], "category": key, "actual": row["actual"],
                    "other_average": row["other_average"], "other_known": row["other_known"],
                    "other_unknown": row["other_unknown"], **snap,
                    "event_id": row["event_id"], "membership_basis": observation["membership_basis"],
                    "injury_exit_state": "NOT_INFERRED_FROM_SNAPS",
                    "source_feature_stats_sha256": observation["observation"]["feature_stats_sha256"],
                    "used_by_unique_factors": 0}
            unique_peer_uses[usekey]["used_by_unique_factors"] += 1
        derived_trace[trace_sha] = {"identity": {k: trace[k] for k in ("category", "opponent", "position", "target_average")}, "factor": factor, "n": n, "included": ordered,
                                    "calculated": calculated, "diagnostics": diag,
                                    "included_match": included_ok, "excluded_match": excluded_ok}
        factor_rows.append({"factor_trace_sha256": trace_sha, "opponent": trace["opponent"],
                            "position": trace["position"], "category": key, "target_average": target_avg,
                            "factor": factor, "n": n, "distinct_games": calculated["distinct_game_count"],
                            "neutral_no_evidence": raw is None, **{k: diag[k] for k in (
                                "peer_snap_below_50pct", "peer_snap_below_25pct", "peer_unknown_component",
                                "peer_player_exceeds_team", "peer_only_one_other_known",
                                "peer_with_unknown_other_components", "peer_current_roster_proxy",
                                "peer_missing_exact_event_id", "multi_player_same_game_groups",
                                "other_known_snap_below_50pct_uses", "other_known_snap_unknown_or_invalid_uses")}})

    check(len(bundle["records"]) == len(bundle["record_sha256"]) == len(derived_trace), "TRACE_COUNT_OR_DUPLICATE")
    by_id = {str(p["id"]): p for p in board["players"]}
    ranking_pointer_bytes = reader.blob("output/data/weekly-selected-rankings.json")
    ranking_pointer = json.loads(ranking_pointer_bytes)
    ranking_bytes = reader.blob("output/data/" + ranking_pointer["path"])
    check(len(ranking_bytes) == ranking_pointer["bytes"] and
          hashlib.sha256(ranking_bytes).hexdigest() == ranking_pointer["sha256"], "TYPED_RANKING_HASH")
    ranking = json.loads(ranking_bytes)
    check(ranking["season"] == season and ranking["week"] == forecast_week, "TYPED_RANKING_WEEK")
    check(ranking["display_board_sha256"] == hashlib.sha256(board_bytes).hexdigest(), "TYPED_RANKING_BOARD_BINDING")
    selected_by_case = defaultdict(list)
    for side, picks in ranking["picks"].items():
        for pick in picks:
            selected_by_case[(str(pick["player_id"]), pick["key"])].append(side)
    target_rows = []
    dart_exposures = []
    used_binding_shas = []
    per_category = defaultdict(Counter)
    all_target_flags = Counter()
    for player in board["players"]:
        for prop in player.get("props", []):
            if prop.get("mf") is None:
                continue
            pid, key = str(player["id"]), prop["key"]
            binding_sha = prop.get("factor_binding_sha256")
            binding = bundle["target_bindings"].get(binding_sha)
            check(binding is not None, "MISSING_TARGET_BINDING", player_id=pid, category=key)
            if binding is None:
                continue
            used_binding_shas.append(binding_sha)
            check(digest(binding) == binding_sha, "TARGET_BINDING_HASH", player_id=pid, category=key)
            hist = target_history[pid]
            known = [{"s": season, "w": r["week"], "opp": r["opponent"], "v": round(stat(key, r["stats"]), 2)}
                     for r in hist if stat(key, r["stats"]) is not None]
            avg = statistics.mean(r["v"] for r in known) if known else None
            expected_binding = {"player_id": pid, "season": season, "category": key,
                                "position": player["pos"], "opponent": player["opp"],
                                "target_average": avg, "known_history": known, "eligible_games": len(hist),
                                "unknown_components": len(hist)-len(known),
                                "factor_trace_sha256": binding["factor_trace_sha256"]}
            check(expected_binding == binding, "TARGET_HISTORY_BINDING", player_id=pid, category=key)
            trace = derived_trace.get(binding["factor_trace_sha256"])
            check(trace is not None, "UNRESOLVED_FACTOR_TRACE", player_id=pid, category=key)
            if trace is None:
                continue
            for field, value in trace["identity"].items():
                check(value == expected_binding[field], "TARGET_TRACE_IDENTITY", player_id=pid, category=key,
                      field=field, expected=expected_binding[field], saved=value)
            check(prop["mf"] == trace["factor"] and prop["mf_n"] == trace["n"],
                  "TARGET_FACTOR", player_id=pid, category=key)
            source = prop.get("forecast_base_source")
            # The saved projection is already rounded to two decimals by the builder.
            provider_raw = stat(key, player.get("proj", {}), projection=True)
            provider_projection = round(provider_raw, 2) if provider_raw is not None else None
            check(provider_projection == prop.get("proj"), "TARGET_PROVIDER_COMPONENT_BASE", player_id=pid, category=key)
            base = provider_projection if source == "provider_projection" else avg if len(known) >= 2 else None
            check(base == prop.get("forecast_base"), "TARGET_BASE", player_id=pid, category=key)
            check(base is not None and round(base * trace["factor"], 2) == prop.get("adj"),
                  "TARGET_FORECAST", player_id=pid, category=key)
            target_diag = Counter()
            for row in hist:
                if stat(key, row["stats"]) is None:
                    continue
                snap = snap_diagnostic(row["stats"], component)
                target_diag["target_known_snap_below_50pct"] += snap["snap_share"] is not None and snap["snap_share"] < .5
                target_diag["target_known_snap_below_25pct"] += snap["snap_share"] is not None and snap["snap_share"] < .25
                target_diag["target_known_snap_unknown_or_invalid"] += snap["snap_share"] is None
            diag = trace["diagnostics"]
            flags = {"with_peer_snap_below_50pct": diag["peer_snap_below_50pct"] > 0,
                     "with_peer_snap_below_25pct": diag["peer_snap_below_25pct"] > 0,
                     "with_peer_only_one_other_known": diag["peer_only_one_other_known"] > 0,
                     "with_peer_unknown_other_components": diag["peer_with_unknown_other_components"] > 0,
                     "with_peer_missing_exact_event_id": diag["peer_missing_exact_event_id"] > 0,
                     "with_peer_current_roster_proxy": diag["peer_current_roster_proxy"] > 0,
                     "with_peer_snap_unknown_or_invalid": any(diag["peer_"+x] for x in ("unknown_component", "player_exceeds_team", "nonpositive_denominator")),
                     "with_target_known_snap_below_50pct": target_diag["target_known_snap_below_50pct"] > 0,
                     "with_target_known_snap_unknown_or_invalid": target_diag["target_known_snap_unknown_or_invalid"] > 0,
                     "with_target_unknown_category_values": binding["unknown_components"] > 0,
                     "with_multiple_players_from_same_game": diag["multi_player_same_game_groups"] > 0,
                     "neutral_no_qualifying_evidence": trace["calculated"]["neutral_reason"] is not None}
            per_category[key]["target_forecasts"] += 1
            per_category[key].update({k: int(v) for k, v in flags.items()})
            all_target_flags.update({k: int(v) for k, v in flags.items()})
            target_record = {"player_id": pid, "player": player["name"], "season": season,
                "week": forecast_week, "team": player["team"], "opponent": player["opp"], "position": player["pos"],
                "category": key, "forecast_base_source": source, "base": base, "factor": prop["mf"],
                "forecast": prop["adj"], "peer_player_games": trace["n"],
                "peer_distinct_games": trace["calculated"]["distinct_game_count"],
                "target_known_history": len(known), "target_unknown_history": binding["unknown_components"],
                **{k: diag[k] for k in ("peer_snap_below_50pct", "peer_snap_below_25pct", "peer_only_one_other_known",
                    "peer_with_unknown_other_components", "peer_missing_exact_event_id", "peer_current_roster_proxy",
                    "peer_unknown_component", "peer_player_exceeds_team", "peer_nonpositive_denominator")},
                **{k: target_diag[k] for k in ("target_known_snap_below_50pct", "target_known_snap_below_25pct",
                    "target_known_snap_unknown_or_invalid")}, "factor_trace_sha256": binding["factor_trace_sha256"],
                "factor_binding_sha256": binding_sha, "feature_manifest_sha256": desc["feature_input"]["sha256"],
                "cutoff_utc": bundle["cutoff"], "current_typed_top_pick_sides": "|".join(selected_by_case.get((pid, key), [])),
                "audit_flags_are_not_injury_diagnoses": True}
            target_rows.append(target_record)
            uses = []
            if pid == "12508" and any(r["w"] == 2 for r in known):
                uses.append({"involvement": "TARGET_KNOWN_HISTORY", "source_player_id": "12508",
                             "source_season": 2026, "source_week": 2, "value": next(r["v"] for r in known if r["w"] == 2)})
            for peer in trace["included"]:
                if peer["player_id"] == "12508" and peer["season"] == 2026 and peer["week"] == 2:
                    uses.append({"involvement": "PEER_ACTUAL", "source_player_id": "12508", "source_season": 2026,
                                 "source_week": 2, "value": peer["actual"], "other_average": peer["other_average"]})
                for other in peer["other_games"]:
                    other_pid, other_i = other["observation_ref"]
                    other_row = peer_history[other_pid][other_i]
                    if other_pid == "12508" and other_row["season"] == 2026 and other_row["week"] == 2:
                        uses.append({"involvement": "PEER_OTHER_GAME_REFERENCE", "source_player_id": "12508",
                                     "source_season": 2026, "source_week": 2, "value": other["value"],
                                     "peer_matchup_week": peer["week"], "peer_actual": peer["actual"],
                                     "peer_other_average": peer["other_average"]})
            if uses:
                dart_exposures.append({**target_record, "involvements": uses,
                    "meaning": "This current forecast's retained calculation uses Dart W2. It is not a count of erroneous factors, changed forecasts, or recommendations."})
    check(len(used_binding_shas) == len(set(used_binding_shas)), "DUPLICATE_USED_TARGET_BINDING")
    check(set(used_binding_shas) == set(bundle["target_bindings"]), "UNCONSUMED_TARGET_BINDING")

    peer_rows = sorted(unique_peer_uses.values(), key=lambda r: (r["category"], r["week"], r["player_id"]))
    for row in peer_rows:
        row["player"] = by_id.get(row["player_id"], {}).get("name", "NAME_NOT_IN_CURRENT_BOARD")
    peer_summary = Counter()
    for row in peer_rows:
        peer_summary["unique_player_week_category_observations"] += 1
        peer_summary["snap_below_50pct"] += row["snap_share"] is not None and row["snap_share"] < .5
        peer_summary["snap_below_25pct"] += row["snap_share"] is not None and row["snap_share"] < .25
        peer_summary["snap_unknown_or_invalid"] += row["snap_share"] is None
        peer_summary["only_one_other_known"] += row["other_known"] == 1
        peer_summary["unknown_other_components"] += row["other_unknown"] > 0
        peer_summary["current_roster_proxy"] += row["membership_basis"] == "CURRENT_ROSTER_PROXY_NOT_HISTORICAL_AUTHENTICATION"
    native_changes = []
    for week, rows in weeks.items():
        for pid, entry in rows.items():
            original = native[week].get(pid, {}).get("stats", {})
            for key in categories:
                before, after = stat(key, original), stat(key, entry["stats"])
                if before != after:
                    native_changes.append({"player_id": pid, "week": week, "category": key,
                                           "native_value": before, "derived_value": after})
    example = {}
    mahomes = next((r for r in target_rows if r["player_id"] == "4046" and r["category"] == "pass_yd"), None)
    if mahomes:
        trace = derived_trace[mahomes["factor_trace_sha256"]]
        example = {"target": mahomes, "calculation": trace["calculated"],
                   "included": trace["included"], "Dart_retained_history": [], "Winston_same_game": {}}
        for row in target_history.get("12508", []):
            example["Dart_retained_history"].append({"week": row["week"], "opponent": row["opponent"],
                **{k: row["stats"].get(k) for k in ("pass_yd", "pass_att", "off_snp", "tm_off_snp")}})
        winston = weeks.get(2, {}).get("2306", {}).get("stats", {})
        example["Winston_same_game"] = {k: winston.get(k) for k in ("pass_yd", "pass_att", "off_snp", "tm_off_snp")}
        example["injury_exit_evidence"] = "Exit reason is not adjudicated by this factor checker. Use separately retained official exit evidence; snap counts alone are not an exit-reason source."

    summary = {"schema_version": "website-factor-audit-target-identity-v2",
        "status": "PASS_WITH_SCOPE_LIMITATIONS" if not mismatches else "FAIL",
        "source_commit": ref, "board_sha256": hashlib.sha256(board_bytes).hexdigest(),
        "season": season, "week": forecast_week, "board_generated_at": board.get("generated_at"),
        "forecast_cutoff_utc": bundle["cutoff"], "audited_at_utc": datetime.now(timezone.utc).isoformat(),
        "unique_factor_traces": len(derived_trace), "current_numeric_targets": len(target_rows),
        "matched_current_forecasts": len(target_rows) if not mismatches else None,
        "target_trace_identities_checked": len(target_rows), "distinct_peer_observations_missing_event_id": sum(not row["event_id"] for row in peer_rows), "target_bindings": len(bundle["target_bindings"]), "input_graph_files_hash_checked": len(reader.checked),
        "input_graph_count_definition": "12 native + 12 derived weekly snapshots + 1 feature manifest + 1 factor bundle = 26. The separate typed ranking is additionally hash checked.",
        "typed_ranking_sha256": ranking_pointer["sha256"],
        "typed_ranking_pointer_sha256": hashlib.sha256(ranking_pointer_bytes).hexdigest(),
        "typed_ranking_selection_count": sum(len(v) for v in ranking["picks"].values()),
        "retained_weekly_pairs": len(weeks), "input_graph_physical_bytes": sum(v["bytes"] for v in reader.checked.values()),
        "mismatches": len(mismatches), "cohort_observations_by_role_basis": dict(Counter(
            r["membership_basis"] for rows in peer_history.values() for r in rows)),
        "membership_exclusions": expected_exclusion_counts, "diagnostic_target_flags": dict(all_target_flags),
        "per_category": dict(per_category), "unique_peer_observation_diagnostics": dict(peer_summary),
        "serialization_diagnostic": dict(trace_counts),
        "native_to_derived_category_change_counts": dict(Counter(r["category"] for r in native_changes)),
        "forecast_base_sources": dict(Counter(r["forecast_base_source"] for r in target_rows)),
        "Dart_W2_exposure": {"current_target_forecasts": len(dart_exposures),
                             "current_typed_top_pick_forecasts": sum(bool(r["current_typed_top_pick_sides"]) for r in dart_exposures),
                             "by_category": dict(Counter(r["category"] for r in dart_exposures)),
                             "involvement_instances": dict(Counter(u["involvement"] for r in dart_exposures for u in r["involvements"]))},
        "production_scoring_contract_sha256": hashlib.sha256(scoring_source).hexdigest(),
        "scoring_scope": "Pinned production scoring/presence contract reused; factor and cohort construction independently implemented.",
        "threshold_scope": "Below 50%/25% reported offensive snap share are descriptive review flags, not universal invalidity, removal rules, injury labels, or proof of model error. Rotational RB/WR/TE roles can legitimately have low shares. The 1,499-row board includes backups and is not the Top-Pick-eligible population.",
        "claims_not_established": ["External source truth or full source-admission replay", "Complete league history",
            "Original historical event-role authentication for every record", "Injury cause from snap share",
            "Original-time reconstruction of older weeks", "Predictive superiority or optimal factor settings",
            "Calibrated probabilities or live recommendation changes"],
        "source_graph": reader.checked,
        "cost": {"cpu_seconds": time.process_time()-cpu_start, "wall_seconds": time.perf_counter()-wall_start},
        "changes_to_production": False, "new_inference": False, "new_outcome_grading": False}
    write_json(out / "factor_audit_summary.json", summary)
    write_json(out / "factor_audit_mismatches.json", mismatches)
    write_json(out / "mahomes_dart_example.json", example)
    write_json(out / "native_to_feature_changes.json", native_changes)
    write_json(out / "current_target_factor_audit.json", target_rows)
    write_json(out / "dart_w2_current_forecast_exposure.json", dart_exposures)
    write_csv(out / "current_target_factor_audit.csv", target_rows)
    write_csv(out / "unique_factor_diagnostics.csv", factor_rows)
    write_csv(out / "unique_included_peer_diagnostics.csv", peer_rows)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="Existing local clone with the pinned commit and objects")
    parser.add_argument("--ref", default=DEFAULT_REF, help="Full immutable source commit SHA")
    parser.add_argument("--out", required=True, help="Audit output directory outside the source repository")
    args = parser.parse_args()
    result = audit(args.repo, args.ref, args.out)
    print(json.dumps({k: result[k] for k in ("status", "source_commit", "season", "week", "unique_factor_traces",
        "current_numeric_targets", "input_graph_files_hash_checked", "mismatches", "diagnostic_target_flags", "cost")}, indent=2))
    raise SystemExit(0 if result["mismatches"] == 0 else 1)


if __name__ == "__main__":
    main()
