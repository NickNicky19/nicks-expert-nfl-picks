"""Read-only W14 reconciliation. Derive append-only, per-edition receipts.

Read from a full checkout of the historical Git objects. On partial clones,
--dec13-board can point at the exact public week.json at PRIOR. An optional
--admission accepts the independently pinned Website grading ledger.
No source fetches, selection, fits, feature writes or changes to live data.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess

import weekly_comparison_v1 as w
from matchup_strength_study_v1 import (alpha_forecast, alpha_factor, paired_game_uncertainty,
                                      paired_policy_uncertainty)

CURRENT = "c7708345b171184cc67788d40654d5c0f97aef48"
PRIOR = "22000d7e443de5324039776158a1d78f96d765f3"
ISSUED = "a00124a8e98b3ffd0fb47984a289aa9b22ee9b63"
LAB = "157ba3d3aea7e5db012ac3e5c3063a36a4fc8328"
PACKET = "output/data/weekly-comparison-v1/2026/w14/"
REFERENCE = "7f56d52e71093ad1412bf6331d0e8cf2d3467319f534dfc119ba4a261c7b964c"
ADMISSION = "ca02aeadd2655abc7af78bc66ef647989f69b60b5c06cf65cf3a124c9257a7b9"
RECEIPTS = {
    PRIOR: ("4e31cc7e9f8cdedc8d778fdb106b1b9a800a3ab1be75ef39da07a13f5d210c10",
            "ce67e53d6221bbdb031f8e4583def68e8734795f0b2f9ffe967bce54e31f33bd"),
    CURRENT: ("282840170a9cf818cbeac53d3016df48c290dbfe8e415f134d8f326f376ef380",
              "a2accc089d5f25f241650f6932eaca6ad8a4ae345cb266440878b4bc88cfd5ce"),
}
CATS = w.CATEGORIES[:10]
SIDES = ("over", "under")
STATES = ("hit", "miss", "push", "unknown", "dnp", "pending_game")
require = w.require


def git(*args):
    return subprocess.check_output(["git", *args], cwd=w.ROOT,
                                   env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\x00" + raw).hexdigest()


def reopen(ref, path, digest=None, override=None):
    """Never silently read the moving worktree instead of the cited source."""
    obj = git("rev-parse", ref + ":" + path).decode().strip()
    file = Path(override) if override else w.ROOT / path
    data = file.read_bytes() if file.is_file() else b""
    if git_blob(data) != obj and not override:
        data = git("cat-file", "blob", obj)
    require(git_blob(data) == obj and (digest is None or w.sha(data) == digest),
            f"Source mismatch {ref}:{path}")
    return json.loads(data), w.sha(data)


def key(row):
    return row["game_id"], row["player_id"], row.get("category", row.get("key"))


def selected(row):
    return (*key(row), row["direction"], row["line_from"], row["line"], row["adj"])


def forecasts():
    packet, _ = reopen(ISSUED, PACKET + "REFERENCE.json", REFERENCE)
    require(packet["lane"] == "LATE_ORIGIN_SHADOW" and packet["actual_owner_packets"] == ["Website"]
            and (packet["season"], packet["week"]) == (2026, 14), "Origin changed")
    board, ranking, shadow = (reopen(ISSUED, b["path"], b["sha256"])[0] for b in
                              (packet["board"], packet["ranking"], packet["strength_shadow"]))
    require(shadow["shared_board"] == packet["board"] and ranking["picks"] == packet["selection"]
            and [a["alpha"] for a in shadow["arms"]] == [0, .5, 1], "Edition conflict")
    require(packet["first_six"]["legs"] == packet["selection"]["under"][:6], "First-six conflict")
    targets = [r for r in packet["rows"] if r["native_category"] in CATS]
    positions = {(r["game_id"], r["player_id"], r["native_category"]): i for i, r in enumerate(targets)}
    require(len(positions) == len(targets), "Duplicate numerical opportunity")
    for arm in shadow["arms"]:
        issued = {key(p): p for p in arm["points"]}
        require(positions.keys() == issued.keys() and len(issued) == len(arm["points"]), "Arm population")
        for k, p in issued.items():
            r = targets[positions[k]]
            require(r["available"] and p["available"] and p["exact_base"] == r["exact_base"]
                    and p["base_source"] == r["base_source"] and p["control_factor"] == r["mf"]
                    and p["factor"] == alpha_factor(r["mf"], arm["alpha"])
                    and p["point"] == alpha_forecast(r["exact_base"], r["mf"], arm["alpha"])
                    and p["original_control_point"] == r["forecast_value"]
                    and (arm["alpha"] != 1 or p["point"] == r["forecast_value"])
                    and (r["base_source"] != "provider_projection" or r["raw_provider"] == r["exact_base"]),
                    f"Frozen point mismatch {k}")
        for side in SIDES:
            picks = arm["ranking"]["picks"][side]
            require(len({p["player_id"] for p in picks}) == len(picks) <= 12, "Capacity or duplicate")
            if arm["alpha"] == 1:
                require(list(map(selected, picks)) == list(map(selected, packet["selection"][side])),
                        "Full selection parity")
            for p in picks:
                r = targets[positions[key(p)]]
                require(selected(p) == (*key(p), side, r["line_from"], r["line"], issued[key(p)]["point"])
                        and w.instant(p["selected_at"]) < w.instant(r["kickoff_utc"]), "Line/point/order")
        require(arm["first_six"]["legs"] == arm["ranking"]["picks"]["under"][:6], "Changed prefix")
    return packet, board, shadow["arms"]


def partition(values, capacity=None):
    counts = Counter(values)
    require(not set(counts) - set(STATES), "Unrecognized statistical result")
    n = sum(counts.values())
    wanted = n if capacity is None else capacity
    require(wanted >= n, "Requested slots exceeded")
    decided = counts["hit"] + counts["miss"]
    return dict(requested=wanted, issued=n, unfilled=wanted-n, decided=decided,
                **{s: counts[s] for s in STATES}, rate=counts["hit"]/decided if decided else None,
                verified_venue_voids=0, venue_settlement="UNVERIFIED")


def outcome(r, board, who, stats, finals, td):
    gid, pid, cat = r["game_id"], r["player_id"], r["native_category"]
    if gid not in finals:
        return "pending_game", None
    if cat == "anytime_td":
        item = td[gid, pid]
        value = item["actual_event"]
        state = item["status"].lower()
    else:
        entry = w.grade._bound_stats(board, who, stats.get(pid), game_id=gid)
        value, state = w.grade._prop_result({"key": cat, "line": r["line"]}, "over", entry)
    if value is not None:
        return "known", int(value) if cat == "anytime_td" else value
    return ("dnp" if state == "dnp" else "unknown"), None


def overlay(old, extra):
    if not extra:
        return old
    state, value = extra["state"], extra["actual"]
    require(state in ("known", "dnp", "unknown", "pending_game")
            and (w.number(value) and extra["participation"] == "played" if state == "known" else value is None)
            and (state != "dnp" or extra["participation"] == "dnp")
            and (state == "pending_game") == (old[0] == "pending_game")
            and (old[0] == "unknown" or old == (state, value)), "Contradictory statistical revision")
    return state, value


def side_result(side, line, result):
    state, value = result
    return w.grade.result(side, value, line) if state == "known" else state


def record(rows, product):
    selected_rows = [r for r in rows if r[product]["side"]]
    return dict(opportunities=len(rows), abstained=len(rows)-len(selected_rows),
                combined=partition(r[product]["result"] for r in selected_rows),
                **{s: partition(r[product]["result"] for r in selected_rows if r[product]["side"] == s)
                   for s in SIDES})


def mean(values):
    return sum(values) / len(values) if values else None


def metrics(rows):
    errors = [x["point"]-x["actual"] for x in rows if x["state"] == "known"]
    states = Counter(x["state"] for x in rows)
    mse = mean([e*e for e in errors])
    return dict(available=len(rows), games=len({x["game_id"] for x in rows}), known=len(errors),
                unknown=states["unknown"], dnp=states["dnp"], pending_game=states["pending_game"],
                mae=mean(list(map(abs, errors))), mse=mse, rmse=math.sqrt(mse) if mse is not None else None,
                bias=mean(errors), above=sum(e > 0 for e in errors), below=sum(e < 0 for e in errors),
                exact=errors.count(0))


def evaluate(arm, refs, outcomes):
    cases, index = [], {}
    for p in arm["points"]:
        k = key(p)
        r = refs[k]
        state, actual = outcomes[k]
        row = dict(game_id=k[0], player_id=k[1], category=k[2], name=r["name"], point=p["point"],
                   base_source=p["base_source"], line=r["line"], line_from=r["line_from"], state=state,
                   actual=actual, reference_index=r["reference_index"])
        if r["line_from"] in ("dk", "sleeper") and w.number(r["line"]):
            gap = p["point"]-r["line"]
            for policy, margin in (("strict", 0), ("ordinary", w.scoring.CATEGORIES[k[2]]["lean"])):
                side = "over" if gap > margin else "under" if gap < -margin else None
                row[policy] = dict(side=side, result=side_result(side, r["line"], outcomes[k]) if side else "abstain")
        cases.append(row)
        index[k] = row
    strata = ("all", "provider_projection", "qualified_history_average")
    categories = {}
    for c in CATS:
        rows = [r for r in cases if r["category"] == c]
        offers = [r for r in rows if "strict" in r]
        categories[c] = dict(numerical={s: metrics([r for r in rows if s == "all" or r["base_source"] == s])
                                        for s in strata}, strict=record(offers, "strict"),
                             ordinary=record(offers, "ordinary"))
    lists = {}
    for side in SIDES:
        rows = []
        for order, pick in enumerate(arm["ranking"]["picks"][side], 1):
            row = index[key(pick)]
            require(row["ordinary"]["side"] == side, "Selection outside original margin")
            rows.append(dict(pick, rank=order, actual=row["actual"], name=row["name"],
                             result=row["ordinary"]["result"]))
        lists[side] = dict(rows=rows, counts=partition([x["result"] for x in rows], 12))
    legs = lists["under"]["rows"][:6]
    counts = partition([x["result"] for x in legs], 6)
    lists["first_six"] = dict(rows=legs, counts=counts,
                              ticket=("NO_TICKET" if len(legs) < 6 else "FAILED" if counts["miss"]
                                      else "ALL_HIT" if counts["hit"] == 6 else "UNRESOLVED"))
    offers = [r for r in cases if "strict" in r]
    return dict(alpha=arm["alpha"], method_id=arm["method_id"], categories=categories,
                strict=record(offers, "strict"), ordinary=record(offers, "ordinary"), lists=lists), cases


def verify_native(summary, saved):
    for cat, result in summary["categories"].items():
        actual = result["numerical"]["all"]
        n = saved["numerical"][cat]
        require((n["available"], n["decided"], n["unknown"], n["dnp"]) ==
                (actual["available"], actual["known"], actual["unknown"]+actual["pending_game"], actual["dnp"])
                and all(n[k] == actual[k] or math.isclose(n[k], actual[k], abs_tol=1e-10)
                        for k in ("mae", "rmse", "bias")), f"Numerical mismatch {cat}")
        for product, old in (("ordinary", "ordinary_margin"), ("strict", "strict_direction")):
            for side in (*SIDES, "combined"):
                cell = result[product][side]
                s = saved[old][cat][side]
                require(all(cell[k] == s[k] for k in ("hit", "miss", "push", "dnp"))
                        and cell["unknown"]+cell["pending_game"] == s["unresolved"], f"Offer mismatch {cat}")
    for side in SIDES:
        cell = summary["lists"][side]["counts"]
        s = saved["full_selection"]["top_"+side]
        require(all(cell[k] == s[k] for k in ("hit", "miss", "push", "dnp"))
                and cell["unknown"] == s["unresolved"], "Ordered selection mismatch")
    for leg, saved_leg in zip(summary["lists"]["first_six"]["rows"], saved["first_six"]["leg_results"], strict=True):
        require(all(leg[k] == saved_leg[k] for k in ("game_id", "player_id", "direction", "line", "actual"))
                and leg["key"] == saved_leg["category"]
                and ("unresolved" if leg["result"] in ("unknown", "pending_game") else leg["result"]) ==
                saved_leg["result"], "Ticket mismatch")

def price(odds):
    if not w.number(odds) or abs(odds) < 100:
        return None
    return 1 + (odds/100 if odds > 0 else -100/odds)


def probability_scores(pairs):
    known = [(p, y) for p, y in pairs if p is not None and y is not None]
    valid = all(p != 1-y for p, y in known)
    return dict(scored=len(known), brier=mean([(p-y)**2 for p, y in known]),
                log_loss=mean([-math.log(p if y else 1-p) for p, y in known]) if valid else None,
                has_infinite_log_loss=not valid)


def game_record(call, final):
    require(all(call[f] == final[f] for f in ("id", "away", "home"))
            and w.instant(call["kickoff"]) == w.instant(final["kickoff"]), "Event conflict")
    done = final["completed"] and final["state"] == "post"
    h, a = final["home_score"], final["away_score"]
    model, odds = call["ours"], call["odds"]
    p = model["home_win"]
    require(not call["ours_late"] and 0 <= p <= 1, "Unqualified game point")
    outcome = None if not done or h == a else int(h > a)
    dh, da = price(odds.get("ml_home")), price(odds.get("ml_away"))
    q = da/(da+dh) if dh and da else None
    spread, total = w.grade.gamemodel.grade(call, model, h, a) if done else (None, None)

    def outright(prob):
        if prob is None or prob == .5:
            return "abstain"
        if not done:
            return "pending_game"
        if h == a:
            return "push"
        return "hit" if (prob > .5) == bool(outcome) else "miss"

    def market(lean, line, result):
        if not lean or line is None:
            return "abstain"
        return result if done else "pending_game"

    hypothesis = None
    if q is not None:
        for home, prob, decimal_price in ((True, p, dh), (False, 1-p, da)):
            if prob*decimal_price > 1:
                require(hypothesis is None, "Multiple price positives need separate policy")
                profit = None if not done else 0 if h == a else decimal_price-1 if home == bool(outcome) else -1
                hypothesis = dict(team=call["home" if home else "away"], estimated=prob*decimal_price-1,
                                  result=profit)
    return dict(game_id=call["id"], kickoff=call["kickoff"], home=call["home"], away=call["away"],
                home_score=h if done else None, away_score=a if done else None, model=model,
                original_snapshot_odds=odds, outright=outright(p), final_home_win=outcome,
                spread=market(model["lean_spread"], odds.get("spread"), spread),
                total=market(model["lean_total"], odds.get("total"), total),
                no_vig_home=q, favorite=outright(q), hypothetical_ml=hypothesis)


def game_summary(games, results):
    rows = [game_record(g, results[g["id"]]) for g in games]
    positive = [r["hypothetical_ml"] for r in rows if r["hypothetical_ml"]]
    settled = [x for x in positive if x["result"] is not None]
    pnl = [x["result"] for x in settled]
    paired = [r for r in rows if r["no_vig_home"] is not None]
    return dict(games=rows, counts={k: dict(Counter(r[k] for r in rows))
                                    for k in ("outright", "spread", "total", "favorite")},
                model=probability_scores((r["model"]["home_win"], r["final_home_win"]) for r in paired),
                market=probability_scores((r["no_vig_home"], r["final_home_win"]) for r in paired),
                paired_quote_coverage=len(paired),
                hypothetical=dict(flagged=len(positive), final=len(settled), pending=len(positive)-len(settled),
                                  wins=sum(p > 0 for p in pnl), losses=sum(p < 0 for p in pnl),
                                  refunds=pnl.count(0), net_units=sum(pnl), net_per_unit=mean(pnl),
                                  mean_expected_final=mean([x["estimated"] for x in settled])),
                terms="American moneyline, each positive p times decimal minus one, one hypothetical unit, ties refunded",
                source_limit="Displayed snapshot only. Quote times, execution and venue settlement unknown. No spread/total prices.")


def game_export(ref, bindings, board, results, stats, finals, clock):
    """A bounded, native-only view for the Lab decoder and Multisport.

    Keep only the original, explicit fields needed for the native contract.
    Do not create an outcome row from the absence of a player or component.
    """
    roster = sorted(board["players"], key=lambda p: (p["game_id"], p["id"]))
    players = []
    reasons = Counter()
    for who in roster:
        gid, pid = who["game_id"], who["id"]
        if gid not in finals:
            reasons["pending_game"] += 1
            continue
        entry = w.grade._bound_stats(board, who, stats.get(pid), game_id=gid)
        meta = (entry or {}).get("stats", {}).get("_presence") or {}
        source = meta.get("source_context") or {}
        original = meta.get("original_row") or {}
        if (source.get("adapter") != "sleeper-week-stats-v1" or entry.get("pos") != who["pos"]
                or original.get("position") != who["pos"]):
            reasons["absent_or_identity_unsupported"] += 1
            continue
        observed = source.get("observed_at_utc")
        if not observed or not w.instant(results[gid]["kickoff"]) < w.instant(observed) <= w.instant(clock):
            reasons["source_time_unsupported"] += 1
            continue
        fields = (*CATS[:9], "gp", "off_snp")
        row = {k: who[k] for k in ("game_id", "team", "opp", "pos", "name", "home", "id")}
        row.update(st={k: original["stats"][k] for k in fields if w.number(original["stats"].get(k))},
                   presence_binding_sha256=w.digest(meta), source_observed_utc=observed)
        players.append(row)
    require(len(roster) == sum(reasons.values()) + len(players), "Export population")
    fields = ("id", "home", "away", "kickoff", "detail", "state", "completed", "home_score", "away_score")
    return dict(schema_version="website-in-season-statistical-results-v1", season=2026, week=14,
                source_revision=ref, source_committed_at=clock, input_bindings=bindings,
                game_final_time=None, game_final_time_state="UNKNOWN. Git commit is a publication bound only",
                games=[{k: g[k] for k in fields} for g in results.values()],
                players=players, roster=len(roster), excluded=dict(reasons), identity="ESPN event, Sleeper player",
                scope="Frozen Website population. Native fields only. No inferred zeros or DNP, corrections, venue settlements or PPR.",
                lab_decoder=f"NFL-matchup-context-lab@{LAB} lab/outcome_feed.py::parse_week and OutcomeBook.lookup")


def lab_readback(decoder, raw, cases, *, file_revision, source_committed_at):
    """Read-only compatibility probe for the separate Lab owner's pinned decoder.

    Supply reviewed lab.outcome_feed from LAB, not a path or untrusted loader.
    This never changes weekly_path, signs a receipt or modifies Lab history.
    For local pre-publication tests, mark file_revision LOCAL_CHECK_ONLY.
    """
    record = dict(state="FILE_PRESENT", git_blob=git_blob(raw), sha256=w.sha(raw), bytes=len(raw),
                  file_revision=file_revision, season=2026, week=14, source_committed_at=source_committed_at)
    week = decoder.parse_week(record, raw)
    book = decoder.OutcomeBook({(2026, 14): [week]})
    expected = {"known": "KNOWN", "pending_game": "NOT_FINAL", "unknown": "UNRESOLVED"}
    states = Counter()
    for row in cases:
        gid, pid, cat = key(row)
        result = book.lookup(2026, 14, gid, pid, cat, week.games[gid]["kickoff"])
        require(row["state"] in expected and expected[row["state"]] == result["state"]
                and row["actual"] == result["actual"], "Lab native readback mismatch")
        states[result["state"]] += 1
    return dict(lab=LAB, games=len(week.games), players=len(week.players), numerical=dict(states),
                bytes=len(raw), sha256=record["sha256"], revision=file_revision, recipient_admission=False)


def panel_index(ledger):
    require(ledger["purpose"] == "STATISTICAL_GRADING_ONLY" and ledger["source_head"] == CURRENT
            and ledger["revision"] == "dec14-statistical-adjudication-v1", "Grading-only ledger required")
    index = {}
    for row in ledger["cases"]:
        if row["week"] != 14:
            continue
        k = key(row)
        require(k not in index and row["season"] == 2026 and row.get("source")
                and row["revision"] == "dec14-statistical-adjudication-v1", "Invalid or duplicate adjudication")
        digest = row["trace_sha256"]
        evidence = ledger["traces"][digest]
        require(row["final"] is True and row["state"] in ("known", "dnp")
                and key(evidence) == k and w.sha(json.dumps(evidence, sort_keys=True, separators=(",", ":"),
                                                          allow_nan=False).encode()) == digest
                and evidence["source"] == row["source"]
                and evidence["source_sha256"] == ledger["sources"][row["source"]]["sha256"],
                "Unbound supplemental source")
        index[k] = row
    return index


def compare(packet, board, arms, stats, finals, verified=None, extra=None):
    players = {p["id"]: p for p in board["players"]}
    probs = w.grade_anytime_probability(packet, board, stats, finals)
    td = {(p["game_id"], p["player_id"]): p for p in probs["records"]}
    results, refs = {}, {}
    event = []
    applied = Counter()
    for i, r in enumerate(packet["rows"]):
        k = r["game_id"], r["player_id"], r["native_category"]
        require(k not in results, "Duplicate packet row")
        refs[k] = dict(r, reference_index=i)
        old = outcome(r, board, players[k[1]], stats, finals, td)
        source = (extra or {}).get(k)
        if source:
            require(source["position"] == r["position"] and source["team"] == r["team"]
                    and old[0] == "unknown", "Adjudication role, team or precedence conflict")
        results[k] = overlay(old, source)
        if old != results[k]:
            applied[results[k][0]] += 1
        if k[2] == "anytime_td":
            state, actual = results[k]
            require(actual in (0, 1, None), "Invalid event value")
            event.append(dict(reference_index=i, game_id=k[0], player_id=k[1], available=r["available"],
                              p=r["forecast_value"], state=state, actual=actual))
    available = [r for r in event if r["available"]]
    event_summary = dict(eligible=len(event), available=len(available), unavailable=len(event)-len(available),
                         states=dict(Counter(x["state"] for x in available)),
                         **probability_scores((r["p"], r["actual"]) for r in available))
    summaries, rows = [], []
    for i, arm in enumerate(arms):
        summary, cases = evaluate(arm, refs, results)
        if verified:
            verify_native(summary, verified[1]["arms"][i])
            if i == 2:
                verify_native(summary, verified[0])
                old = verified[0]["event_probability"]["anytime_td"]
                require(event_summary["scored"] == old["decided"] and event_summary["brier"] == old["brier"],
                        "Event grade mismatch")
        rows.append(cases)
        summaries.append(summary)
    def paired_inputs(cases):
        return [dict(r, prediction=r["point"], outcome=r["actual"],
                     strict_direction=r.get("strict", {}).get("side"),
                     strict_grade=r.get("strict", {}).get("result"),
                     margin_direction=r.get("ordinary", {}).get("side"),
                     ordinary_margin_grade=r.get("ordinary", {}).get("result")) for r in cases]

    control_rows = paired_inputs(rows[2])
    for candidate, group in zip(summaries[:2], rows[:2]):
        full = {key(row): row for row in rows[2]}
        require(all((r["state"], r["actual"], r["line"], r["line_from"]) ==
                    tuple(full[key(r)][k] for k in ("state", "actual", "line", "line_from")) for r in group),
                "Paired mask mismatch")
        candidate_rows = paired_inputs(group)
        candidate["versus_full"] = {"numerical": {
            cat: paired_game_uncertainty([r for r in control_rows if r["category"] == cat],
                                         [r for r in candidate_rows if r["category"] == cat])
            for cat in CATS}}
        for product in ("strict", "ordinary"):
            paired = [(r[product], full[key(r)][product]) for r in group if product in r]
            candidate["versus_full"][product] = dict(
                transitions=dict(Counter(f"{c['side'] or 'abstain'}->{r['side'] or 'abstain'}" for r, c in paired)),
                paired_decided=paired_policy_uncertainty(control_rows, candidate_rows,
                                                         product="ordinary_margin" if product == "ordinary" else product),
                control_when_also_selected=partition(c["result"] for r, c in paired if r["side"] and c["side"]),
                control_abstained=sum(bool(r["side"] and not c["side"]) for r, c in paired))
        for product in (*SIDES, "first_six"):
            picks = candidate["lists"][product]["rows"]
            control = summaries[2]["lists"][product]["rows"]
            same = lambda p: (*key(p), p["direction"], p["line"], p["line_from"])
            candidate["versus_full"][product] = dict(
                identical_bets=len(set(map(same, picks)) & set(map(same, control))),
                control_margin_on_candidate_bets=dict(Counter(full[key(p)]["ordinary"]["result"] for p in picks)))
    return dict(arms=summaries, anytime_td=event_summary, chart_ppr="UNSUPPORTED",
                changed_from_native=dict(applied), supplemental_keys_matched=len(results.keys() & (extra or {}).keys()),
                numerical_coverage=dict(Counter(r["state"] for r in rows[2]))), dict(numerical=rows, event=event)


def run(out, dec13_board=None, admission=None):
    packet, board, arms = forecasts()
    report = dict(schema_version="website-dec14-frozen-reconciliation-v1", origin=packet["origin"],
                  lane=packet["lane"], actual_owner_packets=packet["actual_owner_packets"],
                  comparison_packet_issued_at=packet["comparison_packet_issued_at"], packet_revision=ISSUED,
                  reference_sha256=REFERENCE, board=packet["board"], ranking=packet["ranking"],
                  shadow_sha256=packet["strength_shadow"]["sha256"], quote_publication="UNKNOWN",
                  primary_activation=False, W14_primary="MISSED", scoring="Known outcomes only. No venue evidence.",
                  uncertainty="One late forecast edition with incomplete outcomes. No independent week replication.",
                  editions={})
    outputs = {}
    for ref, hashes in RECEIPTS.items():
        clock = git("show", "-s", "--format=%cI", ref).decode().strip()
        saved = [reopen(ref, PACKET + kind + h + ".json", h)[0]
                 for kind, h in zip(("GRADE-", "STRENGTH-GRADE-"), hashes)]
        binding = saved[0]["input_bindings"]
        require(binding == saved[1]["input_bindings"] and binding["packet_sha256"] == REFERENCE, "Grade binding")
        current, _ = reopen(ref, binding["final_games_path"], binding["final_games_sha256"],
                            dec13_board if ref == PRIOR else None)
        old_cache = w.ROOT / "data/history-admission-v1/inputs" / (binding["native_stats_sha256"] + ".json")
        stats, _ = reopen(ref, binding["native_stats_path"], binding["native_stats_sha256"],
                          old_cache if old_cache.is_file() else None)
        results = {g["id"]: g for g in current["games"]}
        finals = {gid for gid, g in results.items() if g["completed"] and g["state"] == "post"}
        require(len(results) == len(current["games"]) == len(board["games"])
                and sorted(finals) == binding["qualified_final_games"]
                and (current["season"], current["week"]) == (2026, 14), "Outcome edition")
        label = "dec13_native" if ref == PRIOR else "dec14_native"
        summary, cases = compare(packet, board, arms, stats, finals, verified=saved)
        report["editions"][label] = dict(revision=ref, revision_clock=clock, input_bindings=binding,
                                         original_grade_hashes=hashes, native_score_parity=True,
                                         games=game_summary(board["games"], results), **summary)
        outputs[label + "_cases.json"] = cases
        if ref == CURRENT:
            archive, digest = reopen(ref, "output/data/archive/2026_w14.json")
            report["retained_game_view"] = dict(archive_sha256=digest, observed_saved_at=archive["saved_at"],
                                                 **game_summary(archive["games"], results))
            outputs["GAME_OUTCOMES_V1.json"] = game_export(ref, binding, board, results, stats, finals, clock)
            if admission:
                body = Path(admission).read_bytes()
                require(w.sha(body) == ADMISSION, "Unregistered statistical revision")
                summary, cases = compare(packet, board, arms, stats, finals, extra=panel_index(json.loads(body)))
                report["editions"]["dec14_adjudicated"] = dict(
                    parent="dec14_native", source_admission_sha256=w.sha(body), **summary)
                outputs["dec14_adjudicated_cases.json"] = cases
    report["bodies"] = {name: w.immutable(out, name, value) for name, value in outputs.items()}
    return w.immutable(out, "FROZEN_RESULTS_V1.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--dec13-board", type=Path)
    parser.add_argument("--admission", type=Path)
    args = parser.parse_args()
    print(run(args.out, args.dec13_board, args.admission))
