"""Grade immutable displayed selections without replacing archived picks.

The original grader supplies participation, arithmetic and tallies. This wrapper
adds exact selection/model provenance and two narrowly source-reviewed W12
adjudications. Supplemental outcomes are grading-only, never model inputs.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import hashlib
import html
import io
import json
import math
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pull"))
import grade

VERSION = "displayed-selection-attribution-v1"
GRADING_VERSION = "displayed-selection-source-adjudication-v1-20261201"
SOURCE_PIN = "ab10cbe2dd3e1d3dbd20fb6d54e45902a1e5cd6f"
EVIDENCE_SHA256 = "e60191815989f1cf892d43add6b69780c41d066977447d17d3c7b96543aea7bc"
EVIDENCE_PATH = "output/data/displayed-selection-attribution-v1/ADJUDICATIONS_V1.json"
FIRST_RANK = "6e5d3d2af88ef887cefba88a37783ec0c2184a4cce3de305c8266662da07eada"
FIRST_RECEIPT = "84fcd6382e1b5079784eb88ea7249d55587f21fa4159ca4995d10f20f70d0a35"
FIRST_HOST_SHA256 = "63b3c658fb3caf973d090afc2df0f3fe9669a69a21d09ffac7496a62f0c7c2f1"
DNP_QUOTE = "Cincinnati (8-3) played without Tee Higgins because of a hamstring injury"
CASES = {
    "allen_pass_td": dict(season=2026, week=12, game_id="401873082", player_id="4984",
        espn_athlete_id="3918298", name="Josh Allen", position="QB", team="BUF", opponent="KC", statistic="pass_td"),
    "higgins_participation": dict(season=2026, week=12, game_id="401873087", player_id="6801",
        espn_athlete_id="4239993", name="Tee Higgins", position="WR", team="CIN", opponent="NO", statistic="rec_yd"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def digest(body):
    return hashlib.sha256(body).hexdigest()


def instant(value):
    require(type(value) is str, "EXPLICIT_CLOCK_REQUIRED")
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(d.tzinfo is not None, "EXPLICIT_CLOCK_REQUIRED")
    return d.astimezone(timezone.utc)


def read(path, cap=8 << 20):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= cap, "BOUNDED_REGULAR_FILE_REQUIRED")
    body = path.read_bytes()
    require(len(body) <= cap, "BODY_CAP")
    return body


def load(path, cap=8 << 20):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, "DUPLICATE_JSON_KEY")
            out[key] = value
        return out
    def invalid(_):
        raise ValueError("NONFINITE_JSON")
    return json.loads(read(path, cap), object_pairs_hook=unique, parse_constant=invalid)


def immutable(path, document):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    body = canonical(document) + b"\n"
    if path.exists():
        require(read(path, len(body)) == body, "IMMUTABLE_DERIVED_RECORD_CHANGED")
        return digest(body)
    with path.open("xb") as stream:
        stream.write(body); stream.flush(); os.fsync(stream.fileno())
    return digest(body)


def identity_witness(root):
    corpus = Path(root) / "output/data/verified-int-v1"
    index_body = read(corpus / "index-v2.json", 524288)
    require(digest(index_body) == grade.INT_INDEX_SHA256, "RETAINED_INT_INDEX_IDENTITY")
    index = json.loads(index_body)
    ref = index["identity_sources"]["sleeper"]
    require(re.fullmatch(r"sources/[a-f0-9]{64}\.json\.gz", ref["path"]), "IDENTITY_SOURCE_PATH")
    packed = read(corpus / ref["path"])
    require(digest(packed) == ref["gzip_SHA256"], "IDENTITY_PACKED_HASH")
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as stream:
        raw = stream.read((32 << 20) + 1)
    require(len(raw) == ref["raw_bytes"] and len(raw) <= 32 << 20 and digest(raw) == ref["raw_SHA256"], "IDENTITY_RAW_HASH")
    roster = json.loads(raw); bridges = {}
    for key, case in CASES.items():
        row = roster[case["player_id"]]
        require(row["player_id"] == case["player_id"] and str(row["espn_id"]) == case["espn_athlete_id"]
            and row["full_name"] == case["name"] and row["position"] == case["position"]
            and row["team"] == case["team"], "EXPLICIT_RETAINED_PLAYER_BRIDGE")
        bridges[key] = {**case, "source_pointer": "/" + case["player_id"],
                        "source_espn_field": "/" + case["player_id"] + "/espn_id"}
    return dict(index_sha256=digest(index_body), source=ref, bridges=bridges,
                scope="Only these two separately validated identity rows; the old88-outcome validator does not certify other roster rows.")


def final_header(data, case):
    header = data["header"]
    require(header["id"] == case["game_id"] and header["season"]["year"] == case["season"]
        and header["season"]["type"] == 2 and header["week"] == case["week"]
        and len(header["competitions"]) == 1, "SOURCE_EVENT_IDENTITY")
    game = header["competitions"][0]; status = game["status"]["type"]
    aliases = {"WSH":"WAS", "LA":"LAR"}
    teams = {aliases.get(x["team"]["abbreviation"], x["team"]["abbreviation"]) for x in game["competitors"]}
    require(game["id"] == case["game_id"] and status["completed"] is True and status["state"] == "post"
        and re.fullmatch(r"Final(?:/\d*OT)?", status["detail"])
        and teams == {case["team"], case["opponent"]}, "SOURCE_FINAL_EVENT_CONTRACT")
    return dict(game_id=game["id"], season=case["season"], season_type=2, week=case["week"],
                kickoff=game["date"], teams=sorted(teams), state="post", completed=True, detail=status["detail"])


def project_sources(root, private_source_dir):
    """Inspect actual raw bodies; emit only reviewed facts and a brief quotation.

    Full responses remain in the approved private route. The resulting reviewed
    projection is grading evidence, not a reusable history/availability corpus.
    """
    witness = identity_witness(root)
    folder = Path(private_source_dir); fetched = load(folder / "SOURCE_FETCH_V1.json")
    refs = {r["event"]:r for r in fetched if not r.get("error")}
    out = {}
    for key, case in CASES.items():
        ref = refs[case["game_id"]]
        url = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event=" + case["game_id"]
        body = read(folder / (case["game_id"] + ".json"), 4 << 20)
        require(ref["url"] == url and ref["status"] == 200 and len(body) == ref["bytes"]
            and digest(body) == ref["sha256"], "ACTUAL_SOURCE_BODY_BINDING")
        data = json.loads(body); event = final_header(data, case)
        require(instant(event["kickoff"]) < instant(ref["observed_at"]), "OUTCOME_OBSERVATION_CLOCK")
        source = dict(url=url, bytes=len(body), raw_sha256=digest(body), observed_at_utc=ref["observed_at"],
                      headers=ref["headers"], publication_or_revision_clock="UNKNOWN_UNLESS_EXPLICIT_ARTICLE_METADATA",
                      reuse="GRADING_ONLY_NOT_PREGAME_FEATURE_AVAILABILITY")
        if key == "allen_pass_td":
            matches = []
            for ti, team in enumerate(data["boxscore"]["players"]):
                for si, group in enumerate(team["statistics"]):
                    if group.get("name") != "passing" or group.get("labels", []).count("TD") != 1:
                        continue
                    for ai, athlete in enumerate(group["athletes"]):
                        if str(athlete["athlete"]["id"]) == case["espn_athlete_id"]:
                            matches.append((ti, si, ai, team, group, athlete))
            require(len(matches) == 1, "UNIQUE_PASSING_ATHLETE_REQUIRED")
            ti, si, ai, team, group, athlete = matches[0]; column = group["labels"].index("TD")
            require(team["team"]["abbreviation"] == case["team"] and athlete["athlete"]["displayName"] == case["name"]
                and len(athlete["stats"]) == len(group["labels"]), "PASSING_ATHLETE_IDENTITY")
            value = athlete["stats"][column]; attempts = athlete["stats"][group["labels"].index("C/ATT")]
            require(type(value) is str and re.fullmatch(r"0|[1-9]\d*", value), "EXPLICIT_PASSING_TD_REQUIRED")
            m = re.fullmatch(r"(\d+)/(\d+)", attempts)
            require(m is not None and 0 <= int(m[1]) <= int(m[2]) and int(m[2]) > 0, "POSITIVE_PASS_ATTEMPTS_PROVE_APPEARANCE")
            fact = dict(kind="EXPLICIT_STAT_AND_PARTICIPATION", participation="played", statistic="pass_td", value=int(value),
                source_field="TD", source_pointer=f"/boxscore/players/{ti}/statistics/{si}/athletes/{ai}/stats/{column}",
                participation_pointer=f"/boxscore/players/{ti}/statistics/{si}/athletes/{ai}/stats/{group['labels'].index('C/ATT')}",
                participation_value=attempts, participation_rule="Positive official passing attempts; not inferred from a missing field.")
        else:
            story = html.unescape(re.sub(r"<[^>]*>", " ", data["article"]["story"]))
            story = re.sub(r"\s+", " ", story)
            article = data["article"]
            require(story.count(DNP_QUOTE) == 1 and article["type"] == "Recap"
                and instant(event["kickoff"]) < instant(article["published"]) <= instant(article["lastModified"]) <= instant(ref["observed_at"]), "EXPLICIT_GAME_RECAP_DNP_REQUIRED")
            identity_rows = [inj["athlete"] for team in data.get("injuries", []) for inj in team.get("injuries", [])
                if str(inj.get("athlete", {}).get("id")) == case["espn_athlete_id"]]
            require(len(identity_rows) == 1 and identity_rows[0]["displayName"] == case["name"], "RECAP_PLAYER_IDENTITY_CORROBORATION")
            # A current injury designation is deliberately not participation proof.
            fact = dict(kind="EXPLICIT_DNP_RECAP", participation="dnp", statistic="rec_yd", value=None,
                source_pointer="/article/story", quote=DNP_QUOTE, article_id=article["id"],
                article_published=article["published"], article_revised=article["lastModified"],
                participation_rule="Explicit game-bound final recap says played without this identity-bound athlete; current injury status ignored.")
        out[key] = dict(identity=case, event=event, source=source, fact=fact,
            settlement="STATISTICAL_ONLY;BOOKMAKER_RULES_AND_SETTLEMENT_UNVERIFIED", history_admission_allowed=False)
    return dict(schema_version="displayed-selection-reviewed-adjudications-v1", version=GRADING_VERSION,
                identity_witness=witness, cases=out,
                scope="Two explicit grading adjudications only. Original source bodies inspected; public safe projections do not claim independent raw-body reopening.")


def load_evidence(root):
    body = read(Path(root) / EVIDENCE_PATH, 128 << 10)
    require(digest(body) == EVIDENCE_SHA256, "REVIEWED_ADJUDICATION_BYTES_CHANGED")
    evidence = json.loads(body)
    require(evidence["version"] == GRADING_VERSION and set(evidence["cases"]) == set(CASES), "REVIEWED_ADJUDICATION_VERSION")
    return evidence


def selection_identity(item, side=None):
    return (item.get("game_id"), item.get("player_id"), item.get("key"), side or item.get("direction"),
            item.get("line_from"), item.get("line"))


def source_model(item):
    return item.get("model_version") or item.get("reference_model")


def evidence_binding(state, case):
    return dict(state=state, case_sha256=digest(canonical(case)),
        evidence_path="data/displayed-selection-attribution-v1/ADJUDICATIONS_V1.json",
        source_url=case["source"]["url"], raw_source_sha256=case["source"]["raw_sha256"],
        observed_at_utc=case["source"]["observed_at_utc"],
        source_pointer=case["fact"]["source_pointer"], fact_kind=case["fact"]["kind"],
        participation=case["fact"]["participation"])


def adjudicate(archive, who, pick, side, entry, evidence):
    value, outcome = grade._prop_result(pick, side, entry)
    original = dict(actual=value, result=outcome)
    matching = [x for x in evidence.get("cases", {}).values() if
        (archive["season"], archive["week"], who["game_id"], who["id"], pick["key"]) ==
        tuple(x["identity"][k] for k in ("season", "week", "game_id", "player_id", "statistic"))]
    if not matching:
        return value, outcome, original, None
    require(len(matching) == 1, "DUPLICATE_SOURCE_ADJUDICATION")
    case = matching[0]; identity, fact = case["identity"], case["fact"]
    require((who.get("team"), who.get("opp"), who.get("pos")) ==
            (identity["team"], identity["opponent"], identity["position"]), "ADJUDICATION_ROLE_TEAM_IDENTITY")
    status = grade.participation(entry)
    if fact["participation"] == "dnp":
        if status == "played":
            return None, "unresolved", original, evidence_binding("CONFLICT_PLAYED_VS_DNP", case)
        value, outcome = grade._prop_result(pick, side, dict(participation_status="dnp",
            participation_source=case["source"]["raw_sha256"], stats={}))
    else:
        require(fact["kind"] == "EXPLICIT_STAT_AND_PARTICIPATION" and fact["participation"] == "played"
            and type(fact["value"]) is int and fact["value"] >= 0, "QUALIFIED_EXPLICIT_INTEGER_REQUIRED")
        if status == "dnp" or value is not None and value != fact["value"]:
            return None, "unresolved", original, evidence_binding("CONFLICT_NATIVE_VS_REVIEWED", case)
        value = round(fact["value"], 2)
        outcome = grade.result(side, value, pick["line"])
    return value, outcome, original, evidence_binding("SOURCE_ADJUDICATION", case)


def grade_list(archive, stats, final_games, picks, evidence, *, ranking_hash=None, policy_hash=None, selector=None):
    people = {p["id"]:p for p in archive["players"]}; output = {}
    for side in ("over", "under"):
        graded = []
        for ordinal, pick in enumerate(picks[side]):
            require(pick.get("direction", side) == side and pick.get("line_from") in ("dk", "sleeper")
                and type(pick.get("line")) in (int, float) and math.isfinite(pick["line"]), "REAL_LINE_SELECTION_REQUIRED")
            who = people.get(pick["player_id"])
            require(who is not None and who["game_id"] == pick["game_id"], "FROZEN_PLAYER_GAME_REQUIRED")
            entry = grade._bound_stats(archive, who, stats.get(who["id"]), game_id=pick["game_id"])
            if pick["game_id"] not in final_games or who.get("late"):
                value, result, original, amendment = None, "unresolved", dict(actual=None,result="unresolved"), None
            else:
                value, result, original, amendment = adjudicate(archive, who, pick, side, entry, evidence)
            graded.append(dict(selection_ordinal=ordinal, player_id=pick["player_id"], game_id=pick["game_id"],
                name=who["name"], key=pick["key"], direction=side, line=pick["line"], line_from=pick["line_from"],
                decision_projection=pick.get("adj"), actual=value, result=result, original_native=original,
                model_version=source_model(pick), model_provenance="EXPLICIT_SELECTION_TAG" if source_model(pick) else "UNKNOWN_NOT_RETAINED",
                forecast_source=pick.get("forecast_source") or "UNKNOWN_NOT_RETAINED", forecast_product=pick.get("product", "NOT_RETAINED"),
                exact_base_and_factor="NOT_RETAINED_IN_THIS_SELECTION_RECORD",
                selector_version=selector or "UNKNOWN_NOT_RETAINED", selector_policy_sha256=policy_hash,
                ranking_sha256=ranking_hash, grading_version=GRADING_VERSION, underlying_grader=grade.GRADING_VERSION,
                adjudication=amendment, settlement_status="STATISTICAL_ONLY_NOT_VENUE_VERIFIED"))
        output[side] = dict(grade.tally(row["result"] for row in graded), selected=len(graded), picks=graded,
            forecast_sources={key:sum(row["forecast_source"]==key for row in graded) for key in sorted({str(row["forecast_source"]) for row in graded})})
    return output


def archive_history(root, record, evidence):
    old_weeks = {(w["season"],w["week"]):w for w in record["weeks"]}; rows = []; model_counts = {}
    for path in sorted((Path(root) / "output/data/archive").glob("2026_w*.json")):
        archive = load(path)
        if not 4 <= archive["week"] <= 12:
            continue
        raw_hash = digest(read(path)); week = old_weeks[(archive["season"], archive["week"])]
        for side in ("over", "under"):
            old = {selection_identity(x, side):x for x in week["top_"+side]["picks"]}
            require(len(old) == len(week["top_"+side]["picks"]), "DUPLICATE_ORIGINAL_GRADED_SELECTION")
            for ordinal, pick in enumerate(archive["picks"][side]):
                saved = old.get(selection_identity(pick, side))
                require(saved is not None, "ORIGINAL_ARCHIVE_GRADE_MEMBERSHIP")
                model = source_model(pick); label = model or "UNKNOWN_NOT_RETAINED"
                model_counts[label] = model_counts.get(label, 0) + 1
                corrected = dict(actual=saved["actual"], result=saved["result"])
                amendment = None
                for case in evidence["cases"].values():
                    identity = case["identity"]
                    if (archive["season"],archive["week"],pick["game_id"],pick["player_id"],pick["key"]) == tuple(identity[k] for k in ("season","week","game_id","player_id","statistic")):
                        # Only append the qualified new W12 adjudication; all other
                        # original grades are retained, not silently reforecast.
                        stats = load(Path(root) / f"data/cache/stat-keys-presence-strict-v3/stats_{archive['season']}_{archive['week']:02d}.json")
                        who = next(p for p in archive["players"] if p["id"] == pick["player_id"])
                        entry = grade._bound_stats(archive, who, stats.get(who["id"]), game_id=pick["game_id"])
                        value, result, _, amendment = adjudicate(archive, who, pick, side, entry, evidence)
                        corrected = dict(actual=value,result=result)
                rows.append(dict(season=archive["season"],week=archive["week"],ordinal=ordinal,side=side,
                    identity=list(selection_identity(pick,side)),archive_sha256=raw_hash,name=saved["name"],
                    decision_projection=pick.get("adj"),model_version=model,selector_version="UNKNOWN_NOT_RETAINED",
                    original_grading_version=week.get("grading_version",record.get("grading_version","UNKNOWN_NOT_RETAINED")),
                    original=dict(actual=saved["actual"],result=saved["result"]),corrected=corrected,
                    correction_grading_version=GRADING_VERSION if amendment else None,adjudication=amendment))
    totals = lambda field: {side:grade.tally(row[field]["result"] for row in rows if row["side"]==side) for side in ("over","under")}
    return dict(scope="2026W4–12 immutable archived selections, not today's full-model performance record.",
                original_totals=totals("original"), corrected_totals=totals("corrected"),model_counts=model_counts,rows=rows,
                regrading_scope="Only named supplemental W12 cases appended; other existing frozen grades preserved.")


def first_six(root, archive, stats, finals, evidence):
    base = Path(root)/"output/data/weekly-selected-rankings"
    body = read(base/(FIRST_RANK+".json")); receipt_body = read(base/(FIRST_RECEIPT+".receipt.json"))
    require(digest(body)==FIRST_RANK and digest(receipt_body)==FIRST_RECEIPT,"ORIGINAL_FIRST_SIX_BYTES")
    snapshot,receipt=json.loads(body),json.loads(receipt_body)
    host_path=Path(root)/"output/data/displayed-selection-attribution-v1/FIRST_SIX_HOST_PROOF_V1.json"
    host_body=read(host_path,16384);require(digest(host_body)==FIRST_HOST_SHA256,"FIRST_SIX_HOST_PROOF_BYTES")
    host=json.loads(host_body)
    require(host["workflow_run_id"]==45718019312 and host["job_id"]==139568963092
        and host["published_head"]=="6815eaa3e3b57eacc4833f43a5710c7bc09d49a5"
        and host["run_status"]=="completed" and host["run_conclusion"]=="success","FIRST_SIX_HOSTED_PUBLICATION")
    require(receipt["sha256"]==FIRST_RANK and receipt["bytes"]==len(body),"ORIGINAL_FIRST_SIX_RECEIPT")
    picks=snapshot["picks"]["under"][:6]
    earliest=min(instant(p["kickoff_utc"]) for p in picks)
    require(len(picks)==6 and instant(receipt["published_at"])<earliest
        and all(instant(p["selected_at"])<earliest for p in picks),"FIRST_SIX_NOT_FROZEN_PRESLATE")
    require(instant(host["run_created_at"])<=instant(host["run_started_at"])<=instant(host["publication_fence_at"])<=instant(host["run_completed_at"])<earliest,"FIRST_SIX_SERVER_PERSISTENCE_BEFORE_KICKOFF")
    graded=grade_list(archive,stats,finals,{"over":[],"under":picks},evidence,
        ranking_hash=FIRST_RANK,policy_hash=snapshot["policy_sha256"],selector=snapshot["policy"]["version"])["under"]
    results=[r["result"] for r in graded["picks"]]
    ticket="hit" if all(x=="hit" for x in results) else "miss" if "miss" in results else "unresolved"
    return dict(procedure="NOV25_UNDER_FIRST_SIX_SNAPSHOT_V1",original_commit="6815eaa3e3b57eacc4833f43a5710c7bc09d49a5",
        ranking_sha256=FIRST_RANK,receipt_sha256=FIRST_RECEIPT,frozen_at=receipt["published_at"],earliest_kickoff=earliest.isoformat(),
        hosted_publication_proof=host,hosted_proof_sha256=FIRST_HOST_SHA256,
        ordered_legs=graded["picks"],tally={k:v for k,v in graded.items()if k!="picks"},ticket_result=ticket,
        ticket_contract="Statistical all-six-hit record; price, venue settlement and payout unverified. No later leg replacement.")


def build_report(root, evidence=None):
    root=Path(root);evidence=evidence if evidence is not None else load_evidence(root)
    board=load(root/"output/data/week.json");pointer=load(root/"output/data/weekly-selected-rankings.json",4096)
    require(re.fullmatch(r"weekly-selected-rankings/[a-f0-9]{64}\.json",pointer["path"]),"RANKING_PATH")
    rank_body=read(root/"output/data"/pointer["path"],256<<10);ranking=json.loads(rank_body)
    require(digest(rank_body)==pointer["sha256"] and len(rank_body)==pointer["bytes"]
        and ranking["display_board_sha256"]==pointer["display_board_sha256"]==digest(canonical(board))
        and ranking["policy_sha256"]==digest(canonical(ranking["policy"]))
        and (ranking["season"],ranking["week"])==(board["season"],board["week"]),"EXACT_DISPLAYED_RANKING_BINDING")
    archive_path=root/f"output/data/archive/{board['season']}_w{board['week']:02d}.json"
    archive=load(archive_path);stats=load(root/f"data/cache/stat-keys-presence-strict-v3/stats_{board['season']}_{board['week']:02d}.json")
    finals={g["id"] for g in board["games"] if g.get("state")=="post" and g.get("completed")is True and re.fullmatch(r"Final(?:/\d*OT)?",g.get("detail",""))}
    displayed=grade_list(archive,stats,finals,ranking["picks"],evidence,ranking_hash=pointer["sha256"],
        policy_hash=ranking["policy_sha256"],selector=ranking["policy"]["version"])
    record=load(root/"output/data/track_record.json");history=archive_history(root,record,evidence)
    current=next(w for w in record["weeks"]if(w["season"],w["week"])==(board["season"],board["week"]))
    original={s:current['top_'+s]for s in ('over','under')}
    corrected=grade_list(archive,stats,finals,archive["picks"],evidence)
    membership={}
    for side in ('over','under'):
        typed={selection_identity(p,side)for p in ranking['picks'][side]};old={selection_identity(p,side)for p in archive['picks'][side]}
        membership[side]=dict(common=len(typed&old),typed_only=[list(x)for x in sorted(typed-old)],archive_only=[list(x)for x in sorted(old-typed)])
    ticket=first_six(root,load(root/'output/data/archive/2026_w12.json'),load(root/'data/cache/stat-keys-presence-strict-v3/stats_2026_12.json'),
                     {g['id']for g in board['games']if g.get('state')=='post'and g.get('completed')is True},evidence) if board['season']==2026 and board['week']==12 else None
    return dict(schema_version=VERSION,grading_version=GRADING_VERSION,underlying_grader=grade.GRADING_VERSION,
        reviewed_history_source_pin=SOURCE_PIN,season=board['season'],week=board['week'],ranking_sha256=pointer['sha256'],
        display_board_sha256=ranking['display_board_sha256'],policy_sha256=ranking['policy_sha256'],
        displayed=displayed,archive=dict(original=original,corrected=corrected,membership_difference=membership),
        archive_history=history,first_six=ticket,adjudication_evidence_sha256=digest(canonical(evidence)+b'\n'),
        adjudication_evidence_path='data/displayed-selection-attribution-v1/ADJUDICATIONS_V1.json',
        original_inputs=dict(board_sha256=digest(read(root/'output/data/week.json')),archive_sha256=digest(read(archive_path)),
            stats_sha256=digest(read(root/f"data/cache/stat-keys-presence-strict-v3/stats_{board['season']}_{board['week']:02d}.json")),
            original_track_record_sha256=digest(read(root/'output/data/track_record.json')),
            grader_sha256=digest(read(root/'pull/grade.py')),stat_extractor_sha256=digest(read(root/'pull/scoring.py'))),
        scope='Actual immutable displayed ranking and separately identified archive/first-six lists. No forecast, selection membership or original grade is overwritten.',
        source_limits='ESPN final-outcome/recap facts observed Dec1 are grading evidence, not authenticated original forecast-time inputs. Venue-specific settlement remains unverified.')


def publish_report(root, report):
    root=Path(root);folder=root/'output/data/displayed-selection-attribution-v1';body=canonical(report)+b'\n';key=digest(body)
    immutable(folder/(key+'.json'),report)
    pointer=dict(schema_version='displayed-selection-attribution-pointer-v1',path='data/displayed-selection-attribution-v1/'+key+'.json',
        sha256=key,bytes=len(body),season=report['season'],week=report['week'],ranking_sha256=report['ranking_sha256'],
        display_board_sha256=report['display_board_sha256'],policy_sha256=report['policy_sha256'])
    # Replace only this derived discovery pointer; immutable reports remain.
    path=folder/'pointer.json';temporary=folder/'.pointer.tmp'
    require(not temporary.exists(), 'DERIVED_POINTER_TEMP_EXISTS')
    with temporary.open('xb')as stream:stream.write(canonical(pointer)+b'\n');stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)
    return pointer


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--private-source-dir',type=Path,help='Only to derive/review the two new safe source projections; no network acquisition')
    args=parser.parse_args()
    if args.private_source_dir:
        evidence=project_sources(args.root,args.private_source_dir)
        immutable(args.root/EVIDENCE_PATH,evidence)
        print(json.dumps({'projection_sha256':digest(read(args.root/EVIDENCE_PATH)), 'state':'DERIVED_REQUIRES_EXACT_CODE_REVIEW_BINDING'}));return
    report=build_report(args.root);pointer=publish_report(args.root,report)
    print(json.dumps({'state':'VERSIONED_DERIVED_REPORT_WRITTEN','pointer':pointer,
        'displayed':{s:{k:v for k,v in x.items()if k!='picks'}for s,x in report['displayed'].items()}}))


if __name__=='__main__':main()
