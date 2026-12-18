"""Read-only Website market exchange from exact public Git objects.

Use a full local Git checkout (or populated partial-clone cache). Never fetch
from an odds endpoint. Run from the repository root:

    python tools/dec14_market_export.py export DEST --ref COMMIT
    python tools/dec14_market_export.py verify DEST

DEST must be fresh. For a later append use --after PREVIOUS_COMMIT on export.
Use --audit-db PATH (the owner's original NFL_observations.sqlite) on verify
for an additional, independent case-by-case check of the 99 sampled boards.
Use --audit-revisions NFL_revision_coverage.csv to verify the full original index.
"""
import argparse
import csv
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import lzma
from pathlib import Path
import sqlite3
import subprocess


VERSION = "website-native-market-exchange-v1"
PATHS = {
    "board": "output/data/week.json",
    "archive": "output/data/archive",
    "closing": "output/data/weeks",
    "schedule": "output/data/teams.json",
}
PLAYER_FIELDS = ("id", "game_id", "name", "pos", "team", "opp", "espn_id", "late",
                 "reference_model", "proj", "proj_ppr", "proj_half", "injury", "injury_part", "issue_state", "issue_generated_at")
GAME_FIELDS = ("id", "home", "away", "w", "kickoff", "state", "reference_model",
               "odds", "ours", "ours_late", "line", "total",
               "issue_state", "issue_generated_at", "kickoff_at_issue", "odds_origin")
DK = "DraftKings via ESPN"
SLEEPER = "Sleeper"
SCHEMA = {
    "version": VERSION,
    "repository": "NickNicky19/nicks-expert-nfl-picks",
    "identity": "Revision and path identify a source edition. Within it use game ID, player ID, category, venue, period, threshold and side. Multiple revisions can carry the same original.",
    "period": "full game",
    "quote_clock": None, "confirmed_side_selectability": None,
    "authenticated_execution_price": None, "venue_settlement": None, "price_ev": None,
    "chronology": "generated_at or saved_at is a board clock. Git commit is a different clock. Neither is the original quote time or hosted issue proof. pre_by_board_clock is diagnostic only.",
    "projection": "Literal proj and adj, source and exact saved forecast_base where present. Website internal thresholds and TD probabilities stay distinct. Never infer a missing base or map legacy fpts to chart PPR.",
    "prop_markets": "dk uses the primary line and dk_open when present. Sleeper uses its own threshold. Both side fields are explicit. Null means unavailable field, not zero, a supplied opposite price or documented venue unavailability.",
    "game_markets": "odds is the source object. Home spread is signed, total is in points, ml_home and ml_away are American odds. ours contains Website projections and model-implied prices, not market quotes.",
    "schedule": "ESPN scoreboard line text and total as supplied. Book and side prices unverified. Event week is w. No line parsed from prose.",
    "scope": "Count board, archived edition, closing and schedule lanes independently. The latter three are distinct evidence views and can overlap the same primary case.",
    "issue_id": "source edition ID, bound to the commit and path. Initial row issue time is unknown where the source may have carried forward an older forecast.",
}


def check(valid, detail):
    if not valid:
        raise ValueError(detail)


def utc(value):
    when = datetime.fromisoformat(value)
    check(when.tzinfo is not None, "Naive clock")
    return when.astimezone(timezone.utc)


def git(*args):
    return subprocess.check_output(["git", "--no-lazy-fetch", "--no-replace-objects", *args])


def revisions(ref, after=None):
    check(git("rev-parse", "--is-shallow-repository").strip() == b"false", "Full Git history required")
    tip = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    history = tip
    if after:
        base = git("rev-parse", "--verify", "--end-of-options", after + "^{commit}").decode().strip()
        git("merge-base", "--is-ancestor", base, tip)
        history = base + ".." + tip
    for lane, path in PATHS.items():
        records = git("log", "--reverse", "--raw", "--no-abbrev", "--no-renames",
                      "--format=%H %cI", history, "--", path)
        for line in records.decode().splitlines():
            if not line:
                continue
            if not line.startswith(":"):
                sha, stamp = line.split()
                continue
            diff, filename = line.split("\t", 1)
            if not filename.endswith(".json"):
                continue
            blob, status = diff.split()[3:]
            if status == "D":
                continue
            yield dict(lane=lane, path=filename, revision=sha, commit_utc=utc(stamp).isoformat(),
                       issue_id=sha + ":" + filename, git_blob=blob)


