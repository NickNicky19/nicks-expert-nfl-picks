"""Prepare a private review copy of a future display summary. Never write or publish.

Only a later independent release can clear public use of prices, authenticate
external persistence and pin the exact display digest. A local readback alone
does not authorize use. No receipt or rejected offer body is sent to the UI.
"""
from collections import Counter
from datetime import timedelta
import json

import qualification_receipt_v1 as source


def display(raw, readback, bodies, *, prior=None):
    """Re-evaluate the bytes against their bound inputs before redaction.

    Prior, if supplied, is another (raw, readback, bodies) tuple for this board.
    Keep only its verified last-success clock, never its proposals.
    """
    if source.sha(raw) != readback["sha256"]:
        raise ValueError("RECEIPT_DIGEST")
    d = json.loads(raw)
    meta = d["meta"]
    if (readback["origin"] != meta["origin"] or source.clock(readback["readback_at"]) < source.clock(d["read_at"])
            or source.encode(source.evaluate(meta, bodies, d["read_at"])) != raw):
        raise ValueError("RECEIPT_CHANGED")
    out = dict(schema="qualification-display-v1", state=d["state"], board=d["bindings"]["board"],
               season=meta["season"], week=meta["week"], receipt=readback["sha256"],
               qualified=[], last_success=None)
    if d["state"] in source.BLOCKS:
        if prior:
            older = display(*prior)
            if (older["board"] != out["board"] or older["week"] != out["week"]
                    or older["season"] != out["season"] or not older["last_success"]
                    or source.clock(older["last_success"]) > source.clock(d["read_at"])):
                raise ValueError("INVALID_PRIOR")
            out["last_success"] = older["last_success"]
        return out

    approved = d["qualified"]
    decisions = d["decisions"]
    rejected = [v for v in decisions if v["blocked"]]
    if (len(decisions) != d["evaluated"] or d["expected"] != d["evaluated"]
            or approved != [v for v in decisions if not v["blocked"]]):
        raise ValueError("DISPLAY_ACCOUNTING")
    expiry = source.clock(meta["expires"])
    expiry = min(expiry, source.clock(meta["decision"]) + timedelta(seconds=300))
    for item in decisions:
        expiry = min(expiry, source.clock(item["identity"]["observed"]) + timedelta(seconds=300))
    if expiry <= source.clock(readback["readback_at"]):
        out["state"] = "stale"
        return out

    out.update({k:meta[k] for k in ("decision","issue_time","persisted","deadline","first_kick","cutoff")})
    out.update(expires=expiry.isoformat(), review=d["bindings"]["review"],
               read_at=readback["readback_at"], last_success=readback["readback_at"],
               expected=d["expected"], evaluated=d["evaluated"], priced=len(decisions), excluded=len(rejected),
               exclusions=dict(Counter(code for row in rejected for code in row["blocked"])))
    for row in approved:
        ident = row["identity"]
        projection = {k:ident[k] for k in ("athlete","event","team","opponent","market","line",
                                           "operator","product","period","observed")}
        out["qualified"].append(dict(**projection, side=row["side"], price=row["price"],
                                     lower=row["lower"], offer_binding=source.sha(source.encode(ident))))
    return out
