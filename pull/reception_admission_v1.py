"""Current-use reception history from retained final ESPN receiving tables.

The earlier passing contract is not receiving authority. Reopen the index,
the direct-ID bridge and all 63 event bodies and validate REC independently.
No sparse zeros, source fetches, missing role inference or grading overrides.
"""
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

import history_admission_v1 as hist
import scoring


VERSION = "verified-reception-history-v1"
# Conservative first complete local revalidation. Never original publication.
FIRST_CHECK = "2026-12-26T22:04:08.395475+00:00"
CORPUS = "02750b353e76aba0547ee8d38ce1a87301eba49c6162da1d4d62b5998bb7a274"
ROLES = {"RB", "TE", "WR"}


def _require(ok, name):
    if not ok:
        raise ValueError("REC_HISTORY_" + name)


def _cell(group, row, label, key):
    labels, keys, values = group["labels"], group["keys"], row["stats"]
    _require(len(labels) == len(keys) == len(values) and labels.count(label) == keys.count(key) == 1,
             "FIELD_SCHEMA")
    i = labels.index(label)
    value = values[i]
    _require(keys[i] == key and isinstance(value, str) and re.fullmatch(r"0|[1-9]\d*", value),
             "EXPLICIT_COUNT_REQUIRED")
    return i, int(value)


def _table(groups, name):
    tables = [g for g in groups if g["name"] == name]
    _require(len(tables) == 1, "TABLE")
    return groups.index(tables[0]), tables[0]


def _extract(game, gid, ref, ids, roster_ref, period):
    header = game["header"]
    _require(header["id"] == gid and header["season"]["type"] == 2
             and (header["season"]["year"], header["week"]) == period[:2]
             and len(header["competitions"]) == 1, "EVENT")
    comp = header["competitions"][0]
    status = comp["status"]["type"]
    sides = [hist.team(p["team"]["abbreviation"]) for p in comp["competitors"]]
    _require(comp["id"] == gid and status["completed"] is True and status["state"] == "post"
             and re.fullmatch(r"Final(?:/\d*OT)?", status["detail"])
             and hist.clock(comp["date"]) == hist.clock(period[2]) < hist.clock(ref["observed_at_UTC"])
             and len(sides) == len(set(sides)) == 2 and set(sides) == set(period[3]), "FINAL")
    boxes = game["boxscore"]["players"]
    _require(sorted(hist.team(b["team"]["abbreviation"]) for b in boxes) == sorted(sides), "TEAM")
    seen = set()
    for ti, box in enumerate(boxes):
        own = hist.team(box["team"]["abbreviation"])
        opp = next(t for t in sides if t != own)
        gi, receiving = _table(box["statistics"], "receiving")
        _, passing = _table(box["statistics"], "passing")
        rows = receiving["athletes"]
        cells = [_cell(receiving, a, "REC", "receptions") for a in rows]
        _, total = _cell(receiving, {"stats": receiving["totals"]}, "REC", "receptions")
        _require(passing["keys"][0] == "completions/passingAttempts"
                 and re.fullmatch(r"\d+/\d+", passing["totals"][0])
                 and total == sum(count for _, count in cells) == int(passing["totals"][0].split("/")[0]),
                 "TEAM_TOTAL")
        for ai, (athlete, (ri, value)) in enumerate(zip(rows, cells)):
            aid = athlete["athlete"]["id"]
            _require(isinstance(aid, str) and aid.isdigit() and aid not in seen, "ATHLETE")
            seen.add(aid)
            ci, targets = _cell(receiving, athlete, "TGTS", "receivingTargets")
            _require(0 <= value <= targets and targets > 0, "TARGETS")
            matched = ids.get(aid, [])
            if len(matched) != 1:
                yield None, value
                continue
            pid = matched[0]
            base = f"/boxscore/players/{ti}/statistics/{gi}/athletes/{ai}/stats/"
            yield {
                "season": period[0], "season_type": "regular", "week": period[1], "event_id": gid,
                "player_id": pid, "espn_id": aid, "team": own, "opponent": opp, "statistic": "rec",
                "value": value, "source_field": "receiving.REC", "source_pointer": base + str(ri),
                "targets": targets, "targets_pointer": base + str(ci), "kickoff_utc": comp["date"],
                "source_observed_at": ref["observed_at_UTC"], "source_raw_sha256": ref["raw_SHA256"],
                "identity_pointer": f"/{pid}/espn_id", "identity_observed_at": roster_ref["observed_at_UTC"],
                "identity_raw_sha256": roster_ref["raw_SHA256"],
            }, value