def read_blob(blob):
    raw = git("cat-file", "blob", blob)
    native = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\x00" + raw).hexdigest()
    check(native == blob, "Wrong Git object")
    return raw


def pair(venue, threshold, unit=None, over=None, under=None):
    return dict(venue=venue, threshold=threshold, period="player_game", price_unit=unit,
                over=over, under=under, over_price_present=over is not None,
                under_price_present=under is not None)


def player_markets(prop):
    offers = []
    if prop.get("line_from") == "dk":
        dk = prop.get("dk_quote") or {}
        check(not dk or dk["close"] == prop["line"], "DK quote/threshold mismatch")
        offer = pair(DK, prop["line"], dk.get("price_unit"), dk.get("over"), dk.get("under"))
        offers.append(dict(offer, opening_threshold=prop.get("dk_open")))
    sl = prop.get("sleeper_quote") or prop.get("sleeper") or {}
    if sl.get("line") is not None:
        offers.append(pair(SLEEPER, sl["line"], sl.get("price_unit", "payout_multiplier"),
                           sl.get("over"), sl.get("under")))
    if prop.get("line_from") == "sleeper" and sl.get("line") != prop.get("line"):
        offers.append(pair(SLEEPER, prop["line"]))
    return offers


def game_markets(odds):
    markets = []
    for kind, line, a, b, price_a, price_b in (
            ("spread", "spread", "home", "away", "spread_home_price", "spread_away_price"),
            ("total", "total", "over", "under", "over_price", "under_price"),
            ("moneyline", None, "home", "away", "ml_home", "ml_away")):
        left, right = odds.get(price_a), odds.get(price_b)
        if (line is None or odds.get(line) is None) and left is None and right is None:
            continue
        unit = "AMERICAN" if not line else odds.get("price_unit")
        markets.append(dict(venue=DK, period="full_game", market=kind, threshold=odds.get(line),
                            threshold_basis="home" if kind == "spread" else line,
                            price_unit=unit, prices={a: left, b: right},
                            price_present={a: left is not None, b: right is not None}))
    return markets


def read_observations(revision, binding):
    """Read post-refresh terms from their own authenticated content address."""
    packed_sha = binding["sha256"]
    path = binding["path"]
    check(path.startswith("issued-editions-v1/") and ".." not in path.split("/")
          and Path(path).name == packed_sha + ".json.gz", "Unexpected edition path")
    body = git("cat-file", "blob", revision + ":output/data/" + path)
    check(len(body) == binding["bytes"] and hashlib.sha256(body).hexdigest() == packed_sha,
          "Wrong market observation artifact")
    raw = gzip.decompress(body)
    check(len(raw) == binding["raw_bytes"] and hashlib.sha256(raw).hexdigest() == binding["raw_sha256"],
          "Wrong decompressed observation")
    payload = json.loads(raw)
    check(payload["schema_version"] == "website-issued-edition-v1", "Unknown observation schema")
    return dict(binding=binding, observed_not_after=payload["market_readback_completed_at"],
                source="SEPARATE_REFRESH_OBSERVATIONS", observations=payload["observations"])


