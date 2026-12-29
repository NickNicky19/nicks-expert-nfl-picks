"""Private offline assembler. No feed requests, issue hook, training, publishing or wagering.

Trust roots are release constants, never field assertions from the input.
One file per registered origin/revision. Local readback cannot prove server persistence.
"""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re

SCHEMA = "website-qualification-v1"
# A future reviewed release must pin the exact run inputs AND independent validation.
# No activation on historical replay, self-asserted p-values or a hash alone.
ADMISSIONS = frozenset()
BODIES = ("schedule", "issue", "board", "eligibility", "prices", "rules", "model",
          "training", "workload", "review", "settlement")
BLOCKS = {"disabled", "unavailable", "failed", "stale", "partial", "identity_conflict", "unverified"}


def encode(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def clock(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("naive clock")
    return result


def numeric(x):
    return type(x) in (float, int) and math.isfinite(x)


def evaluate(meta, bodies, observed):
    """Hash real bodies, including unavailable inputs as null. Prices are decimal straight offers."""
    origin = meta["origin"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", origin):
        raise ValueError("unsafe origin")
    refs = {k: sha(bodies[k]) if bodies.get(k) else None for k in BODIES}
    trust = sha(encode([meta, refs]))
    row = dict(schema=SCHEMA, meta=meta, bindings=refs, commitment=trust, read_at=observed,
               qualified=[], decisions=[], expected=meta.get("expected"), evaluated=0, reasons=[])
    reasons = row["reasons"]

    def stop(state, reason):
        reasons.append(reason)
        row.update(state=state, qualified=[], qualified_count=0)
        return row

    if meta.get("state") in BLOCKS:
        return stop(meta["state"], "UPSTREAM_" + meta["state"].upper())
    if meta.get("state") not in ("loaded", "empty"):
        return stop("failed", "UNKNOWN_FEED")
    try:
        if any(refs[k] is None for k in BODIES if k != "review"):
            return stop("partial", "MISSING_BODY")
        decision, cutoff, deadline, issued, persisted, kickoff, board, expiry = [
            clock(meta[k]) for k in ("decision", "cutoff", "deadline", "issue_time", "persisted",
                                     "first_kick", "generated", "expires")]
        now = clock(observed)
        if not (board <= cutoff <= decision <= issued <= persisted <= deadline < kickoff
                and persisted <= now and decision < expiry <= kickoff):
            return stop("failed", "CLOCK_ORDER")
        if now >= expiry or (decision - board).total_seconds() > 900:
            return stop("stale", "EXPIRED_BOARD")
        def unique(obj):
            d = dict(obj)
            if len(d) != len(obj):
                raise ValueError("duplicate JSON key")
            return d
        def read(key):
            return json.loads(bodies[key], object_pairs_hook=unique)
        entries, eligible = read("prices"), read("eligibility")
        if (type(row["expected"]) != int or not isinstance(entries, list) or not isinstance(eligible, list)
                or len(entries) != row["expected"] or len(eligible) != len(entries)
                or bool(entries) != (meta["state"] == "loaded")):
            return stop("partial", "COVERAGE")
        seen = set()
        for pair, policy in zip(entries, eligible):
            over, under = pair["over"], pair["under"]
            fields = ("season","week","event","team","opponent","athlete","market","period",
                      "operator","product","line","offer","observed","revision")
            identity = {key: over[key] for key in fields}
            if (any(over[k] != under[k] or over[k] is None or over[k] == "" for k in fields)
                    or policy["identity"] != identity or over["side"] != "over" or under["side"] != "under"
                    or policy["side"] not in ("over","under") or over["team"] == over["opponent"]
                    or over["operator"] != "DraftKings" or over["product"] != "ordinary_single"
                    or over["period"] != "full_game_ot" or not numeric(over["line"])
                    or over["line"] % 1 != .5 or over["season"] != meta["season"] or over["week"] != meta["week"]):
                return stop("identity_conflict", "PAIR")
            key = encode([over[k] for k in fields[:10]])
            if key in seen:
                return stop("identity_conflict", "DUPLICATE")
            seen.add(key)
            tick = clock(over["observed"])
            if tick > cutoff:
                return stop("failed", "AFTER_CUTOFF")
            if (decision - tick).total_seconds() > 300 or (now - tick).total_seconds() > 300:
                return stop("stale", "PRICE_AGE")
            decimal, opposing = [pair[s]["decimal"] for s in ("over","under")]
            if not all(numeric(x) and x > 1 for x in (decimal, opposing)) or 1/decimal + 1/opposing < 1:
                return stop("failed", "ODDS")
            dec = pair[policy["side"]]["decimal"]
            p, lo = policy["probability"], policy["lower"]
            if not numeric(p) or not numeric(lo) or not 0 <= lo <= p <= 1:
                return stop("failed", "PROBABILITY")
            blocked = [k for k in ("eligible","role","participation","consensus","executable","terms")
                       if policy.get(k) is not True]
            if lo * dec <= 1 + 1e-12:
                blocked.append("LOWER_BOUND")
            if not refs["review"] or trust not in ADMISSIONS:
                blocked.append("NO_INDEPENDENT_ADMISSION")
            case = dict(identity=identity, side=policy["side"], price=dec, break_even=1/dec,
                        fair=(1/dec)/(1/decimal + 1/opposing), estimated_net=p*dec-1,
                        lower=lo, blocked=blocked)
            row["decisions"].append(case)
            row["evaluated"] += 1
            if not blocked:
                row["qualified"].append(case)
        row.update(state="evaluated_with_output" if row["qualified"] else "evaluated_empty",
                   qualified_count=len(row["qualified"]))
        if not entries:
            reasons.append("NO_ELIGIBLE_OFFERS")
        elif not row["qualified"]:
            reasons.append("ALL_BLOCKED")
        return row
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return stop("failed", "INVALID_INPUT")


def seal_private(directory, meta, bodies):
    """One local evidence package. Revisions require distinct origin ids. Never overwrite."""
    now = lambda: datetime.now(timezone.utc).isoformat()
    body = evaluate(meta, bodies, now())
    path = Path(directory) / (meta["origin"] + ".json")
    raw = encode(body)
    with os.fdopen(
            os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    reopened = path.read_bytes()
    if reopened != raw:
        raise ValueError("readback mismatch")
    receipt = dict(origin=meta["origin"], sha256=sha(reopened), readback_at=now(), scope="LOCAL_ONLY")
    with os.fdopen(os.open(str(path)+".receipt", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(encode(receipt))
    return receipt
