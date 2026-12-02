"""Create reviewer tables from a completed native historical strength replay."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import random
from statistics import mean

from historical_strength_2026 import ARMS, CATS, blob, grade, read, write

STATES = ("hit", "miss", "push", "dnp", "unresolved")


def table(path, rows):
    with path.open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def record(items):
    return grade.tally([p["result"] for p in items])


def counts(t):
    return f"{t['hit']}–{t['miss']} / {t['unresolved']} / {t['dnp']}"


def week_difference(records):
    """Resample complete weeks in pairs, retaining each list's observed denominator."""
    def difference(weeks):
        agg = [sum(row[i] for row in weeks) for i in range(4)]
        return agg[0]/agg[1] - agg[2]/agg[3] if agg[1] and agg[3] else None

    weights = list(records.values())
    rates = [v for row in weights if (v := difference([row])) is not None]
    out = dict(weeks=sorted(records), own_minus_full_pooled=difference(weights),
               equal_week_difference=mean(rates) if rates else None,
               leave_one_week_out={w:difference([v for wk,v in records.items() if w!=wk]) for w in records},
               interval=None, valid_draws=0, seed=20261201, requested_draws=1000)
    if len(weights) >= 2:
        rng = random.Random(20261201)
        estimates = sorted(v for _ in range(1000) if (v := difference(rng.choices(weights, k=len(weights)))) is not None)
        out["valid_draws"] = len(estimates)
        if estimates:
            out["interval"] = [estimates[int(.025*(len(estimates)-1))],estimates[int(.975*(len(estimates)-1))]]
    return out


def publish_tables(source, dest):
    dest.mkdir(parents=True, exist_ok=True)
    boards = {b["origin"]: b for b in read(source, "boards.json")}
    lists = read(source, "graded-lists.json.gz")
    control = {(v["origin"],v["side"]):v for v in lists if v["arm"] == "1"}
    names = {}
    members, stats, combined = [], [], []
    groups = defaultdict(list)
    settlements = {}
    for s in lists:
        b = boards[s["origin"]]
        src = b["source"]
        pointer = (src["revision"],src["path"])
        if pointer not in names:
            names[pointer] = {p["id"]:p.get("name") for p in json.loads(blob(*pointer))["players"]}
        header = {k:s[k] for k in ("week","lane","tier","origin","arm","side")}
        for i,p in enumerate(s["picks"], start=1):
            bet = (s["week"],p["game_id"],p["player_id"],p["key"],s["side"],p["line_from"],p["line"])
            if settlements.setdefault(bet,p["result"]) != p["result"]:
                raise ValueError(f"Conflicting settlement of identical bet {bet}")
            members.append(dict(**header,rank=i,first_six_under=(s["side"]=="under" and i<=6 and len(s["picks"])>=6),
                player=names[pointer].get(p["player_id"]),player_id=p["player_id"],game_id=p["game_id"],category=p["key"],
                book=p["line_from"],line=p["line"],point=p["adj"],score=p["score"],selected_at=p["selected_at"],result=p["result"]))
        if s["arm"] not in ARMS:
            continue
        for product,chosen in [(s["side"],s["picks"])]+([("first_six_under",s["picks"][:6])] if s["side"]=="under" else []):
            counter = control[s["origin"],s["side"]]["picks"]
            if product=="first_six_under":counter=counter[:6]
            def bet_key(p):return (p["game_id"],p["player_id"],p["key"],p["line_from"],p["line"])
            common = len(set(map(bet_key,chosen)) & set(map(bet_key,counter)))
            t, c = record(chosen), record(counter)
            row=dict(**header,model=b["model"],policy=b["policy_sha256"],product=product,
                     selected=len(chosen),**{k:t[k] for k in STATES},full_selected=len(counter),
                     full_hit=c["hit"],full_miss=c["miss"],shared_bets=common,own_only=len(chosen)-common,
                     full_only=len(counter)-common,ticket=s["first_six"]["result"] if product=="first_six_under" else None,
                     full_ticket=control[s["origin"],s["side"]]["first_six"]["result"] if product=="first_six_under" else None)
            stats.append(row)
            groups[s["lane"],s["tier"],b["model"],b["policy_sha256"],s["arm"],product].append(row)
    for (lane,tier,model,policy,arm,product), rs in sorted(groups.items()):
        weeks={r["week"]:(r["hit"],r["hit"]+r["miss"],r["full_hit"],r["full_hit"]+r["full_miss"]) for r in rs}
        assert len(weeks)==len(rs)
        tickets = Counter(r["ticket"] for r in rs if r["ticket"] is not None)
        tickets_delta=None
        if product=="first_six_under":
            settled={"ALL_HIT","FAIL"}
            pairs={r["week"]:(int(r["ticket"]=="ALL_HIT"),1,int(r["full_ticket"]=="ALL_HIT"),1)
                   for r in rs if r["ticket"] in settled and r["full_ticket"] in settled}
            tickets_delta=week_difference(pairs)
        combined.append(dict(ticket_paired_weeks=tickets_delta,lane=lane,tier=tier,model=model,selector_sha256=policy,arm=arm,product=product,
            weeks=sorted(weeks),counts={k:sum(r[k] for r in rs) for k in (*STATES,"selected","full_selected","shared_bets","own_only","full_only")},
            ticket_outcomes=dict(tickets),leg_or_pick_accuracy=week_difference(weeks)))
    table(dest/"ORDERED_MEMBERSHIPS.csv",members)
    table(dest/"WEEKLY_SELECTIONS.csv",stats)
    write(dest,"PAIRED_WEEK_SELECTIONS.json",combined)
    return stats,combined


