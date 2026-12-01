"""Same-position matchup factors with versioned, reopenable input explanations.

The formula remains actual/other-game average, n/(n+8), clipping and Python
three-decimal rounding. n counts player-game observations, not NFL games.
"""
from collections import Counter, defaultdict
from copy import deepcopy
import math

import scoring
import history_admission_v1 as admission

PRIOR_GAMES = 8
LIMITS = (0.75, 1.25)
LEGACY_MEMBERSHIP = "legacy_current_roster"
QUALIFIED_MEMBERSHIP = "qualified_event_membership_v1"


def played(entry):
    return admission.played(entry)


class Matchups:
    def __init__(self, this_season_weeks, positions, *, membership_mode=LEGACY_MEMBERSHIP,
                 history_version="native-presence-strict-v3", cutoff=None, season=None,
                 input_binding=None):
        if membership_mode not in (LEGACY_MEMBERSHIP, QUALIFIED_MEMBERSHIP):
            raise ValueError("UNKNOWN_HISTORICAL_MEMBERSHIP_POLICY")
        self.games = defaultdict(list)
        self.observations = defaultdict(list)
        self.faced = defaultdict(list)
        self.cache, self.traces, self.target_bindings = {}, {}, {}
        self.history_version, self.cutoff = history_version, cutoff
        self.membership_mode, self.input_binding = membership_mode, input_binding
        self.membership_exclusions = []
        for week in sorted(this_season_weeks):
            for pid, entry in this_season_weeks[week].items():
                verified = entry.get("_history_admission_v1", {})
                retained_role = entry.get("_history_membership_v1", {})
                pos, basis = positions.get(pid), "CURRENT_ROSTER_PROXY_NOT_HISTORICAL_AUTHENTICATION"
                if membership_mode == QUALIFIED_MEMBERSHIP:
                    if entry.get("_history_membership_conflict_v1"):
                        pos,basis=None,"CONFLICT_RETAINED_ROLE_OR_EVENT"
                    elif retained_role.get("position_state") == "RETAINED_EVENT_POSITION" and retained_role.get("position") in admission.SKILL:
                        pos, basis = retained_role["position"], "RETAINED_EVENT_POSITION"
                    elif verified.get("position_state") == "SOURCE_EVENT_POSITION" and verified.get("position") in admission.SKILL:
                        pos, basis = verified["position"], "SOURCE_EVENT_POSITION"
                    elif entry.get("pos") in admission.SKILL:
                        pos, basis = entry["pos"], "PROVIDER_WEEK_ROW_POSITION"
                if pos not in admission.SKILL or not entry.get("opp") or not played(entry):
                    self.membership_exclusions.append({"player_id":pid, "season":season, "week":week,
                        "reason":"CONFLICT_RETAINED_ROLE_OR_EVENT" if basis=="CONFLICT_RETAINED_ROLE_OR_EVENT" else "UNKNOWN_POSITION" if pos not in admission.SKILL else "MISSING_OPPONENT" if not entry.get("opp") else "PARTICIPATION_UNKNOWN"})
                    continue
                i = len(self.games[pid])
                self.games[pid].append((entry["opp"], entry["stats"]))
                self.observations[pid].append({"player_id":pid, "season":season, "week":week,
                    "team":entry.get("team"), "opponent":entry["opp"], "position":pos,
                    "membership_basis":basis, "event_id":retained_role.get("event_id") or verified.get("event_id"),
                    "admission_observation_id":verified.get("observation_id"),
                    "feature_stats_sha256":admission.digest(entry["stats"])})
        # Keep the original player-major summation order for exact Python
        # floating-point parity; reported historical roles may differ by game.
        for pid,rows in self.observations.items():
            for i,row in enumerate(rows):
                self.faced[(row["opponent"],row["position"])].append((pid,i))
        self.membership_exclusion_counts = dict(Counter(r["reason"] for r in self.membership_exclusions))

    def _compute(self, opp, pos, key, target_avg):
        cat = scoring.CATEGORIES[key]
        # Preserve the original zero/no-average branch and numeric formula.
        lo, hi = (0.5 * target_avg, 2 * target_avg) if target_avg else (cat["min_pick"] or 0.5, float("inf"))
        did = expected = 0.0
        included, excluded = [], []
        game_ids = set()
        for pid, i in self.faced.get((opp, pos), []):
            gl = self.games[pid]
            observed = self.observations[pid][i]
            binding = {k:observed[k] for k in ("player_id","season","week","event_id")}
            binding["observation_ref"] = [pid,i]
            if len(gl) < 2:
                excluded.append(dict(binding, reason="NO_OTHER_GAMES")); continue
            values = [scoring.stat_value(key, stats) for _, stats in gl]
            others = [value for j, value in enumerate(values) if j != i and value is not None]
            if values[i] is None:
                excluded.append(dict(binding, reason="ACTUAL_COMPONENT_UNKNOWN")); continue
            if not others:
                excluded.append(dict(binding, reason="OTHER_GAME_COMPONENTS_UNKNOWN")); continue
            avg = ((sum(values) - values[i]) / (len(values) - 1) if all(value is not None for value in values)
                   else sum(others) / len(others))
            if avg <= 0:
                excluded.append(dict(binding, reason="NONPOSITIVE_OTHER_GAME_AVERAGE", other_average=avg)); continue
            if not lo <= avg <= hi:
                excluded.append(dict(binding, reason="OUTSIDE_FIXED_SIMILARITY_RANGE", other_average=avg)); continue
            did += values[i]
            expected += avg
            other_bindings = [{"observation_ref":[pid,j],"value":value} for j,value in enumerate(values)
                              if j != i and value is not None]
            included.append(dict(binding, actual=values[i], other_average=avg,
                other_known=len(others), other_unknown=len(gl)-1-len(others), other_games=other_bindings))
            # This computation has one fixed defense and one regular season:
            # that defense has at most one NFL game per season-week. Mixing
            # known event IDs and unknown-ID proxies must not double count it.
            game_ids.add((binding.get("season"),binding["week"]))
        n = len(included)
        raw = did / expected if n and expected > 0 else None
        shrunk = 1 + (raw - 1) * n / (n + PRIOR_GAMES) if raw is not None else 1.0
        clipped = min(max(shrunk, LIMITS[0]), LIMITS[1])
        factor = round(clipped, 3) if raw is not None else 1.0
        return {"schema_version":"matchup-factor-explanation-v1", "history_view_version":self.history_version,
            "cutoff":self.cutoff, "input_binding":self.input_binding, "membership_policy":self.membership_mode,
            "opponent":opp, "position":pos, "category":key, "target_average":target_avg,
            "similarity":{"lower":lo,"upper":None if math.isinf(hi) else hi,"upper_unbounded":math.isinf(hi),
                          "rule":"half_to_double_or_original_minimum_when_average_falsy"},
            "included":included, "excluded":excluded,
            "membership_exclusion_counts":self.membership_exclusion_counts,
            "actual_total":did, "expected_total":expected, "player_game_n":n,
            "distinct_game_count":len(game_ids), "distinct_game_count_scope":"Fixed-opponent regular-season games deduplicated by season/week; exact event IDs retained separately where available.",
            "known_event_ids":sorted({x["event_id"] for x in included if x.get("event_id")}),
            "raw_ratio":raw, "shrinkage_numerator":n, "shrinkage_denominator":n+PRIOR_GAMES,
            "prior_games":PRIOR_GAMES, "shrunk_factor":shrunk, "clip_bounds":list(LIMITS),
            "clipped_factor":clipped, "rounding":"Python round(value,3)", "factor":factor,
            "neutral_reason":"NO_QUALIFYING_EVIDENCE" if raw is None else None,
            "exclusion_counts":dict(Counter(item["reason"] for item in excluded))}

    def factor_trace(self, opp, pos, key, target_avg):
        ck = (opp,pos,key,target_avg)
        if ck not in self.traces:
            self.traces[ck] = self._compute(opp,pos,key,target_avg)
        return self.traces[ck]

    def factor(self, opp, pos, key, target_avg):
        trace = self.factor_trace(opp,pos,key,target_avg)
        return trace["factor"], trace["player_game_n"]

    def bind_target(self, binding):
        key = admission.digest(binding)
        self.target_bindings[key] = deepcopy(binding)
        return key

    def explanation_bundle(self):
        records = list(self.traces.values())
        return {"schema_version":"matchup-factor-bundle-v1", "history_view_version":self.history_version,
                "cutoff":self.cutoff, "input_binding":self.input_binding,
                "records":records, "record_sha256":[admission.digest(record) for record in records],
                "observations":dict(self.observations), "membership_exclusions":self.membership_exclusions,
                "target_bindings":self.target_bindings}
