"""Capture the five registered agreement originals in the existing Website writer."""
import argparse
from datetime import date, datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time as timer
import sys
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import weekly_comparison_v1 as weekly
import weekly_selected_rankings as rankings
from matchup_strength_study_v1 import NUMERIC
from classic_model_v3 import MODEL

ROOT = Path(__file__).resolve().parents[1]
REPORT = "reports/probability-first-website-v1/agreement-v1"
ADOPTION_SHA = "0ab591bbb7700da9b9163b54374afbc9b154f24f905f87efd84ebbfda4aed862"
SELECTION_SHA = "27fb0e469b2064517af8497ef7363041394c91e03549a2dfc83265000275cb1d"
STUDY = "WEBSITE-STRENGTH-AGREEMENT-RANK-20261203-v1"
VERSION = "website-agreement-original-v1"
WEEKS = range(14, 19)
ARMS = ("0", "0.5", "1")
SIDES = ("over", "under")
# The original registered policy runs against the retained points and its result
# must also agree with all four separately generated conventional rankings.
sys.path.insert(0, str(ROOT / REPORT))
import selection as registered


def check(condition, detail):
    if not condition:
        raise ValueError("AGREEMENT_" + detail)


def folder(week):
    check(type(week) is int and week in WEEKS, "UNREGISTERED_WEEK")
    return f"output/data/weekly-comparison-v1/2026/w{week:02d}/"


def calendar(week):
    day = date(2026, 12, 9) + timedelta(weeks=week - 14)
    zone = ZoneInfo("America/Chicago")
    return tuple(datetime.combine(day, t, zone) for t in (time(8, 6), time(8, 30), time(10)))


def inventory(root, at):
    rows = []
    for week in WEEKS:
        start, cutoff, deadline = calendar(week)
        path = folder(week) + "agreement/ORIGINAL.json"
        if weekly.safe_path(root, path).is_file():
            state = "ORIGINAL_PRESENT_SEPARATE_SERVER_PROOF_REQUIRED"
        elif at > deadline:
            state = "MISSED_NO_ORIGINAL"
        else:
            state = "AWAITING_ORIGINAL" if at >= start else "FUTURE_ORIGIN"
        rows.append(dict(week=week, input_cutoff_utc=weekly.stamp(cutoff),
                         deadline_utc=weekly.stamp(deadline), state=state, packet=path))
    return rows


def reopen(root, binding, path):
    check(binding["path"] == path, "INPUT_PATH")
    value, raw = weekly.read(root, path)
    check(weekly.sha(raw) == binding["sha256"] and binding.get("bytes", len(raw)) == len(raw), "INPUT_BODY")
    return value


def creating_revision(root, path, head):
    check(re.fullmatch(r"[a-f0-9]{40}", head), "PUBLISHED_REVISION")
    commit = subprocess.check_output(["git", "log", "-1", "--first-parent", "--diff-filter=A",
                                      "--format=%H", head, "--", path], cwd=root, text=True).strip()
    check(re.fullmatch(r"[a-f0-9]{40}", commit), "ORIGINAL_COMMIT_UNAVAILABLE")
    return commit


def publish_original(root, destination, packet):
    # Partial bytes must never appear in output/data (the baseline still
    # commits that directory when an optional research step fails).
    data = weekly.canonical(packet)
    check(len(data) <= weekly.LIMIT, "ORIGINAL_SIZE")
    dest = weekly.safe_path(root, destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=root, prefix=".agreement-stage-") as staging:
        staging.write(data)
        staging.flush()
        os.fsync(staging.fileno())
        check(Path(staging.name).read_bytes() == data, "STAGING_READBACK")
        try:
            os.link(staging.name, dest, follow_symlinks=False)
        except FileExistsError:
            check(not dest.is_symlink() and dest.read_bytes() == data, "ORIGINAL_COLLISION")
    check(weekly.safe_path(root, destination).read_bytes() == data, "ORIGINAL_READBACK")
    return weekly.sha(data)