def load_retained_rec_observations():
    path = Path(hist.__file__).resolve().parents[1] / hist.INDEX_PATH
    _require(path.is_file() and not path.is_symlink() and path.stat().st_size < 8 << 20, "INDEX")
    raw = path.read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == hist.INDEX_SHA256, "INDEX_HASH")
    index = json.loads(raw)
    roster = index["identity_sources"]["sleeper"]
    ids = defaultdict(list)
    for pid, row in hist._body(path.parent, roster).items():
        aid = str(row.get("espn_id"))
        if aid.isdigit() and int(aid) > 0:
            _require(row["player_id"] == pid, "PLAYER_ID")
            ids[aid].append(pid)
    periods = {}
    for c in index["cases"]:
        period = (c["season"], c["week"], c["recorded_kickoff"], sorted((c["team"], c["opponent"])))
        _require(periods.setdefault(c["game_id"], period) == period, "PERIOD_CONFLICT")
    _require(periods.keys() == index["game_sources"].keys(), "SOURCE_SET")
    rows, counts = [], Counter()
    for gid, ref in sorted(index["game_sources"].items()):
        game = hist._body(path.parent, ref)
        for obs, value in _extract(game, gid, ref, ids, roster, periods[gid]):
            counts["explicit_rows"] += 1
            counts["explicit_zero"] += int(value == 0)
            if obs is None:
                counts["no_unique_direct_id"] += 1
                counts["no_unique_direct_id_zero"] += int(value == 0)
            else:
                rows.append(obs)
    _require(hist.digest(rows) == CORPUS, "CORPUS")
    return rows, {
        "version": VERSION, "source_index": hist.INDEX_PATH, "index_sha256": hist.INDEX_SHA256,
        "games": len(periods), "counts": dict(counts), "unique_direct_id": len(rows),
        "corpus_sha256": CORPUS, "first_validated_at": FIRST_CHECK, "reopened_at": hist.utc_now(),
        "source_publication_at": None, "source_revision_at": None,
        "scope": "All explicit receiving rows from retained final games. Partial game coverage. "
                 "Stable direct IDs only. Event role from prior-week membership, not current roster. "
                 "Unknown original publication. No historical backdating.",
    }


