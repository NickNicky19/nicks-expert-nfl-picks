"""Apply the frozen Website W14 final DNP evidence without editing V1.

Run from the repository root with the directory of FROZEN_RESULTS_V1.json
and its dec14_adjudicated_cases.json, the exact separate DNP evidence JSON
and a fresh output directory. This performs no reselection or model work.
"""
import argparse
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd() / "tools"))
from dec14_frozen import ADMISSION, key, require, w

PARENT_RESULTS = "2aa1d2169c693b3bab335281440d62fcd43a4c6efa6e51ca072b5433dd14e52e"
DNP_SHA256 = "c570d24c1cd35cf094d1d17867e6b4d1007233379b2c9c19775a7bfe888a5f5a"


def participation_delta(parent, addendum, out):
    """Append a bounded DNP overlay. Leave all V1 bytes and decisions in place."""
    source, body = w.read(Path(addendum).parent, Path(addendum).name)
    require(w.sha(body) == DNP_SHA256 and source["parent_sha256"] == ADMISSION,
            "Unbound DNP adjudication")
    report, raw = w.read(parent, "FROZEN_RESULTS_V1.json")
    name = "dec14_adjudicated_cases.json"
    cases, data = w.read(parent, name)
    require(w.sha(raw) == PARENT_RESULTS and w.sha(data) == report["bodies"][name], "Changed parent")
    base = report["editions"]["dec14_adjudicated"]
    changed = []
    shifts = Counter()
    for finding in source["cases"]:
        gid, pid, cat = key(finding)
        require(finding["state"] == "dnp" and finding["actual"] is None and finding["final"] is True
                and finding["participation"] == "dnp" and finding["season"] == 2026 and finding["week"] == 14
                and finding["revision"] == source["revision"] and (gid, pid) == ("401873113", "6803"),
                "Wrong target, unsupported period, or DNP implied a statistic")
        if cat == "anytime_td":
            [(idx, event)] = [(i, r) for i, r in enumerate(cases["event"])
                              if (r["game_id"], r["player_id"]) == (gid, pid)]
            require(event["state"] == "unknown" and not event["available"], "Changed native event")
            changed.append(dict(pointer=f"/event/{idx}", reference_index=event["reference_index"],
                                fields=["state"], trace_sha256=finding["trace_sha256"]))
            continue
        shifts["numerical_coverage"] += 1
        for i, arm in enumerate(base["arms"]):
            [(idx, row)] = [(j, r) for j, r in enumerate(cases["numerical"][i]) if key(r) == (gid, pid, cat)]
            require(row["line_from"] == finding["line_from"] and row["line"] == finding["line"]
                    and row["state"] == "unknown" and row["actual"] is None
                    and all(key(leg) != key(row) for slot in arm["lists"].values() for leg in slot["rows"]),
                    "Changed offer, evidence or membership")
            prefix = f"arms/{i}"
            category = f"{prefix}/categories/{cat}"
            fields = ["state"]
            for stratum in ("all", row["base_source"]):
                shifts[f"{category}/numerical/{stratum}"] += 1
            for product in ("strict", "ordinary"):
                side = row[product]["side"]
                if side is None:
                    require(row[product]["result"] == "abstain", "Unbound abstention")
                    continue
                require(row[product]["result"] == "unknown", "Existing grade conflict")
                fields.append(product+"/result")
                for scope in (prefix, category):
                    for group in (side, "combined"):
                        shifts[f"{scope}/{product}/{group}"] += 1
                if i != 2:
                    shifts[f"{prefix}/versus_full/{product}/control_when_also_selected"] += 1
            changed.append(dict(pointer=f"/numerical/{i}/{idx}", reference_index=row["reference_index"],
                                fields=fields, trace_sha256=finding["trace_sha256"]))

    revisions = []
    for path, count in sorted(shifts.items()):
        old = base
        for part in path.split("/"):
            old = old[int(part)] if isinstance(old, list) else old[part]
        require(old["unknown"] >= count, "Insufficient unknowns")
        revisions.append(dict(pointer="/editions/dec14_adjudicated/"+path,
                              before=dict(unknown=old["unknown"], dnp=old["dnp"]),
                              after=dict(unknown=old["unknown"]-count, dnp=old["dnp"]+count)))
    require(len(changed) == 7 and len({r["pointer"] for r in changed}) == 7, "Unexpected DNP count")
    return w.immutable(out, "FROZEN_DNP_DELTA_V2.json", dict(
        schema_version="website-dec14-frozen-dnp-delta-v2", source_sha256=DNP_SHA256,
        parent_results_sha256=PARENT_RESULTS, parent_cases_sha256=w.sha(data),
        case_changes=changed, field_transition=["unknown", "dnp"], changed_counts=revisions,
        additional_supplemental_keys=3, additional_dnp_targets=3, venues="UNVERIFIED",
        scope="Two numerical targets across three arms and one unavailable anytime event. No outcome value assigned.",
        invariants="V1 bodies, all grades outside these keys, predictions, memberships, abstentions and settled metrics."))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("addendum", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    print(participation_delta(args.parent, args.addendum, args.out))