def schedule(root, board, input_at, max_age, ref_commit=None):
    path = "output/data/teams.json"
    if ref_commit:
        # An in-window retry must use the schedule stored with the first
        # reference, even if the current writer already refreshed teams.json.
        size = int(subprocess.check_output(["git", "cat-file", "-s", ref_commit + ":" + path], cwd=root))
        check(0 < size <= weekly.LIMIT, "SCHEDULE_SIZE")
        raw = subprocess.check_output(["git", "show", ref_commit + ":" + path], cwd=root)
        check(len(raw) == size, "SCHEDULE_READBACK")
        teams = json.loads(raw)
    else:
        teams, raw = weekly.read(root, path)
    check((teams["season"], teams["week"]) == (board["season"], board["week"]) and
          0 <= (input_at - weekly.instant(teams["generated_at"])).total_seconds() <= max_age, "SLATE_VINTAGE")
    fields = ("id", "home", "away", "kickoff", "state")
    rows = [{k: g[k] for k in fields} for g in teams["schedule"] if g["w"] == board["week"]]
    actual = [{k: g[k] for k in fields} for g in board["games"]]
    sort_ids = lambda games: sorted(games, key=lambda game: game["id"])
    check(rows and len({r["id"] for r in rows}) == len(rows) and sort_ids(rows) == sort_ids(actual),
          "INCOMPLETE_OR_CHANGED_SCHEDULE")
    return dict(path="output/data/teams.json", sha256=weekly.sha(raw), generated_at=teams["generated_at"],
                games=sort_ids(rows), scope="All games on the retained same-origin Website schedule")


def expected_lists(ranking):
    return {s: [(registered.key(v), v["adj"], v["score"]) for v in ranking["picks"][s]] for s in SIDES}


def rankings_from_originals(board, ranking, shadow, origin, at):
    check([a["alpha"] for a in shadow["arms"]] == [0, .5, 1], "THREE_ORDERED_STRENGTHS")
    points = {}
    expected = {"R0": expected_lists(ranking)}
    eligible_keys = {(p["game_id"], p["id"], prop["key"]) for p in board["players"]
                     for prop in p["props"] if prop["key"] in NUMERIC}
    for arm, label in zip(shadow["arms"], ARMS):
        native = arm["ranking"]
        check(native["website_source_sha"] == ranking["website_source_sha"] and
              native["policy_sha256"] == ranking["policy_sha256"] and
              rankings.overlay.digest(native) == arm["ranking_sha256"], "STRENGTH_RANK_BINDING")
        expected[label] = expected_lists(native)
        seen = set()
        for p in arm["points"]:
            ident = (p["game_id"], p["player_id"], p["category"])
            check(ident not in seen and p["alpha"] == arm["alpha"], "POINT_IDENTITY")
            seen.add(ident)
            if p["available"]:
                check(weekly.number(p["point"]), "AVAILABLE_POINT")
                points.setdefault(ident, {})[label] = p["point"]
        check(seen == eligible_keys, "INCOMPLETE_POINT_CLOSURE")
    lists = registered.snapshot(board, origin, points, expected, weekly.stamp(at))
    prefixes = {}
    for name, picks in lists["picks"].items():
        prefixes[name] = {}
        for side in SIDES:
            legs = picks[side][:6]
            prefixes[name][side] = dict(ordered_legs=legs, count=len(legs),
                state="FROZEN_SIX" if len(legs) == 6 else "NO_TICKET_INSUFFICIENT_PICKS",
                replacement_allowed=False)
    return lists, prefixes