def _review(obs, row, season, week, cutoff):
    if obs["season"] != season or not 1 <= obs["week"] < week:
        return "EXCLUDED_PERIOD"
    available = max(FIRST_CHECK, obs["source_observed_at"], obs["identity_observed_at"], key=hist.clock)
    if hist.clock(available) > cutoff or hist.clock(obs["kickoff_utc"]) >= cutoff:
        return "EXCLUDED_CUTOFF"
    if not row:
        return "EXCLUDED_NATIVE_ROW_ABSENT"
    member = row.get("_history_membership_v1", {})
    if (row.get("_history_membership_conflict_v1") or member.get("position") not in ROLES
            or member.get("position_state") != "RETAINED_EVENT_POSITION"
            or member.get("schema_version") != hist.MEMBERSHIP_VERSION
            or any(member.get(k) != obs[k] for k in ("season", "week", "player_id", "event_id", "team", "opponent"))
            or member.get("record_id") != hist.digest({k:v for k,v in member.items() if k != "record_id"})
            or hist.clock(member["available_at"]) > cutoff):
        return "EXCLUDED_MEMBERSHIP"
    stats = row["stats"]
    presence = stats.get("_presence", {})
    context = presence.get("source_context", {})
    original = presence.get("original_row", {})
    native = original.get("stats")
    if (presence.get("kind") != "actual" or presence.get("version") != scoring.PRESENCE_VERSION
            or context.get("adapter") != "sleeper-week-stats-v1"
            or (context.get("season"), context.get("week")) != (obs["season"], obs["week"])
            or str(original.get("player_id")) != obs["player_id"] or not isinstance(native, dict)
            or row.get("game_id") not in (None, obs["event_id"])
            or original.get("position") not in (None, member["position"])
            or row.get("pos") not in (None, member["position"])
            or hist.team(row.get("team")) != obs["team"] or hist.team(original.get("team")) != obs["team"]
            or hist.team(row.get("opp")) != obs["opponent"] or hist.team(original.get("opponent")) != obs["opponent"]):
        return "EXCLUDED_NATIVE_IDENTITY"
    if context.get("observed_at_utc") and hist.clock(context["observed_at_utc"]) > cutoff:
        return "EXCLUDED_CUTOFF"
    if not (hist.played(row) and scoring.component(stats, "gp")["value"] == 1
            and scoring.snap_share_component(stats)["value"]
            and all(scoring.component(native, k) == scoring.component(stats, k)
                    for k in ("gp", "off_snp", "tm_off_snp", "rec_tgt"))):
        return "EXCLUDED_PARTICIPATION"
    if scoring.component(stats, "rec_tgt")["value"] != obs["targets"]:
        return "CONFLICT_TARGETS"
    rec = scoring.component(stats, "rec")
    if "rec" in presence.get("invalid_fields", []) or rec != scoring.component(native, "rec"):
        return "EXCLUDED_NATIVE_INVALID_OR_DIVERGENT"
    if rec["state"] == "unsupported_absence":
        return "SUPPLEMENTAL_KNOWN"
    if rec["value"] is None:
        return "EXCLUDED_NATIVE_INVALID_OR_DIVERGENT"
    return "CORROBORATED_NATIVE_KNOWN" if rec["value"] == obs["value"] else "CONFLICT_NATIVE_VALUE"


def reconcile_receptions(weeks, observations, *, forecast_season, forecast_week, cutoff, native_bound):
    """Apply only the immutable extractor population to a copy, after event membership."""
    _require(hist.digest(observations) == CORPUS, "INPUT_CORPUS")
    when = hist.clock(cutoff)
    _require(hist.clock(native_bound) <= when, "NATIVE_BOUND")
    view = deepcopy(weeks)
    records = []
    for obs in observations:
        row = view.get((obs["season"], obs["week"]), {}).get(obs["player_id"])
        state = _review(obs, row, forecast_season, forecast_week, when)
        record = {"source": obs, "state": state, "observation_id": hist.digest(obs)}
        records.append(record)
        if not row:
            continue
        stats = row["stats"]
        member = row.get("_history_membership_v1", {})
        record.update(native=scoring.component(stats, "rec"), position=member.get("position"),
                      membership_record=member.get("record_id"))
        if state.startswith("CONFLICT_"):
            row["_history_reception_conflict_v1"] = {"state": state, "observation_id": record["observation_id"]}
        if state in ("SUPPLEMENTAL_KNOWN", "CORROBORATED_NATIVE_KNOWN"):
            if state == "SUPPLEMENTAL_KNOWN":
                stats["rec"] = obs["value"]
            row["_history_reception_v1"] = {
                "version": VERSION, "state": state, "observation_id": record["observation_id"],
                "historical_role_authenticated": False,
                "native_snapshot_available_by": native_bound,
                "native_observed_at": stats["_presence"]["source_context"].get("observed_at_utc"),
                "available_at": max(FIRST_CHECK, native_bound, member["available_at"], obs["source_observed_at"],
                                    obs["identity_observed_at"],
                                    stats["_presence"]["source_context"].get("observed_at_utc") or native_bound,
                                    key=hist.clock),
                "participation": "NATIVE_GAME_POSITIVE_OFFENSIVE_SNAPS_AND_MATCHED_POSITIVE_TARGETS",
            }
    return view, {"version": VERSION, "cutoff": cutoff, "native_snapshot_available_by": native_bound, "records": records,
                  "forecast_season": forecast_season, "forecast_week": forecast_week,
                  "states": dict(Counter(r["state"] for r in records))}
