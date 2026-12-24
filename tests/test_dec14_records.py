"""Final-source boundaries, issued-slot accounting and publisher integration."""
from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"pull"), str(ROOT/"tools")]
import books
import grade
import history_admission_v1 as history
import publication_guard_v1 as guard
import weekly_selected_rankings as ranking


class RecordTests(unittest.TestCase):
    def setUp(self):
        p = dict(id="10", game_id="e", pos="QB", team="A", opp="B",
                 props=[dict(key="pass_int", lean="under", line=.5, line_from="dk")])
        self.archive = dict(week=14, season=2026, games=[dict(id="e", home="A", away="B")],
                            players=[p], picks={"under":[dict(p["props"][0], player_id="10", game_id="e")]})
        self.case = dict(position="QB", team="A", state="known", actual=0)
        self.stats = {"10": {"team":"A", "stats":{"gp":1}}}

    def run_case(self, finals=None):
        return grade.grade_week(self.archive, self.stats, finals, supplements={
            (2026, 14, "e", "10", "pass_int"): self.case})

    def test_issue_never_disappears(self):
        r = self.run_case(set())
        v = r["top_under"]
        self.assertEqual((v["issued"],v["unfilled"],v["pending_game"],v["missing_outcome"]), (1,11,1,0))
        self.assertEqual(v["pending_picks"][0]["rank"], 1)
        self.assertFalse(v["picks"])
        self.assertEqual(grade.combine([r,self.run_case()])["top_under"]["requested"], 24)
        self.archive["players"].clear()
        self.assertEqual(self.run_case()["top_under"]["missing_outcome"], 1)

    def test_only_exact_identity_and_confirmed_appearance(self):
        self.assertEqual(self.run_case()["leans"]["hit"], 1)
        self.stats["10"]["team"]="B"
        self.assertEqual(self.run_case()["leans"]["missing_outcome"], 1)
        self.stats.clear()
        self.assertEqual(self.run_case()["leans"]["missing_outcome"], 1)
        self.case.update(state="dnp",actual=None)
        self.assertEqual(self.run_case()["leans"]["dnp"], 1)
        self.assertEqual(self.run_case()["leans"]["void"], 0)
        self.stats["10"]={"stats":{"tm_off_snp":67}}
        self.assertEqual(self.run_case()["leans"]["dnp"],1)
        self.stats["10"]["stats"]["pass_att"]=1
        self.assertEqual(self.run_case()["leans"]["missing_outcome"],1)
        self.case["position"]="RB"
        self.assertTrue(self.run_case()["adjudication"]["conflicts"])

    def test_native_known_preserved_and_conflict_reported(self):
        self.stats["10"]["stats"]["pass_int"]=1
        row=self.run_case()
        self.assertEqual(row["leans"]["miss"],1)
        self.assertEqual(row["adjudication"]["applied"],[])
        self.assertEqual(len(row["adjudication"]["conflicts"]),1)

    def test_reviewed_grading_only_traces(self):
        data=grade.supplemental_outcomes()
        self.assertEqual(len(data),1407)
        self.assertNotIn((2026,14,"401873113","6803","rec"), data)
        self.assertFalse(any(k[2]=="401873123" for k in data))

    def test_missing_and_invalid_american_prices(self):
        for price in [None,0,False,True,"",1.85,99,100.5]:
            self.assertIsNone(books._american(price))
        self.assertEqual(books._american("-115"), -115)
        self.assertEqual(books._american("+100"), 100)

    def test_create_only_manifest_bound_to_exact_board_archive_and_typed_order(self):
        # Use the original Dec 14 parent for the fixture even after the next refresh.
        import subprocess
        def get(path):
            return subprocess.check_output(["git","--no-replace-objects","-C",str(ROOT),"show",
                "c7708345b171184cc67788d40654d5c0f97aef48:output/data/"+path])
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            data=root/"output/data"
            def put(rel, body):
                dest=data/rel
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(body)
            board=json.loads(get("week.json"))
            now=datetime.fromisoformat("2026-12-14T05:00:00+00:00")
            for g in board["games"]:
                g.update(issue_state="FROZEN_PREVIOUS" if g["state"]=="post" else "NEW_PREGAME",
                         issue_generated_at=board["generated_at"], kickoff_at_issue=g["kickoff"])
            archive=json.loads(get("archive/2026_w14.json"))
            folder="issued-editions-v1/2026/w14"
            binding=history.retain_json(data,folder,dict(schema_version="website-issued-edition-v1",archive=archive),compress=True)
            archive["issued_edition"]=board["issued_edition"]=binding
            put("archive/2026_w14.json", json.dumps(archive).encode())
            put("week.json",history.canonical(board))
            put("track_record.json",b"{}")
            board_hash=guard.sha((data/"week.json").read_bytes())
            prior=json.loads(get("weekly-selected-rankings.json"))
            doc=json.loads(get(prior["path"]))
            for proof in doc["frozen_proofs"]:
                rel="weekly-selected-rankings/"+proof["receipt_sha256"]+".receipt.json"
                body=get(rel)
                put(rel,body)
                name=json.loads(body)["path"]
                put(name,get(name))
            overlay=ranking.overlay
            sel=json.loads(get("weekly-adaptive/"+doc["overlay_sha256"]+".json"))
            sel["canonical_board_sha256"]=sel["display_board_sha256"]=board_hash
            def write(path,record):
                put(Path(path).relative_to(data), overlay.canonical(record))
            overlay.write_public(sel,data,write)
            doc.update(display_board_sha256=board_hash,overlay_sha256=overlay.digest(sel))
            ranking.write_public(doc,data,write,clock=lambda:prior["published_at"])
            issued=guard.bind_edition(root,now=now,write=True)
            self.assertEqual(guard.bind_edition(root,now=now)["sha256"],issued["sha256"])
            with self.assertRaisesRegex(ValueError,"PREGAME_WINDOW_CLOSED"):
                guard.validate_clock(root,datetime.fromisoformat("2026-12-15T01:15:00+00:00"))
            archive["picks"]["over"][0]["line"]+=1
            put("archive/2026_w14.json",json.dumps(archive).encode())
            with self.assertRaisesRegex(guard.FenceError,"ISSUE_ARCHIVE"):
                guard.bind_edition(root,now=now)