def prepare(root, receipt, *, clock=weekly.live_now):
    """Use only the first supported native reference. A later run cannot replay a missed issue."""
    path = receipt.get("packet_path", "")
    if not re.fullmatch(r"output/data/weekly-comparison-v1/2026/w1[4-8]/REFERENCE\.json", path):
        return dict(state="NO_REGISTERED_AGREEMENT_REFERENCE", native_state=receipt.get("state"))
    packet, raw = weekly.read(root, path)
    week = packet["week"]
    prefix = folder(week)
    destination = prefix + "agreement/ORIGINAL.json"
    check(path == prefix + "REFERENCE.json" and weekly.sha(raw) == receipt["packet_sha256"], "REFERENCE_BINDING")
    if weekly.safe_path(root, destination).exists():
        prior, body = weekly.read(root, destination)
        check(prior["reference"]["sha256"] == weekly.sha(raw) and prior["id"] == STUDY and
              prior["schema_version"] == VERSION and prior["origin"] == packet["origin"], "ORIGINAL_COLLISION")
        return dict(state="EXISTING_ORIGINAL", packet_path=destination, packet_sha256=weekly.sha(body))
    if (receipt["state"] not in ("PENDING_PRIMARY_SERVER_PROOF", "REFERENCE_ALREADY_FROZEN") or
            packet["lane"] != "PENDING_PRIMARY_SERVER_PROOF"):
        return dict(state="UNAVAILABLE_REGISTERED_ORIGINAL", native_state=receipt["state"],
                    reason="Only the first native reference with qualified original clocks may issue")
    cfg, cfg_hash = weekly.registration(root)
    adoption, adoption_raw = weekly.read(root, REPORT + "/ADOPTION.json")
    code_sha = weekly.sha((ROOT / REPORT / "selection.py").read_bytes())
    check(Path(registered.__file__).resolve() == ROOT / REPORT / "selection.py" and
          weekly.sha(adoption_raw) == ADOPTION_SHA and adoption["id"] == STUDY and code_sha == SELECTION_SHA,
          "REGISTERED_POLICY_BINDING")
    check(packet["schema_version"] == weekly.VERSION and packet["registration_sha256"] == cfg_hash and
          packet["owner"] == "Website" and packet["season"] == 2026 and
          packet["lane"] == "PENDING_PRIMARY_SERVER_PROOF", "REGISTERED_NATIVE_REFERENCE")
    board_key, ranking_key, strength_key = (packet[k] for k in ("board", "ranking", "strength_shadow"))
    board = reopen(root, board_key, prefix + "BOARD-" + board_key["sha256"] + ".json")
    ranking = reopen(root, ranking_key, prefix + "RANKING-" + ranking_key["sha256"] + ".json")
    check(strength_key["state"] == "FROZEN_SHADOW_FORECASTS_PENDING_NORMAL_PUBLICATION_PROOF", "MISSING_STRENGTH_ORIGINAL")
    shadow = reopen(root, strength_key, prefix + "strength-shadow/" + strength_key["sha256"] + ".json")
    origin = weekly.origin_for(board, cfg)
    check(origin == packet["origin"] == shadow["origin"] and origin["week"] == week and
          (ranking["season"], ranking["week"]) == (2026, week), "ORIGIN_IDENTITY")
    start, cutoff, deadline = calendar(week)
    check((start, cutoff, deadline) == tuple(weekly.instant(origin[k]) for k in
          ("preparation_start_utc", "input_cutoff_utc", "issuance_deadline_utc")), "FIVE_FIXED_CALENDAR_ORIGINS")
    input_at = weekly.instant(packet["input_available_not_after"])
    at = clock()
    expires = weekly.instant(shadow["expires_at"])
    check(start <= input_at <= cutoff and input_at <= weekly.instant(packet["comparison_packet_issued_at"]) <= at <= deadline
          and weekly.instant(shadow["decision_at"]) <= weekly.instant(shadow["issued_at"]) <= input_at
          and weekly.instant(ranking["prepared_at"]) <= input_at and at < expires <= weekly.instant(origin["earliest_kickoff_utc"]),
          "INPUT_DEADLINE_OR_EXPIRY")
    check(0 <= (input_at-weekly.instant(board["generated_at"])).total_seconds() <= cfg["maximum_board_age_seconds"],
          "NATIVE_BOARD_AGE")
    source_commit = None
    if receipt["state"] == "REFERENCE_ALREADY_FROZEN":
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        source_commit = creating_revision(root, path, head)
    schedule_binding = schedule(root, board, input_at, cfg["maximum_board_age_seconds"], source_commit)
    check(shadow["schema_version"] == "weekly-matchup-strength-shadow-forecast-v1" and
          shadow["control_model"] == board["execution_model"]["model"] == MODEL and
          shadow["shared_board"] == board_key and shadow["history_admission"] == board["history_admission"] and
          packet["website_source_sha"] == shadow["website_source_sha"] == ranking["website_source_sha"] and
          ranking["display_board_sha256"] == board_key["sha256"] and ranking["picks"] == packet["selection"] and
          ranking["policy"] == rankings.policy_for(board) and
          ranking["policy_sha256"] == rankings.overlay.digest(ranking["policy"]) == ranking_key["policy_sha256"] and
          ranking_key["policy_sha256"] == adoption["registration"]["source"]["actual_selector_sha256"] and
          not ranking["frozen_proofs"], "BASELINE_POLICY_OR_POINT_SOURCE")
    overlay_path = "output/data/weekly-adaptive/" + ranking["overlay_sha256"] + ".json"
    overlay = reopen(root, dict(path=overlay_path, sha256=ranking["overlay_sha256"]), overlay_path)
    rankings.overlay.validate_overlay(overlay, board, board_key["sha256"])
    check(not overlay["rows"], "REGISTERED_BASELINE_ONLY_MAPPING")
    lists, prefixes = rankings_from_originals(board, ranking, shadow, origin, at)
    issued = clock()
    check(at <= issued <= deadline and issued < expires, "GENERATION_FINISHED_LATE")
    data = dict(schema_version=VERSION, id=STUDY, lane="SHADOW_PENDING_OWN_SERVER_PROOF",
                origin=origin, input_available_not_after=weekly.stamp(input_at), issued_at=weekly.stamp(issued),
                expires_at=shadow["expires_at"], original_quote_clock="UNKNOWN", period="player_game",
                game_schedule=schedule_binding, reference=dict(path=path, sha256=weekly.sha(raw)),
                original_board=board_key, original_ranking=ranking_key,
                strength_points_and_rankings={k: strength_key[k] for k in ("path", "sha256", "bytes")},
                original_overlay=dict(path=overlay_path, sha256=ranking["overlay_sha256"]),
                website_source_sha=packet["website_source_sha"], history_admission=board["history_admission"],
                selector_policy_sha256=ranking["policy_sha256"], executed_strength_code_sha256=shadow["executed_recipe_sha256"],
                adoption_sha256=ADOPTION_SHA, executed_agreement_selection_sha256=code_sha,
                decision=lists, first_six=prefixes, primary_activation=False, outcomes_joined=False,
                candidate_scope="Native board, binding to every external offer and eligibility field; shared original strength body binds every available/unavailable candidate point and provider/history base.",
                sequential_scope="One complete pre-slate origin; zero occupied slots. Each arm freezes its own lists once.")
    digest = publish_original(root, destination, data)
    return dict(state="NEW_ORIGINAL_PENDING_SERVER_PROOF", packet_path=destination, packet_sha256=digest)