def extract(revision, raw):
    doc = json.loads(raw)
    lane = revision["lane"]
    stamp = doc.get("generated_at") or doc.get("saved_at")
    edition = dict(revision, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                   season=doc["season"], week=doc.get("week"), source_time=stamp,
                   source_time_field="generated_at" if doc.get("generated_at") else "saved_at" if stamp else None,
                   execution_model=doc.get("execution_model"), games=[], players=[], picks=doc.get("picks"))
    if doc.get("issued_edition") and lane == "board":
        edition["refresh"] = read_observations(revision["revision"], doc["issued_edition"])
    games = {}
    for game in (doc["schedule"] if lane == "schedule" else doc.get("games", [])):
        gid = game["id"]
        check(gid not in games, "Duplicate game identity")
        record = {k: game[k] for k in GAME_FIELDS if k in game}
        record["offers"] = game_markets(game.get("odds") or {})
        record["pre_by_board_clock"] = bool(
            lane == "board" and stamp and game.get("state") == "pre" and game.get("kickoff")
            and utc(stamp) <= utc(revision["commit_utc"]) < utc(game["kickoff"]))
        games[gid] = record
        edition["games"].append(record)
    if lane == "schedule":
        return edition
    seen = set()
    for player in doc["players"]:
        record = {k: player[k] for k in PLAYER_FIELDS if k in player}
        record["props"] = []
        for prop in player.get("props", []):
            # Keep the saved point, originating fields, probability and source
            # terms together. Player history values are outside this exchange.
            point = {k: v for k, v in prop.items() if k != "values"}
            point["offers"] = player_markets(prop)
            record["props"].append(point)
        if lane == "closing":
            for metric, line in (player.get("lines") or {}).items():
                if line is not None:
                    record["props"].append(dict(key=metric, offers=[pair(DK, line)]))
        if not record["props"]:
            continue
        for point in record["props"]:
            key = (record.get("game_id"), record["id"], point["key"])
            check(key not in seen, "Duplicate player/event/category")
            seen.add(key)
        edition["players"].append(record)
    return edition


