"""Website owner check of the immutable December 4 C preissue package (no fit or publication)."""
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

MODEL = "99e6c1db1c31324b29e5efe812e4db2bcf3f6c35553abdf146bfe37e53a57414"
QUERY = "82554b7501d5f11a8341586949611e1ea9fb8122ea70846a1060e4f3709ac8be"
PRODUCT = "C-M3-v1.1::rec::M3-0::base::MEAN_POINT"


def digest(data):
    if not isinstance(data, bytes):
        data = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(data).hexdigest()


def check(root, weekly, website):
    manifest = json.loads((root / "INPUT_MANIFEST.json").read_bytes())
    source = manifest["source_record_proposal"]
    catalog = manifest["catalog_entry_proposal"]
    body = (root / "CURRENT_MODEL.json.gz").read_bytes()
    query = (root / "QUERY_PROJECTION.json").read_bytes()
    assert len(body) == 124509 and digest(body) == MODEL == catalog["model_bytes_sha256"]
    assert len(query) == 8424 and digest(query) == QUERY
    model = json.loads(gzip.decompress(body))
    query = json.loads(query)
    rows = query["rows"]
    order = manifest["procedure"]["order"]
    assert query["product"] == PRODUCT == catalog["method_id"] and catalog["prediction_functional"] == "expected_mean"
    assert manifest["issued_at"] is None and manifest["event"] == query["event"]
    assert query["event"]["native_event_id"] == "401873096" and query["event"]["game_id"] == "2026_13_KC_LA"
    assert model["kind"] == "count" and model["scale"] == 1 and model["schema"] == "C-NUMERIC-LEAF-v4"
    assert len(rows) == len({r["player_id"] for r in rows}) == 17
    assert query["feature_order"] == order and len(order) == len(model["imputation"]) == 32
    assert manifest["procedure"]["update"] == "H-MULTI/E0_OP32/weekly_first_kickoff/strict_7d"
    assert source["conditional_on"] == "observed_statistical_appearance_v1" == catalog["conditional_on"]
    assert catalog["conditioning_contract_sha256"] == source["conditioning_contract_sha256"] == "f8a4e007e7d1ffbbf636ba02f0194a995b14cffccc750d71fad98973da0d313b"
    policy = json.loads((root / "policy.json").read_bytes())
    assert catalog["source_policy_sha256"] == digest(policy["inputs"]["admission"])
    assert manifest["procedure"]["recipe"] == policy["recipe"]["code"]
    for name, desc in manifest["procedure"]["recipe"].items():
        assert digest((root / name).read_bytes()) == desc["SHA256"]
    for name, path in {"roster": root/"roster", "schedule": root/"schedule", "weekly":weekly}.items():
        raw = path.read_bytes()
        obs = manifest["source_evidence"]["observations"][name]
        assert len(raw) == obs["bytes"] and digest(raw) == obs["sha256"]
        assert obs["observed_UTC"] <= source["information_cutoff_utc"] < "2026-12-04T00:45"
    roster = list(csv.DictReader((root/"roster").open()))
    board = {str(p["id"]): p for p in json.loads(website.read_bytes())["players"] if str(p["game_id"]) == "401873096"}
    games = list(csv.DictReader((root/"schedule").open()))
    assert len([g for g in games if g["espn"]=="401873096" and g["home_team"]=="LA" and g["away_team"]=="KC" and g["week"]=="13"])==1
    assert all(source[k] == digest(v) for k,v in {
        "query_projection_sha256":query,"identity_bridge_sha256":manifest["identity_bridge"],
        "source_contract_sha256":manifest["source_contract"],"source_receipt_sha256":manifest["source_evidence"],
        "procedure_version":manifest["procedure"],"point_profile_sha256":manifest["point_profile"],
        "feature_capture_receipt_sha256":manifest["feature_capture"],"model_version":manifest["model_artifact"],
        "feature_binding_sha256":{"order":order,"rows":rows},
        "query_source_sha256":{"event":query["event"],"ids":manifest["identity_bridge"]}}.items())
    assert all(source[k] == catalog[k] for k in source.keys() & catalog.keys())
    estimates = {}
    for row, identity in zip(rows, manifest["identity_bridge"]):
        assert all(row[k]==v for k,v in identity.items())
        p=board.get(row["sleeper_id"])
        if p is not None:
            assert p.get("espn_id") is None or str(p["espn_id"])==row["espn_player_id"]
            assert p["pos"]==row["position"] in ("TE","WR")
            assert {p["team"],p["opp"]} <= {"KC","LAR","LA"} and p["team"].replace("LAR","LA")==row["team"]
        assert any(r["gsis_id"]==row["player_id"] and r["espn_id"]==row["espn_player_id"]
                   and r["sleeper_id"]==row["sleeper_id"] and r["team"]==row["team"] and r["position"]==row["position"] for r in roster)
        features=row["features"]
        assert len(features)==32 and all(v is None or math.isfinite(v) for v in features)
        vector=[struct.unpack("f",struct.pack("f",imp if x is None else x))[0]
                for x,imp in zip(features,model["imputation"])] + [float(x is None) for x in features]
        assert len(model["trees"])==32
        means=[]
        for t in model["trees"]:
            node=0
            for _ in range(10):
                if t["left"][node]<0: break
                i=t["feature"][node]
                assert 0<=i<64
                node=(t["left"] if vector[i]<=t["threshold"][node] else t["right"])[node]
            else: raise ValueError("Invalid depth")
            values,counts=t["leaves"][str(node)]
            assert len(values)==len(counts)>0 and all(x>=0 and int(x)==x for x in values)
            assert all(x>0 and int(x)==x for x in counts)
            means.append(sum(v*c for v,c in zip(values,counts))/sum(counts))
        prior=model["prior"][row["position"]]
        assert prior["kind"]=="count" and not prior["empty"] and 0<=prior["q"]<1
        estimates[row["player_id"]]=.95*sum(means)/32+.05*prior["q"]/(1-prior["q"])
    return manifest, estimates


if __name__=="__main__":
    _, result=check(*map(Path,sys.argv[1:]))
    print("Verified",len(result),"distinct unrounded conditional expected means.")