def fetch_original(url, limit):
    allowed = (r"https://api\.github\.com/repos/NickNicky19/nicks-expert-nfl-picks/contents/"
               r"output/data/weekly-comparison-v1/2026/w1[4-8]/agreement/ORIGINAL\.json\?ref=[a-f0-9]{40}")
    check(re.fullmatch(allowed, url), "FIXED_SERVER_ROUTE")
    request = Request(url, headers={"Accept": "application/vnd.github.raw+json", "User-Agent": "nfl-weekly-agreement-v1"})
    with urlopen(request, timeout=25) as response:
        remote = response.read(limit + 1)
        check(response.geturl() == url and response.status == 200 and len(remote) <= limit, "REMOTE_BOUNDED_BODY")
        return remote, dict(response.headers)


def server_readback(path, revision, local, issued_at, fetch, clock):
    # Same conservative HTTP Date model as the version-pinned native verifier.
    # The separate agreement endpoint can only attest this agreement body.
    url = f"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/contents/{path}?ref={revision}"
    started = clock()
    remote, headers = fetch(url, weekly.LIMIT)
    completed = clock()
    check(remote == local, "IMMUTABLE_SERVER_READBACK")
    stamp = headers.get("Date", headers.get("date"))
    date_value = parsedate_to_datetime(stamp)
    check(date_value.tzinfo is not None, "SERVER_AWARE_DATE")
    date_value = date_value.astimezone(timezone.utc)
    age = float(headers.get("Age", headers.get("age", "0")))
    check(weekly.number(age) and 0 <= age <= 60 and started <= completed and
          completed - timedelta(seconds=60) <= date_value <= completed + timedelta(seconds=5), "SERVER_CLOCK")
    upper = date_value + timedelta(seconds=1)
    check(weekly.instant(issued_at) <= upper, "PERSISTENCE_CHRONOLOGY")
    return dict(packet_sha256=weekly.sha(local), published_sha=revision, server_url=url, server_date=stamp,
                server_age=age, readback_started_at=weekly.stamp(started), readback_completed_at=weekly.stamp(completed),
                persistence_not_after_utc=weekly.stamp(upper))