def render(source,dest,stats,combined):
    metrics=read(source,"metrics.json.gz")
    graded=read(source,"graded-cases.json.gz")
    common=[r for r in graded if r["lane"]=="COMMON" and r["tier"]=="ORIGINAL_INPUT"]
    lines=["# Native matchup-strength results, 2026 Weeks 1–12","",
        "The native run used one retained pre-slate board in each of Weeks 6–12. These are exposed counterfactual selections. Full strength had the strongest W9–12 Under list at 36–9, with three unknowns. No adjustment recorded the most Over wins at 27–20, with one DNP. Every strength hit its first-six ticket only in W12. The actual archived selections retain their own model and grader bindings. Historical quote observation and server persistence are unverified. The three arms are shadow comparisons.","",
        "## Common-origin Top 12 and first-six outcomes","",
        "Each Top 12 cell gives wins–losses / unknowns / statistical DNPs. The first-six column gives winning legs–losing legs / unknowns / DNPs and a weekly all-hit result. Empty future slots receive no replacements. There were no statistical pushes in these weekly lists.","",
        "| Week | Strength | Top Overs | Top Unders | First six | Ticket |","|---|---:|---|---|---|---|"]
    def select(lane,tier,rows):return [r for r in rows if r["lane"]==lane and r["tier"]==tier]
    orig=select("COMMON","ORIGINAL_INPUT",stats)
    for wk in range(6,13):
        for a in ARMS:
            q={r["product"]:r for r in orig if r["week"]==wk and r["arm"]==a}
            lines.append(f"| {wk} | {a} | {counts(q['over'])} | {counts(q['under'])} | {counts(q['first_six_under'])} | {q['first_six_under']['ticket']} |")
    lines+=["","### Cumulative within historical control","",
        "Weeks 6–7 share a build hash and lack an exact model tag. Week 8 used classic-fg-identity-v1. Weeks 9–12 used presence-strict-v2. Each cumulative rate uses only decided selections, with the complete missingness counts beside it.","",
        "| Weeks | Strength | Top Overs | Top Unders | First six | All-hit / failed tickets |","|---|---:|---|---|---|---|"]
    for weeks in ([6,7],[8],[9,10,11,12]):
        for a in ARMS:
            q={r["product"]:r for r in select("COMMON","ORIGINAL_INPUT",combined) if r["weeks"]==weeks and r["arm"]==a}
            row=q["first_six_under"];t=row["ticket_outcomes"]
            lines.append("| "+" | ".join([",".join(map(str,weeks)),a,counts(q["over"]["counts"]),counts(q["under"]["counts"]),counts(row["counts"]),f"{t.get('ALL_HIT',0)} / {t.get('FAIL',0)}"])+" |")
    lines+=["","## Numerical and ordinary-margin results","",
        "This table uses both provider forecasts and historical-average fallbacks. On W9–12, no adjustment had the lowest observed MAE in nine categories. Half strength had the lowest passing-attempt MAE after including history fallbacks. The provider-only panel favored full strength on passing attempts. Only 100 of the 1,853 historical-fallback forecasts across W6–12 had a known outcome. Each arm cell gives category MAE followed by its own ordinary-margin wins–losses. The detailed tables retain RMSE, bias, strict directions, separate Over and Under results, weekly volumes, fallback strata, uncertainty and unknowns.","",
        "| Weeks | Category | Known / available | α 0 MAE · W–L | α 0.5 MAE · W–L | α 1 MAE · W–L |","|---|---|---:|---:|---:|---:|"]
    panels=[q for q in metrics if q["lane"]=="COMMON" and q["tier"]=="ORIGINAL_INPUT" and q["stratum"]=="ALL" and q["arm"] in ARMS]
    for weeks in ([6,7],[8],[9,10,11,12]):
        for k in CATS:
            cells={q["arm"]:q["pooled"] for q in panels if q["category"]==k and sorted(map(int,q["weekly"]))==weeks}
            row=cells["1"]
            def describe(q):
                t=q["margin"]["own"]["combined"]
                return f"{q['MAE']:.3f} · {t['hit']}–{t['miss']}"
            lines.append("| "+" | ".join([",".join(map(str,weeks)),k,f"{row['known']} / {row['available']}",*[describe(cells[a]) for a in ARMS]])+" |")
    lines+=["","## Coverage and evidence limits","","| Common-origin source | Exact points | Known | DNP | Unknown |","|---|---:|---:|---:|---:|"]
    for source_type in sorted({r["source"] for r in common}):
        rows=[r for r in common if r["source"]==source_type and r["points"]]
        known=sum(r["actual"] is not None for r in rows)
        dnp=sum(r["participation"]=="dnp" for r in rows)
        lines.append(f"| {source_type} | {len(rows)} | {known} | {dnp} | {len(rows)-known-dnp} |")
    sq=read(source,"sequential-grades.json.gz")
    lines+=["","W1–3 have no recovered forecast board in the documented search. W4 has a partial native cohort. W5’s pre-slate board exceeded 24 hours and appears in the older-origin tables. Per-game and compact archives have separate horizons. Repeated views and quotes do not add independent observations.","",
        "The later-corrected reconstruction uses eligible prior weeks from a later W13 source and the historical board as a roster proxy. No week qualifies here as authentic event-time v3. Anytime TD bypasses the factor and its supported event grades are in anytime.json.gz. Exact chart PPR is unsupported.","",
        "### Sequential policy","",
        "Each arm carried its own started picks and occupied slots. The counts below are retained pointer changes. A stopped prefix cannot supply a whole-week final list. Missing players in a required complete batch stop the registered sequential wrapper. The first-six results above use the separate common pre-slate snapshot.","",
        "| Week | Executed batches | Stop or scope |","|---|---:|---|"]
    for w in range(1,13):
        n=sum(v["week"]==w for v in sq["batches"])
        reason=sq["stops"].get(str(w),{}).get("reason","All retained pointer changes replayed, with continuity limited to those records" if n else "No qualifying chain")
        lines.append(f"| {w} | {n} | {reason} |")
    lines+=["","[Ordered individual bets](ORDERED_MEMBERSHIPS.csv) · [Weekly lists and tickets](WEEKLY_SELECTIONS.csv) · [Within-control comparisons and week-block uncertainty](PAIRED_WEEK_SELECTIONS.json) · [Native files and hashes](BINDINGS.json)",""]
    (dest/"RESULTS.md").write_text("\n".join(lines))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path);parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    weekly,pooled=publish_tables(args.source,args.destination)
    render(args.source,args.destination,weekly,pooled)
