"""Offline regression on the 40a41db6 input closure, no public outputs."""
import hashlib
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "pull"))
import archive_grading_v8 as grade

data = root / "output/data"


def stats(season, week):
    path = root / "data/cache/stat-keys-presence-strict-v3" / f"stats_{season}_{week:02}.json"
    return json.loads(path.read_bytes())


def scores(season, week):
    if week == 17:
        return {}
    path = data / "weeks" / f"{season}_w{week:02}.json"
    games = json.loads(path.read_bytes())["games"]
    # The legacy W4 final flag was separately cross-checked on this pinned slate.
    return {g["id"]: (g["home_score"], g["away_score"]) for g in games if g["state"] == "post"
            and g.get("completed", week == 4 and g["detail"].startswith("Final")) is True}


def run():
    pins = json.loads((root / "reports/qualification-audit-v1/inputs.json").read_bytes())
    for rel, expected in pins.items():
        if hashlib.sha256((root / rel).read_bytes()).hexdigest() != expected:
            raise ValueError("Different replay input " + rel)
    doc = grade.grade_all(data / "archive", stats, (2026, 17), set(), scores)
    if {w["week"] for w in doc["weeks"]} != set(range(4, 18)):
        raise ValueError("Archive coverage changed")
    if any(w.get("adjudication", {}).get("conflicts") for w in doc["weeks"]):
        raise ValueError("Source adjudication conflict")
    past = grade.combine([w for w in doc["weeks"] if w["week"] <= 16])
    for product, expected in (("leans",(2844,2536,48,4,0)), ("top_over",(77,71,3,0,5)),
                              ("top_under",(93,56,0,0,7))):
        counts = past[product]
        actual = tuple(counts[k] for k in ("hit","miss","dnp","unresolved","unfilled"))
        if actual != expected or counts["pending_game"] or counts["push"] or counts["void"]:
            raise ValueError(product)
    if doc["weeks"][0]["leans"]["pending_game"] != 253:
        raise ValueError("Week 17 coverage")
    return doc


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, allow_nan=False))
