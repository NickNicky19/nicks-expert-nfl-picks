"""Read the existing writer's W13 Thursday artifacts. All GitHub operations are GETs."""
import argparse
import base64
from collections import Counter
from datetime import datetime, timedelta, timezone
import gzip
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import reliability
import weekly_comparison_v1 as weekly
import weekly_selected_rankings as rankings

ORIGIN = "ABC-COMMON-W13-20261204T004500Z-v1"
PREP, CUTOFF, DEADLINE, KICKOFF = [weekly.instant("2026-12-04T" + t + "Z") for t in
                                   ("00:15:00", "00:45:00", "01:00:00", "01:15:00")]
REPO = "NickNicky19/nicks-expert-nfl-picks"
EVENT = "401873096"
MODEL = "sleeper-matchup-classic-verified-history-v3"
EXECUTION = "843054d5fcb47c9249b9b382dc7fee6e7f28e8c11c7f86556a580f231a53ada2"


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/{path}"]))


def readback(run_id, revision, *, check_early_reference=False):
    weekly.require(re.fullmatch("[a-f0-9]{40}", revision) and run_id.isdecimal(), "RUN_AND_REVISION")
    if check_early_reference:
        weekly.require((run_id, revision) == ("46880487570", "6894e30222fd6523c31a4bcc726deadd91375fb3"),
                       "EXACT_ALREADY_PUBLISHED_WEDNESDAY_FIXTURE")
    run = api("actions/runs/" + run_id)
    weekly.require(run["repository"]["full_name"] == REPO and run["head_branch"] == "main" and
                   run["path"].split("@")[0] == ".github/workflows/hourly.yml" and
                   run["event"] in ("schedule", "workflow_dispatch", "push") and run["conclusion"] == "success", "OWN_MANUAL_RUN")
    if not check_early_reference:
        weekly.require(run["event"] == "workflow_dispatch" and PREP <= weekly.instant(run["created_at"]) <= CUTOFF,
                       "OUTSIDE_REGISTERED_MANUAL_WINDOW")
    commit = api("git/commits/" + revision)
    weekly.require(commit["sha"] == revision and [p["sha"] for p in commit["parents"]] == [run["head_sha"]] and
                   commit["committer"]["name"] == "github-actions[bot]", "GENERATED_COMMIT_PARENT")
    jobs = api(f"actions/runs/{run_id}/attempts/{run['run_attempt']}/jobs?per_page=100")
    steps = [s for job in jobs["jobs"] for s in job["steps"] if
             s["name"] == "Commit validated data and immutable receipts" and s["conclusion"] == "success"]
    weekly.require(len(steps) == 1, "SERVER_PUSH_STEP")
    push = steps[0]
    weekly.require(weekly.instant(push["started_at"]) <= weekly.instant(commit["committer"]["date"]) <=
                   weekly.instant(push["completed_at"]) <= weekly.instant(run["updated_at"]), "PUSH_CHRONOLOGY")
    # The server activity binds the exact pushed commit. A local commit timestamp alone is insufficient.
    activity = api("activity?ref=refs%2Fheads%2Fmain&activity_type=push&per_page=100")
    records = [r for r in activity if r["after"] == revision and r["before"] == run["head_sha"] and
               r["ref"] == "refs/heads/main" and r["actor"]["login"] == "github-actions[bot]"]
    weekly.require(len(records) == 1, "SERVER_PUSH_ACTIVITY_REQUIRED")
    persisted = weekly.instant(records[0]["timestamp"])
    weekly.require(weekly.instant(run["created_at"]) <= persisted <= weekly.instant(run["updated_at"]), "SERVER_CHRONOLOGY")
    persistence_upper = persisted + timedelta(seconds=1)
    bindings = {}

    def body(path):
        local = subprocess.check_output(["git", "show", revision + ":" + path], cwd=ROOT)
        if path.endswith(".gz"):
            blob = subprocess.check_output(["git", "rev-parse", revision + ":" + path], cwd=ROOT, text=True).strip()
            response = api("git/blobs/" + blob)
            weekly.require(response["sha"] == blob and response["encoding"] == "base64" and
                           response["size"] == len(local), "REMOTE_BLOB_BINDING")
            remote = base64.b64decode("".join(response["content"].splitlines()), validate=True)
        else:
            remote = subprocess.check_output(["gh", "api", "-H", "Accept: application/vnd.github.raw+json",
                                              f"repos/{REPO}/contents/{path}?ref={revision}"])
        weekly.require(local == remote, "IMMUTABLE_REMOTE_BYTES")
        bindings[path] = dict(bytes=len(local), sha256=weekly.sha(local))
        return local

    board_bytes = body("output/data/week.json")
    board = json.loads(board_bytes)
    health = json.loads(body("output/data/health.json"))
    pointer = json.loads(body("output/data/weekly-selected-rankings.json"))
    rankings.validate_pointer(pointer)
    ranking_bytes = body("output/data/" + pointer["path"])
    ranking = json.loads(ranking_bytes)
    weekly.require((pointer["bytes"], pointer["sha256"]) == (len(ranking_bytes), weekly.sha(ranking_bytes)) and
                   ranking["week"] == board["week"] == 13 and ranking["season"] == board["season"] == 2026 and
                   ranking["policy"] == rankings.policy_for(board) and ranking["policy_sha256"] == weekly.digest(ranking["policy"]) and
                   ranking["website_source_sha"] == run["head_sha"] and
                   pointer["display_board_sha256"] == ranking["display_board_sha256"] == weekly.sha(board_bytes),
                   "RANKING_BOARD_BINDING")
    overlay = json.loads(body("output/data/weekly-adaptive-overlay.json"))
    weekly.require(overlay["sha256"] == ranking["overlay_sha256"] == pointer["overlay_sha256"] and
                   overlay["display_board_sha256"] == pointer["display_board_sha256"] and
                   overlay["path"] == f"data/weekly-adaptive/{overlay['sha256']}.json" and
                   re.fullmatch("[a-f0-9]{64}", overlay["sha256"]), "TYPED_OVERLAY_POINTER")
    overlay_bytes = body("output/" + overlay["path"])
    weekly.require(len(overlay_bytes) == overlay["bytes"] and weekly.sha(overlay_bytes) == overlay["sha256"],
                   "TYPED_OVERLAY_CONTENT")
    rankings.overlay.validate_overlay(json.loads(overlay_bytes), board, pointer["display_board_sha256"])
    receipt_path = health["receipt"]
    weekly.require(re.fullmatch(r"data/current-classic-verified-history/2026/w13/[a-f0-9]{64}\.json\.gz", receipt_path),
                   "NATIVE_RUN_PATH")
    envelope = json.loads(gzip.decompress(body(receipt_path)))
    native = envelope["payload"]
    weekly.require(envelope["payload_sha256"] == reliability.digest(native) and native["mode"] == "live" and
                   native["code_commit"] == run["head_sha"] and native["model"] == MODEL and
                   native["execution_contract_sha256"] == reliability.digest(board["execution_model"]) == EXECUTION and
                   native["execution_contract"] == board["execution_model"] and
                   native["input_sha256"] == pointer["display_board_sha256"], "NATIVE_CAPTURE_BINDING")
    event = [g for g in board["games"] if g["id"] == EVENT]
    weekly.require(len(event) == 1 and (event[0]["away"], event[0]["home"], event[0]["state"]) == ("KC", "LAR", "pre")
                   and weekly.instant(event[0]["kickoff"]) == KICKOFF, "EVENT_CHANGED")
    acquired = weekly.instant(native["captured_at"])
    built = weekly.instant(board["generated_at"])
    weekly.require(weekly.instant(run["created_at"]) <= built <= acquired <= persistence_upper and
                   weekly.instant(ranking["prepared_at"]) <= persistence_upper and
                   weekly.instant(native["forecast_generated_at"]) == built, "OBSERVATION_AND_PERSISTENCE")
    event_rows = [r for r in weekly.reference_rows(board, acquired, source_available_not_after=weekly.stamp(acquired))
                  if r["game_id"] == EVENT and r["target_compatibility"] == "EXACT_NATIVE_TARGET" and r["available"]]
    weekly.require(event_rows and all(r["method_id"] == MODEL for r in event_rows), "SUPPORTED_NATIVE_EVENT")
    ontime = acquired <= CUTOFF and (CUTOFF - built).total_seconds() <= 3600 and persistence_upper <= DEADLINE
    return dict(origin=ORIGIN, event=EVENT, readback_at=datetime.now(timezone.utc).isoformat(),
                state="EARLIER_REFERENCE_CHECK_ONLY" if check_early_reference else
                "ON_TIME_NATIVE_FORECAST" if ontime else "LATE_OR_STALE_SHADOW", run=run["html_url"],
                attempt=run["run_attempt"], run_head=run["head_sha"], published_revision=revision,
                native_captured_at=native["captured_at"], server_push_activity_id=records[0]["id"],
                server_push_timestamp=records[0]["timestamp"], persistence_not_after=weekly.stamp(persistence_upper),
                push_step_completed_at=push["completed_at"],
                bodies=bindings, category_counts=dict(Counter(r["category"] for r in event_rows)),
                base_source_counts=dict(Counter(str(r["base_source"]) for r in event_rows)),
                externally_sourced_thresholds=sum(r["book"] is not None for r in event_rows),
                original_quote_clocks=health["quote_freshness"], odds_or_settlement_admission="SEPARATE",
                scope="Website native forecast and weekly typed-ranking source only. Cross-owner offer and horizon admission remains with C.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run")
    parser.add_argument("--revision")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check-early-reference", action="store_true", help="Check the single known earlier writer receipt only.")
    args = parser.parse_args()
    if not any((args.run, args.revision, args.out, args.check_early_reference)):
        now = datetime.now(timezone.utc)
        print(json.dumps(dict(origin=ORIGIN, observed_at=now.isoformat(), preparation=PREP.isoformat(),
                              state="BEFORE_PREPARATION" if now < PREP else "SUPPLY_ACTUAL_RUN_AND_REVISION")))
    elif not all((args.run, args.revision, args.out)):
        parser.error("--run, --revision and a new --out file are required together")
    else:
        result = readback(args.run, args.revision, check_early_reference=args.check_early_reference)
        with args.out.open("x") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
            stream.write("\n")