def seal(root, receipt, revision, proof_root, *, fetch=fetch_original, clock=weekly.live_now):
    if not receipt.get("packet_path") or receipt["state"] not in ("NEW_ORIGINAL_PENDING_SERVER_PROOF", "EXISTING_ORIGINAL"):
        return dict(state="NO_NEW_AGREEMENT_BODY_TO_SEAL", capture=receipt["state"])
    path = receipt["packet_path"]
    packet, body = weekly.read(root, path)
    check(re.fullmatch("[a-f0-9]{40}", revision) and packet["id"] == STUDY and packet["schema_version"] == VERSION and
          path == folder(packet["origin"]["week"]) + "agreement/ORIGINAL.json" and
          receipt["packet_sha256"] == weekly.sha(body), "SERVER_PACKET_BINDING")
    if receipt["state"] == "EXISTING_ORIGINAL":
        at = clock()
        if at > weekly.instant(packet["origin"]["issuance_deadline_utc"]) or at >= weekly.instant(packet["expires_at"]):
            return dict(state="EXISTING_ORIGINAL_WINDOW_CLOSED", packet_sha256=weekly.sha(body))
        # Re-open only the introducing commit; append a fresh proof with the
        # actual server clock. Earlier proof artifacts stay unchanged.
        revision = creating_revision(root, path, revision)
    observed = server_readback(path, revision, body, packet["issued_at"], fetch, clock)
    upper = weekly.instant(observed["persistence_not_after_utc"])
    ontime = upper <= weekly.instant(packet["origin"]["issuance_deadline_utc"]) and upper < weekly.instant(packet["expires_at"])
    proof = dict(schema_version="website-agreement-server-proof-v1", id=STUDY, origin=packet["origin"],
                 state="ON_TIME_SHADOW_ORIGINAL" if ontime else "LATE_OR_EXPIRED_SHADOW",
                 primary_activation=False, **observed)
    target = "AGREEMENT-SERVER-" + weekly.digest(proof) + ".json"
    weekly.immutable(proof_root, target, proof)
    return dict(proof_path=target, **proof)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("capture", "seal"))
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--proof-root", required=True, type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    args.proof_root.mkdir(parents=True, exist_ok=True)
    cpu, wall = timer.process_time(), timer.monotonic()
    try:
        source = json.loads(args.receipt.read_bytes())
        if args.operation == "capture":
            result = prepare(ROOT, source)
        else:
            result = seal(ROOT, source, args.revision, args.proof_root)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        result = dict(state="FAILED_SHADOW_" + args.operation.upper(), error=str(error))
        failed = True
    else:
        failed = False
    result.update(registered_weeks=inventory(ROOT, weekly.live_now()), run_id=os.environ.get("GITHUB_RUN_ID"),
                  run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT"),
                  account="EXISTING_WEBSITE_WEEKLY_PRODUCTION_CAPTURE", fits=0,
                  worker_cpu_seconds=timer.process_time()-cpu, worker_wall_seconds=timer.monotonic()-wall,
                  cost_scope="CLI operation and inventory; excludes runner setup, native writer and artifact upload")
    name = "AGREEMENT-" + args.operation.upper() + ".json"
    weekly.immutable(args.proof_root, name, result)
    print(json.dumps(result, sort_keys=True))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
