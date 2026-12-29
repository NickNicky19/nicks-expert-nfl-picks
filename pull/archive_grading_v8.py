"""Statistical archive replay only. Never feed production features or training."""
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
from collections import Counter

import scoring
from grade import (INT_INDEX_SHA256, INT_OUTCOME_VERSION, RESULTS, _bound_stats,
                   _number, _prop_result, combine_tallies, grade_games, participation,
                   result, tally, verified_int_outcomes)

GRADING_VERSION = "archive-statistical-only-v8-20261229"
ACCOUNTING_VERSION = "issued-selection-accounting-v1"
ADJUDICATION_VERSION = "dec14-statistical-adjudication-v1"
ADJUDICATION_SHA256 = "ca02aeadd2655abc7af78bc66ef647989f69b60b5c06cf65cf3a124c9257a7b9"


@lru_cache(maxsize=1)
def supplemental_outcomes():
    """Frozen final statistical findings only. No roster, cache or feature writes."""
    path = Path(__file__).with_name("dec14_adjudication_v1.json")
    raw = path.read_bytes()
    if path.is_symlink() or hashlib.sha256(raw).hexdigest() != ADJUDICATION_SHA256:
        raise ValueError("ADJUDICATION_BINDING")
    ledger = json.loads(raw)
    if (ledger["revision"] != ADJUDICATION_VERSION or ledger["purpose"] != "STATISTICAL_GRADING_ONLY"
            or ledger["source_head"] != "c7708345b171184cc67788d40654d5c0f97aef48"):
        raise ValueError("ADJUDICATION_VERSION")
    cases = {}
    for item in ledger["cases"]:
        key = tuple(item[k] for k in ("season", "week", "game_id", "player_id", "category"))
        if (key in cases or item["final"] is not True or item["season"] != 2026
                or not 4 <= item["week"] <= 14 or item["state"] not in ("known", "dnp")
                or not item["source"] or not re.fullmatch("[0-9a-f]{64}", item["trace_sha256"])):
            raise ValueError("ADJUDICATION_CASE")
        trace = ledger["traces"][item["trace_sha256"]]
        raw_trace = json.dumps(trace, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        if (hashlib.sha256(raw_trace).hexdigest() != item["trace_sha256"]
                or any(trace[k] != item[k] for k in ("player_id", "game_id", "category", "source"))
                or trace["source_sha256"] != ledger["sources"][item["source"]]["sha256"]
                or item["revision"] != ADJUDICATION_VERSION
                or not trace["event"].startswith(f"2026_{item['week']:02d}_")):
            raise ValueError("ADJUDICATION_TRACE")
        if item["state"] == "known":
            _number(item["actual"])
            evidence = trace["evidence"]
            actual = (scoring.anytime_td_event(evidence)["value"] if item["category"] == "anytime_td"
                      else scoring.stat_value(item["category"], evidence))
            if item["participation"] != "played" or actual != item["actual"]:
                raise ValueError("ADJUDICATION_STATISTIC")
        elif (item["actual"] is not None or item["participation"] != "dnp"
              or trace["evidence"] != {"didNotPlay": True, "period": 0}):
            raise ValueError("DNP_WITHOUT_EXPLICIT_EVENT_EVIDENCE")
        cases[key] = dict(item, observation=trace["evidence"])
    return cases



RECHECK_VERSION = "dec29-grade-only-v1"
RECHECK_SHA256 = "a606e617426f505351427267193a844bdd56793479172131ddbf7fb915cd697b"


@lru_cache(maxsize=1)
def _grade_only_revision():
    """Replay retained adjudications. Never call from forecasting or learning."""
    path = Path(__file__).with_name("dec29_grade_only_v1.json")
    raw = path.read_bytes()
    if path.is_symlink() or hashlib.sha256(raw).hexdigest() != RECHECK_SHA256:
        raise ValueError("RECHECK_BINDING")
    ledger = json.loads(raw)
    if ledger["revision"] != RECHECK_VERSION or ledger["purpose"] != "STATISTICAL_GRADING_ONLY":
        raise ValueError("RECHECK_VERSION")
    facts = dict(supplemental_outcomes())
    for item in ledger["cases"]:
        key = tuple(item[k] for k in ("season", "week", "game_id", "player_id", "category"))
        src = item["source"]
        if (key in facts or key[0] != 2026 or not 14 <= key[1] <= 16
                or not item["event"].startswith(f"2026_{key[1]:02d}_")
                or src not in ledger["sources"] or not item["gsis"] or not item["pfr"] or not item["espn"]):
            raise ValueError("RECHECK_IDENTITY")
        evidence = item["observation"]
        if item["state"] == "dnp":
            if (item["actual"] is not None or item["off_snaps"] is not None
                    or not src.startswith("event" + key[2] + "-")
                    or evidence.get("didNotPlay") is not True or evidence.get("period") != 0):
                raise ValueError("RECHECK_DNP")
        elif (item["state"] != "known" or _number(item["off_snaps"]) <= 0
              or src not in ("stats.csv", "log" + item["espn"] + ".json")
              or _number(item["actual"]) != scoring.stat_value(key[-1], evidence)):
            raise ValueError("RECHECK_VALUE")
        facts[key] = item
    return ledger["archives"], facts


def retained_supplements(week, archive_sha256):
    archives, facts = _grade_only_revision()
    if archive_sha256 != archives[str(week)]:
        raise ValueError("RECHECK_ARCHIVE_CHANGED")
    return {k: v for k, v in facts.items() if k[1] == week}


def account(counts, pending=0, capacity=None, void=0):
    """Partition issued slots. DNP never asserts a venue void."""
    issued = sum(counts[k] for k in RESULTS) + pending + void
    if capacity is None:
        capacity = issued
    if issued > capacity:
        raise ValueError("ISSUED_EXCEEDS_CAPACITY")
    return dict(counts, requested=capacity, issued=issued, pending_game=pending,
                missing_outcome=counts["unresolved"], void=void, unfilled=capacity-issued)


def issued_tally(results):
    rows = list(results)
    return account(tally(x for x in rows if x != "pending_game"), rows.count("pending_game"))


def aggregate_slots(tallies):
    rows = list(tallies)
    counts = combine_tallies(rows)
    pending = sum(r.get("pending_game", 0) for r in rows)
    void = sum(r.get("void", 0) for r in rows)
    return account(counts, pending, sum(counts[k] for k in RESULTS) + pending + void
                   + sum(r.get("unfilled", 0) for r in rows), void)


def grade_week(archive, stats, final_games, verified_int=None, *, supplements=None):
    """None explicitly means all final; a set means only those confirmed final."""
    players = {(p["game_id"], p["id"]): p for p in archive["players"]}
    if len(players) != len(archive["players"]):
        raise ValueError("DUPLICATE_ARCHIVED_PLAYER_GAME")
    done = lambda gid: final_games is None or gid in final_games
    out = {"season": archive["season"], "week": archive["week"], "grading_version": GRADING_VERSION,
           "selection_accounting_version": ACCOUNTING_VERSION}
    verified_int = verified_int or {}
    supplements = supplements or {}
    applied, conflicts = set(), set()

    def adjudicate(who, prop, side, entry):
        gid, pid = who["game_id"], who["id"]
        bound_int = verified_int.get((gid, pid)) if prop["key"] == "pass_int" else None
        value, outcome = _prop_result(prop, side, entry, bound_int)
        key = (archive["season"], archive["week"], gid, pid, prop["key"])
        fact = supplements.get(key)
        if not fact:
            return value, outcome
        # Do not rely on an invalid native identity or an inferred zero. The
        # supplement must bind to the original event even when stats are absent.
        if ((stats.get(pid) and entry is None) or fact["team"] != who.get("team") or fact["position"] != who.get("pos")
                or fact.get("opponent", who.get("opp")) != who.get("opp")
                or _bound_stats(archive, who, {}) is None):
            conflicts.add(key)
            return value, outcome
        dnp = fact["state"] == "dnp"
        status = participation(entry)
        stats_fields = (entry or {}).get("stats") or {}
        conflicting_dnp = (status == "played" or set(stats_fields) - {"_presence", "tm_off_snp"}
                           or ((entry or {}).get("participation_status") and status != "dnp"))
        # Preserve known components even if their combined total was missing.
        observation = fact.get("observation", {})
        invalid = stats_fields.get("_presence", {}).get("invalid_fields", [])
        contradiction = not dnp and any(
            field in invalid or stats_fields.get(field) not in (None, observed)
            for field, observed in observation.items())
        if (contradiction or (dnp and conflicting_dnp) or (not dnp and status != "played")
                or (value is not None and value != fact["actual"])):
            conflicts.add(key)
            return value, outcome
        if outcome != "unresolved":
            return value, outcome
        applied.add(key)
        return (None, "dnp") if dnp else (fact["actual"], result(side, fact["actual"], prop["line"]))

    for side in ("over", "under"):
        graded, pending = [], []
        for rank, p in enumerate(archive["picks"].get(side, []), 1):
            who = players.get((p["game_id"], p["player_id"]))
            if not done(p["game_id"]):
                value, outcome = None, "pending_game"
            elif not who or who.get("late") or p.get("line_from") not in ("dk", "sleeper"):
                value, outcome = None, "unresolved"
            else:
                entry = _bound_stats(archive, who, stats.get(p["player_id"]), game_id=p["game_id"])
                value, outcome = adjudicate(who, p, side, entry)
            (pending if outcome == "pending_game" else graded).append({
                "rank": rank, "player_id": p["player_id"], "game_id": p["game_id"],
                "name": (who or {}).get("name", p["player_id"]),
                "key": p["key"], "line": p["line"], "line_from": p.get("line_from"),
                "proj": p.get("proj"), "adj": p.get("adj"),
                "decision_projection": p.get("adj"), "direction": side,
                "actual": value, "result": outcome,
                "settlement_status": "STATISTICAL_ONLY_NOT_VENUE_VERIFIED",
            })
        counts = account(tally(g["result"] for g in graded), len(pending), 12)
        out[f"top_{side}"] = dict(counts, picks=graded, pending_picks=pending)

    lean_results, by_cat, by_venue = [], {}, {}
    real_results = []
    ppr_errors, adjusted_errors, bias = [], [], []
    match = {"soft": [], "neutral": [], "tough": []}
    for p in archive["players"]:
        if p.get("late"):
            continue
        final = done(p["game_id"])
        entry = _bound_stats(archive, p, stats.get(p["id"])) if final else None
        for prop in p["props"]:
            venue, side = prop.get("line_from"), prop.get("lean")
            if side and venue in ("dk", "sleeper") and prop["key"] != "anytime_td":
                outcome = adjudicate(p, prop, side, entry)[1] if final else "pending_game"
                lean_results.append(outcome)
                by_cat.setdefault(prop["key"], []).append(outcome)
                by_venue.setdefault(venue, []).append(outcome)
                real_results.append((side, outcome))
        if participation(entry) != "played":
            continue
        points = scoring.ppr_points(entry["stats"])
        fpts = next((x for x in p["props"] if x["key"] == "fpts" and x.get("adj") is not None and x.get("source") == "model"), None)
        if points is not None and p.get("proj_ppr") is not None and fpts:
            raw = _number(p["proj_ppr"])
            adj = _number(fpts["adj"])
            ppr_errors.append(abs(raw - points))
            adjusted_errors.append(abs(adj - points))
            bias.append(raw - points)
            label = p.get("matchup")
            if label in match:
                match[label].append(points - raw)
    if supplements:
        out["adjudication"] = dict(version=ADJUDICATION_VERSION, sha256=ADJUDICATION_SHA256,
                                    applied=sorted(applied), conflicts=sorted(conflicts))
    out["leans"] = {**issued_tally(lean_results), "by_category": {k: issued_tally(v) for k, v in sorted(by_cat.items())}}
    out["by_venue"] = {k: issued_tally(v) for k, v in sorted(by_venue.items())}
    # Compatibility alias: historically this key included both real-line sources.
    out["dk_leans"] = {side: issued_tally(r for d, r in real_results if d == side) for side in ("over", "under")}
    out["dk_leans_scope"] = "all_real_line_sources_use_by_venue_for_book_breakdown"
    n = len(ppr_errors)
    out["ppr"] = {
        "n": n,
        "proj_mae": round(statistics.mean(ppr_errors), 2) if n else None,
        "average_mae": round(statistics.mean(adjusted_errors), 2) if n else None,
        "adjusted_mae": round(statistics.mean(adjusted_errors), 2) if n else None,
        "proj_bias": round(statistics.mean(bias), 2) if n else None,
        "sums": {"raw_abs": sum(ppr_errors), "adjusted_abs": sum(adjusted_errors), "bias": sum(bias)},
    }
    out["matchup"] = {k: {"n": len(v), "vs_line": round(statistics.mean(v), 2) if v else None} for k, v in match.items()}
    ids = {g["id"] for g in archive.get("games", [])} or {p["game_id"] for p in archive["players"]}
    all_final = final_games is None or (bool(ids) and ids <= set(final_games))
    out["games_complete"] = all_final
    out["statistics_complete"] = (all_final and not conflicts and out["leans"]["unresolved"] == 0
                                  and not out["leans"]["pending_game"]
                                  and all(not out[f"top_{s}"]["unresolved"] and not out[f"top_{s}"]["pending_game"]
                                          for s in ("over", "under")))
    out["complete"] = out["statistics_complete"]
    return out


def combine(weeks):
    total = {"weeks": len(weeks)}
    for side in ("over", "under"):
        total[f"top_{side}"] = aggregate_slots(w[f"top_{side}"] for w in weeks)
    total["leans"] = aggregate_slots(w["leans"] for w in weeks)
    cats = sorted({k for w in weeks for k in w["leans"]["by_category"]})
    total["leans"]["by_category"] = {k: aggregate_slots(w["leans"]["by_category"].get(k, {}) for w in weeks) for k in cats}
    venues = sorted({k for w in weeks for k in w.get("by_venue", {})})
    total["by_venue"] = {k: aggregate_slots(w.get("by_venue", {}).get(k, {}) for w in weeks) for k in venues}
    total["dk_leans"] = {s: aggregate_slots(w.get("dk_leans", {}).get(s, {}) for w in weeks) for s in ("over", "under")}
    total["games"] = {k: combine_tallies(w.get("games", {}).get(k, {}) for w in weeks) for k in ("spread", "total")}
    n = sum(w["ppr"]["n"] for w in weeks)
    def error_mean(key, fallback):
        summed = sum(w["ppr"].get("sums", {}).get(key, (w["ppr"].get(fallback) or 0) * w["ppr"]["n"]) for w in weeks)
        return round(summed / n, 2) if n else None
    total["ppr"] = {"n": n, "proj_mae": error_mean("raw_abs", "proj_mae"),
                    "average_mae": error_mean("adjusted_abs", "average_mae"),
                    "adjusted_mae": error_mean("adjusted_abs", "average_mae"), "proj_bias": error_mean("bias", "proj_bias")}
    total["matchup"] = {}
    for k in ("soft", "neutral", "tough"):
        count = sum(w["matchup"][k]["n"] for w in weeks)
        total["matchup"][k] = {"n": count, "vs_line": round(sum((w["matchup"][k]["vs_line"] or 0) * w["matchup"][k]["n"] for w in weeks) / count, 2) if count else None}
    return total


def grade_all(archive_dir, stats_for, current, final_games, scores_for=None):
    weeks = []
    for path in sorted(archive_dir.glob("*.json")):
        raw = path.read_bytes()
        archive = json.loads(raw)
        key = (archive["season"], archive["week"])
        stats = stats_for(*key) or {}
        scores = scores_for(*key) if scores_for else {}
        # Older week does not imply every game is final (postponements exist).
        finals = final_games if key == current else set(scores)
        verified = None
        canonical_archive = Path(__file__).resolve().parents[1] / "output/data/archive"
        if archive_dir.resolve() == canonical_archive.resolve() and archive["season"] == 2026 and 4 <= archive["week"] <= 9:
            digest = hashlib.sha256(raw).hexdigest()
            registry = verified_int_outcomes()
            if digest not in registry:
                raise ValueError("VERIFIED_INT_ARCHIVE_CHANGED")
            verified = registry[digest]
        # Restrict the supplement to Website retained archives and confirmed finals.
        facts = None
        if (archive_dir.resolve() == canonical_archive.resolve() and archive["season"] == 2026
                and 4 <= archive["week"] <= 16):
            facts = retained_supplements(archive["week"], hashlib.sha256(raw).hexdigest())
        week = grade_week(archive, stats, finals, verified, supplements=facts)
        if facts:
            week["adjudication"].update(recheck_version=RECHECK_VERSION, recheck_sha256=RECHECK_SHA256)
        if verified:
            week["verified_pass_int"] = {"outcome_version": INT_OUTCOME_VERSION, "player_games": len(verified), "index_sha256": INT_INDEX_SHA256}
        if scores_for:
            week["games"] = grade_games(archive, scores)
        weeks.append(week)
    weeks.sort(key=lambda w: (w["season"], w["week"]), reverse=True)
    return {"grading_version": GRADING_VERSION,
            "selection_accounting_version": ACCOUNTING_VERSION,
            "outcomes_collected_at": datetime.now(timezone.utc).isoformat(),
            "settlement_status": "STATISTICAL_ONLY_NOT_VENUE_VERIFIED",
            "provenance_note": "Historical regrades are not new prospective predictions.",
            "cumulative": combine(weeks), "weeks": weeks}
