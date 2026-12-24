"""Extend the December 13 edition diagnostic without editing either archive.

Reuses the locked earlier review. One last prestart commit per event, no
assumption that that commit was viewed or executable. Lines are never replaced
from a later refresh. The output is a statistical reference, not a new issue.
"""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

import dec14_archive_review as history
from dec14_outcomes import check, grade, sha
from dec14_retained import write

PREVIOUS = "80e36c82f1460265ee8f95e3aaf4d6c5e6b3d1844ced794dc7dd81517b1fb737"
MILLER = "e9d50d5762cfa5cf71163c62f2cec621b81004e866150bb3f9a1d7920172f117"


def run(review, miller, out):
    check(sha(review.read_bytes()) == PREVIOUS and sha(miller.read_bytes()) == MILLER, "PARENT_BODIES")
    original = json.loads(gzip.decompress(review.read_bytes()))
    waiver = json.loads(miller.read_bytes())
    old = {r["game_id"]: r for r in original["games"]}
    locks = {}
    additional = grade.supplemental_outcomes()
    for item in waiver["cases"]:
        check(item["state"] == "dnp" and item["actual"] is None, "WAIVER_SCOPE")
        slot, = [r for r in original["rows"][history.START] if
                 (r["game_id"],r["player_id"],r["key"]) ==
                 (item["game_id"],item["player_id"],item["category"])]
        check(slot["grade"] == "unknown" and slot["commit"] == waiver["original"]["commit"]
              and (slot["lean"],slot["line_from"],slot["line"]) ==
                  (item["side"],item["line_from"],item["line"]), "EARLY_ONLY")
    index = {k:v for by_week in grade.verified_int_outcomes().values() for k,v in by_week.items()}
    chosen = {}
    results = []
    weekly = {}
    revisions = original["revisions"]
    for week in range(4,15):
        path = f"output/data/archive/2026_w{week:02}.json"
        retained = history.read(history.CURRENT,path,locks)
        stats = history.read(history.CURRENT,f"data/cache/stat-keys-presence-strict-v3/stats_2026_{week:02}.json",locks)
        games_path = f"output/data/weeks/2026_w{week:02}.json" if week < 14 else "output/data/week.json"
        scores = history.read(history.CURRENT,games_path,locks)
        final = {g["id"]:g for g in scores["games"] if g["state"] == "post" and
                 (g.get("completed") is True or (week == 4 and g.get("detail") == "Final"
                  and "completed" not in g and g["id"] in old))}
        totals = {"earlier":Counter(), "retained":Counter()}
        for game in retained["games"]:
            gid = game["id"]
            if gid not in final or not game["ours"] or game["ours_late"]:
                continue
            cutoff = history.instant(game["kickoff"])
            version = next(r for r in reversed(revisions) if r["week"] == week and
                           history.instant(r["committed_at"]) < cutoff)
            commit = version["commit"]
            if commit not in chosen:
                chosen[commit] = history.read(commit,path,locks)
            earlier = chosen[commit]
            pre, = [g for g in earlier["games"] if g["id"] == gid]
            check(not pre["ours_late"] and history.instant(pre["kickoff"]) == cutoff
                  and history.instant(earlier["saved_at"]) < cutoff, "TIMING")
            check(gid not in old or old[gid]["original"]["commit"] == commit,"EARLIER_REVISION_DRIFT")
            result = dict(game_id=gid, week=week, commit=commit, commit_time=version["committed_at"],
                          saved_at=earlier["saved_at"], home_score=final[gid]["home_score"],
                          away_score=final[gid]["away_score"])
            for lane, arc, g in (("earlier",earlier,pre),("retained",retained,game)):
                terms = history.game_terms(g,final[gid])
                rows = history.prop_rows(arc,gid,stats,index,commit if lane=="earlier" else history.CURRENT)
                counts = Counter()
                for (_,pid,cat), row in rows.items():
                    status = row["grade"]
                    if status == "unknown":
                        key = (2026,week,gid,pid,cat)
                        fact = additional.get(key)
                        if fact:
                            check(fact["team"]==row["team"] and fact["position"]==row["pos"],"GRADE_SCOPE")
                            status = fact["state"] if fact["state"]=="dnp" else grade.result(
                                row["lean"],fact["actual"],row["line"])
                            status = {"hit":"win","miss":"loss"}.get(status,status)
                        elif lane=="earlier" and any(key == (v["season"],v["week"],v["game_id"],v["player_id"],
                                                            v["category"]) for v in waiver["cases"]):
                            status = "dnp"
                    counts[status]+=1
                terms["real_line_props"] = counts
                totals[lane].update(counts)
                result[lane] = terms
            results.append(result)
        weekly[week] = totals
    check(old.keys() <= {r["game_id"] for r in results}, "DROPPED_GAMES")
    summary = {lane:sum((t[lane] for t in weekly.values()),Counter()) for lane in totals}
    check(summary["retained"]["win"] == 2317 and summary["retained"]["loss"] == 2097
          and summary["retained"]["dnp"] == 39, "RETAINED_PARITY")
    out.mkdir(exist_ok=True,parents=True)
    write(out,"EARLIER_GRADE_V2.json",dict(schema="website-last-prestart-adjudicated-v2",
          scope="Final games with witnessed prestart editions. none means no lean, no operator settlement.",
          earlier_review_sha256=PREVIOUS, admission_sha256=grade.ADJUDICATION_SHA256,
          inactive_addendum_sha256=MILLER, retained_revision=history.CURRENT, inputs=locks,
          totals=summary, weekly=weekly, games=results,
          game_summary={lane:history.game_summary(results,lane) for lane in totals}))
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("review","miller","out"):
        parser.add_argument(flag,type=Path)
    options=parser.parse_args()
    run(options.review, options.miller, options.out)