def tally(edition):
    counts = Counter(editions=1, source_bytes=edition["bytes"])
    games = {g["id"]: g for g in edition["games"]}
    for game in games.values():
        odds = game.get("odds") or {}
        for field in ("spread", "total", "ml_home", "ml_away"):
            counts["game_" + field] += int(odds.get(field) is not None)
        if game.get("line") is not None or game.get("total") is not None:
            counts["scoreboard_terms"] += 1
    for player in edition["players"]:
        game = games.get(player.get("game_id"))
        for prop in player["props"]:
            counts["forecast_or_closing_rows"] += 1
            if not player.get("game_id"):
                counts["missing_event_identity"] += 1
            elif game is None:
                counts["no_game_metadata"] += 1
            if prop["offers"]:
                counts["player_market_rows"] += 1
            for offer in prop["offers"]:
                counts["player_observations"] += 1
                counts[offer["venue"]] += 1
                if game and game["pre_by_board_clock"]:
                    counts["pre_by_board_clock"] += 1
                if offer["venue"] == SLEEPER:
                    counts["more_fields"] += int(offer["over_price_present"])
                    counts["less_fields"] += int(offer["under_price_present"])
    return counts


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def export(dest, ref, after=None):
    dest.mkdir(exist_ok=False)
    stream = dest / "observations.ndjson.xz"
    counts = {lane: Counter() for lane in PATHS}
    version_index = []
    with lzma.open(stream, "xb", preset=1) as out:
        for revision in revisions(ref, after):
            raw = read_blob(revision["git_blob"])
            record = extract(revision, raw)
            data = encode(record)
            out.write(data)
            stat = tally(record)
            counts[record["lane"]].update(stat)
            version_index.append(dict(revision, sha256=record["sha256"], output_sha256=hashlib.sha256(data).hexdigest()))
    index = dest / "revisions.ndjson"
    index.write_bytes(b"".join(map(encode, version_index)))
    manifest = dict(SCHEMA, ref=git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip(),
                    after=after, counts=counts, files={})
    for path in (stream, index):
        manifest["files"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return counts


def sample_check(db, edition):
    sha = edition["revision"]
    board = db.execute('SELECT blob, "commit", created, source_rows FROM board WHERE sha=?', (sha,)).fetchone()
    if not board:
        return 0
    check((board[0], utc(board[1]), utc(board[2])) ==
          (edition["git_blob"], utc(edition["commit_utc"]), utc(edition["source_time"])), "Sample revision mismatch")
    terms = db.execute("""SELECT game_id,player_id,metric,venue,threshold,over_multiplier,under_multiplier,
                        dk_open,pre_by_board_clock,provider_point,website_point,primary_venue,primary_line,primary_lean
                        FROM review WHERE sha=?""", (sha,))
    expected = {r[:4]: r[4:] for r in terms}
    size = len(expected)
    games = {g["id"]: g for g in edition["games"]}
    points = 0
    for player in edition["players"]:
        gid = player["game_id"]
        for prop in player["props"]:
            if prop["offers"]:
                points += 1
            for offer in prop["offers"]:
                key = gid, player["id"], prop["key"], offer["venue"]
                observed = (offer["threshold"], offer["over"], offer["under"], offer.get("opening_threshold"),
                            games[gid]["pre_by_board_clock"], prop.get("proj"), prop.get("adj"), prop.get("line_from"),
                            prop.get("line"), prop.get("lean"))
                check(expected.pop(key, None) == observed, f"Sample field mismatch {sha} {key}")
    check(not expected and points == board[3], "Sample coverage mismatch")
    return size


def check_revision_index(dest, path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        required = {x["sha"]: utc(x["commit_utc"]) for x in csv.DictReader(stream)}
    with (dest / "revisions.ndjson").open("rb") as stream:
        covered = {x["revision"]: utc(x["commit_utc"]) for x in map(json.loads, stream) if x["lane"] == "board"}
    check(required.items() <= covered.items(), "Missing or mismatched board revision")
    return {"original_index": len(required), "additional_revisions": sorted(covered.keys() - required.keys())}


def verify(dest, audit_db=None, audit_revisions=None):
    manifest = json.loads((dest / "manifest.json").read_bytes())
    check(set(manifest["files"]) == {"observations.ndjson.xz", "revisions.ndjson"}, "Unexpected file inventory")
    check(manifest["version"] == VERSION, "Unexpected exchange version")
    for name, digest in manifest["files"].items():
        check(hashlib.sha256((dest / name).read_bytes()).hexdigest() == digest, "Export digest mismatch")
    counts = {lane: Counter() for lane in PATHS}
    observations = sampled = 0
    db = sqlite3.connect(audit_db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) if audit_db else None
    with lzma.open(dest / "observations.ndjson.xz", "rb") as stream, (dest / "revisions.ndjson").open("rb") as index:
        for data, identity in zip(stream, index, strict=True):
            receipt = json.loads(identity)
            check(hashlib.sha256(data).hexdigest() == receipt.pop("output_sha256"), "Edition hash mismatch")
            edition = json.loads(data)
            check(all(edition[k] == v for k, v in receipt.items()), "Edition metadata mismatch")
            counts[edition["lane"]].update(tally(edition))
            if db and edition["lane"] == "board":
                n = sample_check(db, edition)
                sampled += int(n > 0)
                observations += n
    check(counts == manifest["counts"], "Coverage mismatch")
    if db:
        check(sampled == db.execute("SELECT count(*) FROM board").fetchone()[0], "Missing sampled revision")
        check(observations == db.execute("SELECT count(*) FROM review").fetchone()[0], "Missing sampled market")
        db.close()
    return dict(readback="PASS", counts=counts, sampled_editions=sampled, sampled_observations=observations,
                revision_coverage=check_revision_index(dest, audit_revisions) if audit_revisions else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("export", "verify"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--after")
    parser.add_argument("--audit-db", type=Path)
    parser.add_argument("--audit-revisions", type=Path)
    args = parser.parse_args()
    if args.operation == "export":
        print(json.dumps(export(args.directory, args.ref, args.after)))
    else:
        print(json.dumps(verify(args.directory, args.audit_db, args.audit_revisions)))
