#!/usr/bin/env python3
"""Reproduce four context-admission observations without changing the package.

Usage:
  python probe_context_admission.py --package /absolute/package/path --output new.json

All synthetic source files live in a TemporaryDirectory. The supplied module and
sample are read only. This script performs no networking, fits, or repo changes.
Exit zero means the observations were collected, not that admission is approved.
An implementation may resolve a finding in the module or an explicit downstream
admission gate; these probes are not an assertion that live forecasts are faulty.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def run(package):
    package = package.resolve(strict=True)
    module_path = package / "context_evidence.py"
    spec = importlib.util.spec_from_file_location("reviewed_context_evidence", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    findings = []

    with tempfile.TemporaryDirectory(prefix="context-admission-probes-") as temp:
        root = Path(temp)

        def put(name, body, url=None, **extras):
            raw = module.canonical(body)
            (root / name).write_bytes(raw)
            return dict(path=name, bytes=len(raw), sha256=sha256(raw),
                        captured_at="2026-12-02T18:00:00Z", max_age_seconds=7200,
                        url=url or "https://example.invalid/" + name, **extras)

        def request():
            hourly_url = "https://api.weather.gov/gridpoints/OKX/33,35/forecast/hourly"
            event = dict(game_id="game1", season=2026, week=13,
                         kickoff_utc="2026-12-06T18:00:00Z", venue_id="v1",
                         latitude=40.8, longitude=-74.07, home_team="NYG",
                         away_team="SF", neutral_site=False)
            periods = [dict(startTime=f"2026-12-06T{hour}:00:00Z",
                            endTime=f"2026-12-06T{hour + 1}:00:00Z",
                            temperature=35, temperatureUnit="F", windSpeed="10 mph",
                            windDirection="N", probabilityOfPrecipitation={
                                "unitCode": "wmoUnit:percent", "value": None})
                       for hour in range(18, 22)]
            points = {"geometry": {"coordinates": [-74.07, 40.8]},
                      "properties": {"forecastHourly": hourly_url}}
            hourly = {"properties": {"updateTime": "2026-12-02T18:00:00Z",
                                     "periods": periods}}
            return dict(event=event, cutoff_utc="2026-12-02T19:00:00Z",
                        sources={"points": put("points.json", points,
                                                "https://api.weather.gov/points/40.8,-74.07"),
                                 "hourly": put("hourly.json", hourly, hourly_url)},
                        weather=dict(points_source_id="points", hourly_source_id="hourly",
                                     roof_state="unknown", valid_until_utc="2026-12-06T22:00:00Z",
                                     max_forecast_age_seconds=7200))

        def observe(case, code_lines, build, inspect):
            try:
                output = build()
                details = inspect(output)
                findings.append(dict(case=case, module_lines=code_lines,
                                     disposition="OUTPUT_ACCEPTED", **details))
            except module.EvidenceError as exc:
                findings.append(dict(case=case, module_lines=code_lines,
                                     disposition="REJECTED_BY_MODULE", error=str(exc)))

        # The module checks game/season/week but does not compare the relation to
        # the forecast player's identity or team.
        req = request()
        req.pop("weather")
        req["forecast_binding"] = dict(player_id="target-qb", team="NYG", game_id="game1")
        values = dict(game_id="game1", season=2026, week=13,
                      player_id="unrelated-defender", team="SF", status="out")
        req["sources"]["injury"] = put("injury.json", values)
        req["injury_facts"] = [dict(source_id="injury", relation="own_player",
                                    values=values, bindings={key: "/" + key for key in values})]
        observe("injury_relation_not_bound_to_forecast_player", "317-331",
                lambda: module.build_sidecar(req, root),
                lambda out: dict(forecast_player=out["forecast_binding"]["player_id"],
                                 injury_player=out["injury_facts"][0]["values"]["player_id"],
                                 retained_relation=out["injury_facts"][0]["relation"],
                                 admission_gap_reproduced=True))

        # The source and request explicitly disagree on a field potentially used
        # by a context candidate. The old module still uses one broad exact label.
        req = request()
        values = copy.deepcopy(req["event"])
        req["sources"]["event"] = put("event.json", values)
        req["event_evidence"] = dict(source_id="event", values=values,
                                      bindings={key: "/" + key for key in values})
        req["event"]["neutral_site"] = True
        observe("neutral_site_conflicts_with_bound_event", "313-327",
                lambda: module.build_sidecar(req, root),
                lambda out: dict(request_neutral_site=out["event"]["neutral_site"],
                                 source_neutral_site=out["event_evidence"]["values"]["neutral_site"],
                                 binding_status=out["event_binding_status"],
                                 admission_gap_reproduced=(out["event_binding_status"] == "EXACT_JSON_FIELDS")))

        # A revision timestamp inside the raw body contradicts its earlier
        # retained-capture claim, although both are before the decision cutoff.
        req = request()
        desc = req["sources"]["hourly"]
        body = json.loads((root / desc["path"]).read_bytes())
        body["properties"]["updateTime"] = "2026-12-02T18:30:00Z"
        raw = module.canonical(body)
        (root / desc["path"]).write_bytes(raw)
        desc.update(bytes=len(raw), sha256=sha256(raw), captured_at="2026-12-02T20:00:00Z")
        desc["first_capture_anchor"] = put("anchor.json", dict(source_sha256=desc["sha256"],
                                         url=desc["url"], captured_at="2026-12-02T18:00:00Z"))
        observe("raw_weather_revision_after_earliest_capture", "81-96,243-248",
                lambda: module.build_sidecar(req, root),
                lambda out: dict(weather_status=out["weather"]["status"],
                                 first_capture=out["sources"]["hourly"]["available_not_after"],
                                 raw_update=out["weather"]["forecast_updated_at"],
                                 admission_gap_reproduced=(out["weather"]["status"] == "ELIGIBLE_CONTEXT")))

        # Only the in-memory request is altered. The packaged actual-source
        # binding, supplied JSON, and original observed outcome are not modified.
        sample = package / "samples" / "dart_appearance_request.json"
        req = json.loads(sample.read_bytes())
        req["appearances"][0]["actuals"]["pass_yd"] = 99999
        observe("appearance_actuals_binding_is_passthrough", "149-181",
                lambda: module.build_sidecar(req, package),
                lambda out: dict(pass_yd=out["appearances"][0]["actuals"]["pass_yd"],
                                 retained_actuals_binding=out["appearances"][0]["actuals_binding"],
                                 flags=out["appearances"][0]["flags"],
                                 admission_gap_reproduced=True,
                                 meaning="Diagnostic preservation does not verify the caller's actuals."))

    return dict(schema="independent-context-admission-probes-v1",
                scope="Synthetic qualification boundaries; no live production arithmetic finding",
                module_sha256=sha256(module_path.read_bytes()),
                sample_request_sha256=sha256(sample.read_bytes()),
                network_requests=0, fits=0, package_mutations=0,
                success_meaning="Observation collection completed; not model admission or NFL accuracy",
                observations=findings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = json.dumps(run(args.package), sort_keys=True, indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(output)
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
