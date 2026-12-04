"""Read-only extension to the Website/Lab interface. No network, model inputs or ranking writes."""
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys


def digest(b):
    return hashlib.sha256(b if isinstance(b,bytes) else json.dumps(b,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def view(board_bytes,feature_bytes,bundle_bytes,revision):
    board=json.loads(board_bytes)
    evidence=board["history_admission"]
    assert digest(feature_bytes)==evidence["feature_input"]["sha256"] and digest(bundle_bytes)==evidence["factor_bundle"]["sha256"]
    raw=gzip.decompress(bundle_bytes);assert digest(raw)==evidence["factor_bundle"]["raw_sha256"]
    bundle=json.loads(raw);feature=json.loads(feature_bytes)
    assert bundle["cutoff"]==feature["cutoff"] and bundle["input_binding"]==evidence["feature_input"]
    mapping=dict(zip(bundle["record_sha256"],bundle["records"],strict=True))
    assert len(mapping)==len(bundle["records"]) and all(digest(v)==k for k,v in mapping.items())
    bindings=bundle["target_bindings"]; assert all(k==digest(v) for k,v in bindings.items())
    targets=[]
    for p in board["players"]:
        for prop in p["props"]:
            if "factor_binding_sha256" not in prop:
                if prop.get("forecast_base") is not None: raise ValueError("Point lacks trace identity")
                continue
            key=prop["factor_binding_sha256"]; b=bindings[key]; t=mapping[b["factor_trace_sha256"]]
            assert (str(p["id"]),p["pos"],p["opp"],prop["key"])==(b["player_id"],b["position"],b["opponent"],b["category"])
            assert (b["category"],b["opponent"],b["position"],b["target_average"])==(t["category"],t["opponent"],t["position"],t["target_average"])
            observations=t["included"]; n=t["player_game_n"];assert n==len(observations)==prop["mf_n"]
            assert prop["mf"]==t["factor"] and prop["adj"]==round(prop["forecast_base"]*t["factor"],2)
            assert t["factor"]==round(t["clipped_factor"],3)
            events={r["event_id"] for r in observations if r["event_id"]};assert events==set(t["known_event_ids"])
            fixed_opp_weeks={(r["season"],r["week"]) for r in observations}
            assert len(fixed_opp_weeks)==t["distinct_game_count"]
            state=("NO_QUALIFYING_PEERS" if not n else "SUPPORTED_NEUTRAL" if t["factor"]==1 else "SUPPORTED_NONNEUTRAL")
            earlier=[bundle["observations"][r["observation_ref"][0]][r["observation_ref"][1]] for r in observations]
            assert all(x["week"]<board["week"] and x["season"]==board["season"] and x["opponent"]==b["opponent"] for x in earlier)
            exact=sum(bool(r["event_id"]) for r in observations)
            targets.append(dict(event=p["game_id"],player=str(p["id"]),position=p["pos"],category=prop["key"],opponent=p["opp"],
                target_binding=key,trace=b["factor_trace_sha256"],source_type=prop["forecast_base_source"],
                exact_base=prop["forecast_base"],issued_value=prop["adj"],target_average=b["target_average"],
                target_history_known=len(b["known_history"]),target_eligible_games=b["eligible_games"],target_unknown_components=b["unknown_components"],
                peer_player_games=n,distinct_nfl_games_fixed_opponent_week=len(fixed_opp_weeks),distinct_original_event_ids=len(events),
                peer_game_id_known=exact,peer_game_id_missing=n-exact,peer_membership_sources=dict(Counter(r["membership_basis"] for r in earlier)),
                peer_other_games_known=sum(r["other_known"] for r in observations),peer_other_games_unknown=sum(r["other_unknown"] for r in observations),
                partial_game_identity=exact<n,actual_sum=t["actual_total"],expected_sum=t["expected_total"],raw_ratio=t["raw_ratio"],
                shrunk=t["shrunk_factor"],clipped=t["clipped_factor"],rounded=t["factor"],shrinkage_numerator=t["shrinkage_numerator"],
                shrinkage_denominator=t["shrinkage_denominator"],before_rounding_was_clipped=t["shrunk_factor"]!=t["clipped_factor"],
                evidence_state=state,neutral_reason=t["neutral_reason"],excluded=t["exclusion_counts"],
                actual_route_snap_or_health_exposure="UNVERIFIED",matchup_value_as_model_feature="NOT_ADMITTED"))
    assert len(targets)==len({(r["player"],r["event"],r["category"]) for r in targets})
    return dict(schema="website-lab-read-only-factor-evidence-v2",source_git_revision=revision,board_sha256=digest(board_bytes),
                season=board["season"],week=board["week"],issued_board_generated_at=board["generated_at"],
                feature_cutoff=feature["cutoff"],board_first_persisted_at=None,observation_clock_scope="See original source/version receipt for each input; generation time is not server proof.",
                history_view_version=feature["view_version"],source_index_sha256=feature["source_index_sha256"],factor_bundle=evidence["factor_bundle"],
                feature_input=evidence["feature_input"],source_validation=feature["source_validation"],
                snapshot_scope="Published ordinary point inputs; fixed-opponent season-week count and exact source-event count carried separately.",
                rows=targets)


if __name__=="__main__":
    board,features,bundle,revision,path=sys.argv[1:]
    output=view(*(Path(p).read_bytes() for p in (board,features,bundle)),revision)
    with Path(path).open("xb") as f:
        f.write(gzip.compress(json.dumps(output,separators=(",",":"),allow_nan=False).encode(),mtime=0))
    rows=output["rows"]
    print("targets",len(rows),"traces",len({r["trace"] for r in rows}),"base",Counter(r["source_type"] for r in rows),
          "endpoint",Counter(r["rounded"] for r in rows if r["rounded"] in (.75,1,1.25)),
          "support",Counter(r["evidence_state"] for r in rows))
