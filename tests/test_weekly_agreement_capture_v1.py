"""Single-writer agreement issuance on invented slates with real picker/point/clock paths."""
import copy
from datetime import timedelta
from email.utils import format_datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "pull"), str(ROOT / "tests")]
import classic_model_v3 as profile
import weekly_agreement_capture_v1 as agreement
import weekly_comparison_v1 as w
import weekly_adaptive_overlay as overlay
import weekly_selected_rankings as ranking
from reliability import atomic_json
from test_weekly_comparison_v1 import fixture, SOURCE

AT = w.instant("2026-12-09T14:14:00Z")
KICK = "2026-12-11T01:15:00Z"


class AgreementOriginalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.board, _, _ = fixture(self.root, 17)
        for path in ("docs/matchup-strength-v1/PREREGISTRATION_V1.json", agreement.REPORT + "/ADOPTION.json"):
            dest = self.root / path
            dest.parent.mkdir(parents=True)
            dest.write_bytes((ROOT / path).read_bytes())
        self.board.update(week=14, generated_at=w.stamp(AT - timedelta(minutes=3)),
                          execution_model=dict(model=profile.MODEL),
                          history_admission=dict(schema_version=profile.HISTORY_VIEW,
                              view_version=profile.HISTORY_VIEW + "-event-membership", source_index_sha256=profile.SOURCE_INDEX_SHA256))
        self.board["games"][0]["kickoff"] = KICK
        # 15 Unders, one Over with a negative alternative margin, and one
        # full-strength-only eligible Under. Exercise a tied boundary too.
        for ix, player in enumerate(self.board["players"]):
            player["reference_model"] = profile.MODEL
            prop = player["props"][0]
            prop.update(history_view_version=self.board["history_admission"]["view_version"],
                        forecast_base=3, mf=1, adj=3, proj=3)
            if ix == 15:
                prop.update(forecast_base=5, mf=1.25, adj=6.25, proj=5)
            if ix == 16:
                prop.update(adj=2.3, forecast_base=None, mf=1, source="average", proj=None)

    def capture(self, at=AT, schedule_extra=None):
        board = self.board
        data = self.root / "output/data"
        raw = w.canonical(board)
        (data / "week.json").write_bytes(raw)
        rows = [dict(g, w=board["week"]) for g in board["games"]]
        if schedule_extra:
            rows.append(dict(rows[0], id=schedule_extra))
        (data / "teams.json").write_bytes(w.canonical(dict(
            generated_at=board["generated_at"], season=2026, week=14, schedule=rows)))
        made = w.stamp(at - timedelta(seconds=2))
        doc = overlay.prepare_overlay(board, w.sha(raw), [], {}, website_source_sha=SOURCE, prepared_at=made)
        oid = overlay.digest(doc)
        (data / "weekly-adaptive").mkdir(exist_ok=True)
        (data / "weekly-adaptive" / (oid + ".json")).write_bytes(overlay.canonical(doc))
        native = ranking.prepare(board, w.sha(raw), doc, oid, now=made, website_source_sha=SOURCE)
        ranking.write_public(native, data, atomic_json, clock=lambda: made)
        return w.capture_reference(self.root, now=lambda: at)

    def original(self, receipt, at=AT):
        return agreement.prepare(self.root, receipt, clock=lambda: at)

    def seal(self, receipt, server_time, spoof=None):
        body = w.read(self.root, receipt["packet_path"])[1]
        def fetch(url, limit):
            self.assertIn("/agreement/ORIGINAL.json?ref=" + "a"*40, url)
            return (body if spoof is None else spoof), {"Date": format_datetime(server_time, usegmt=True)}
        return agreement.seal(self.root, receipt, "a"*40, self.root / "proof",
                              fetch=fetch, clock=lambda: server_time + timedelta(milliseconds=90))

    def test_real_origins_faces_lists_restricted_control_and_own_server_proof(self):
        receipt = self.capture()
        before = w.read(self.root, receipt["packet_path"])[1]
        result = self.original(receipt)
        doc, raw = w.read(self.root, result["packet_path"])
        self.assertEqual(before, w.read(self.root, receipt["packet_path"])[1])
        self.assertEqual(doc["origin"]["input_cutoff_utc"], "2026-12-09T14:30:00Z")
        self.assertEqual(doc["origin"]["issuance_deadline_utc"], "2026-12-09T16:00:00Z")
        picks = doc["decision"]["picks"]
        self.assertEqual(set(picks), {"0", "0.5", "1", "R0", "R0_common", "R1", "R2"})
        self.assertNotEqual(picks["1"]["under"], picks["R0"]["under"])
        self.assertEqual(doc["decision"]["otherwise_eligible_full_without_three_values"], {"under": 1})
        r2 = picks["R2"]["over"]
        self.assertEqual(len(r2), 1)
        self.assertAlmostEqual(r2[0]["weakest_margin"], (5 - 5.5) / 1.2)
        self.assertEqual(r2[0]["top12_votes"], 1)
        for arm in picks:
            for side in agreement.SIDES:
                self.assertEqual(len({r["player_id"] for r in picks[arm][side]}), len(picks[arm][side]))
                first = doc["first_six"][arm][side]
                self.assertEqual(first["ordered_legs"], picks[arm][side][:6])
                self.assertEqual(first["state"], "FROZEN_SIX" if len(picks[arm][side]) >= 6 else "NO_TICKET_INSUFFICIENT_PICKS")
        prior = self.original(dict(receipt, state="REFERENCE_ALREADY_FROZEN"), at=AT + timedelta(days=2))
        self.assertEqual(prior["state"], "EXISTING_ORIGINAL")
        self.assertEqual(prior["packet_sha256"], w.sha(raw))
        proof = self.seal(result, AT + timedelta(minutes=5))
        self.assertEqual(proof["state"], "ON_TIME_SHADOW_ORIGINAL")
        self.assertEqual(proof["packet_sha256"], w.sha(raw))
        self.assertEqual(proof["persistence_not_after_utc"], "2026-12-09T14:19:01Z")
        late = self.seal(result, w.instant("2026-12-09T16:00:00Z"))
        self.assertEqual(late["state"], "LATE_OR_EXPIRED_SHADOW")
        with self.assertRaisesRegex(ValueError, "IMMUTABLE_SERVER_READBACK"):
            self.seal(result, AT + timedelta(minutes=2), spoof=before)

    def test_established_origin_cannot_be_issued_retroactively(self):
        receipt = self.capture()
        with self.assertRaisesRegex(ValueError, "DEADLINE_OR_EXPIRY"):
            self.original(dict(receipt, state="REFERENCE_ALREADY_FROZEN"), at=AT + timedelta(days=1))
        self.assertFalse(list(self.root.rglob("ORIGINAL.json")))
        with self.assertRaisesRegex(ValueError, "DEADLINE_OR_EXPIRY"):
            self.original(receipt, at=w.instant("2026-12-09T16:00:01Z"))
        self.assertEqual(agreement.inventory(self.root, w.instant("2027-01-07T00:00:00Z"))[0]["state"],
                         "MISSED_NO_ORIGINAL")
        self.assertEqual([x["week"] for x in agreement.inventory(self.root, AT)], list(range(14, 19)))

    def test_incomplete_slate_and_tampered_inputs_reject_without_changing_incumbent(self):
        receipt = self.capture(schedule_extra="missing-nfl-game")
        before = w.read(self.root, receipt["packet_path"])[1]
        with self.assertRaisesRegex(ValueError, "INCOMPLETE_OR_CHANGED_SCHEDULE"):
            self.original(receipt)
        original = json.loads(before)
        strength = self.root / original["strength_shadow"]["path"]
        old = strength.read_bytes()
        strength.write_bytes(old + b" ")
        with self.assertRaisesRegex(ValueError, "INPUT_BODY"):
            self.original(receipt)
        self.assertEqual(before, w.read(self.root, receipt["packet_path"])[1])
        self.assertFalse(list(self.root.rglob("ORIGINAL.json")))

    def test_late_inputs_and_unregistered_week_cannot_issue(self):
        receipt = self.capture(at=w.instant("2026-12-09T14:31:00Z"))
        self.assertEqual(self.original(receipt)["native_state"], "LATE_ORIGIN_SHADOW")
        self.assertEqual(self.original(dict(packet_path="output/data/weekly-comparison-v1/2026/w13/REFERENCE.json"))["state"],
                         "NO_REGISTERED_AGREEMENT_REFERENCE")

    def test_expiry_shorter_than_deadline_and_decision_crossing_deadline(self):
        receipt = self.capture()
        saved = w.read(self.root, receipt["packet_path"])[0]
        binding = saved["strength_shadow"]
        shadow = w.read(self.root, binding["path"])[0]
        shadow["expires_at"] = w.stamp(AT + timedelta(seconds=10))
        body = w.canonical(shadow)
        binding.update(path=agreement.folder(14) + "strength-shadow/" + w.sha(body) + ".json",
                       sha256=w.sha(body), bytes=len(body))
        w.immutable_body(self.root, binding["path"], body)
        # Construct distinct deliberately expired fictional evidence.
        (self.root / receipt["packet_path"]).unlink()
        receipt["packet_sha256"] = w.immutable(self.root, receipt["packet_path"], saved)
        with self.assertRaisesRegex(ValueError, "DEADLINE_OR_EXPIRY"):
            self.original(receipt, at=AT + timedelta(seconds=10))
        clock = iter([AT, AT + timedelta(seconds=10)])
        with self.assertRaisesRegex(ValueError, "GENERATION_FINISHED_LATE"):
            agreement.prepare(self.root, receipt, clock=lambda: next(clock))
        self.assertFalse(list(self.root.rglob("ORIGINAL.json")))

    def test_source_guards_remain_pinned_and_readback_scope_is_agreement_only(self):
        guard = json.loads((ROOT / "config/weekly-derived-selected-policy-v17.json").read_bytes())["website_code_sha256"]
        for name in ("tools/weekly_comparison_v1.py",
                     "tools/weekly_selected_rankings.py", "config/weekly-comparison-v1.json"):
            self.assertEqual(w.sha((ROOT/name).read_bytes()), guard[name])
        self.assertEqual(w.sha((ROOT/"tools/matchup_strength_study_v1.py").read_bytes()),
                         "f4388c6ebe1ce34c17fc28fe23732e5c7c4e6734f7ac77c97c043ab725a0af65")
        url = ("https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/contents/"
               "output/data/weekly-comparison-v1/2026/w14/agreement/ORIGINAL.json?ref=" + "a"*40)
        for bad in (url.replace("w14","w13"), url.replace("agreement/ORIGINAL","REFERENCE"), url.replace("a"*40,"main")):
            with self.assertRaisesRegex(ValueError, "FIXED_SERVER_ROUTE"):
                agreement.fetch_original(bad, 1)

    def test_failed_staging_cannot_publish_partial_original(self):
        receipt = self.capture()
        with patch.object(agreement.os, "fsync", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.original(receipt)
        self.assertFalse(list((self.root / "output").rglob("ORIGINAL.json")))
        self.assertFalse(list(self.root.glob(".agreement-stage-*")))
        self.assertEqual(self.original(receipt)["state"], "NEW_ORIGINAL_PENDING_SERVER_PROOF")

    def test_reopen_existing_commit_within_window_keeps_earlier_proofs(self):
        receipt = self.capture()
        result = self.original(receipt)
        first = self.seal(result, AT + timedelta(seconds=5))
        reopen = self.original(dict(receipt, state="REFERENCE_ALREADY_FROZEN"))
        with patch.object(agreement, "creating_revision", return_value="a"*40) as git_read:
            second = self.seal(reopen, AT + timedelta(minutes=1))
            self.assertEqual(git_read.call_count, 1)
        self.assertEqual(first["packet_sha256"], second["packet_sha256"])
        self.assertNotEqual(first["proof_path"], second["proof_path"])
        self.assertEqual(len(list((self.root / "proof").glob("AGREEMENT-SERVER-*.json"))), 2)
        with patch.object(agreement, "creating_revision") as git_read:
            closed = self.seal(reopen, AT + timedelta(days=1))
            self.assertEqual(closed["state"], "EXISTING_ORIGINAL_WINDOW_CLOSED")
            git_read.assert_not_called()

    def test_policy_cannot_drop_unavailable_or_unselected_strength_points(self):
        receipt = self.capture()
        packet = w.read(self.root, receipt["packet_path"])[0]
        shadow = w.read(self.root, packet["strength_shadow"]["path"])[0]
        native = w.read(self.root, packet["ranking"]["path"])[0]
        shadow["arms"][0]["points"].pop()
        with self.assertRaisesRegex(ValueError, "INCOMPLETE_POINT_CLOSURE"):
            agreement.rankings_from_originals(self.board, native, shadow, packet["origin"], AT)

    def test_started_game_cannot_fill_missing_prior_slots(self):
        receipt = self.capture()
        packet = w.read(self.root, receipt["packet_path"])[0]
        native = w.read(self.root, packet["ranking"]["path"])[0]
        shadow = w.read(self.root, packet["strength_shadow"]["path"])[0]
        board = copy.deepcopy(self.board)
        board["games"][0]["state"] = "in"
        with self.assertRaisesRegex(ValueError, "zero previously occupied"):
            agreement.rankings_from_originals(board, native, shadow, packet["origin"], AT)


if __name__ == "__main__":
    unittest.main()
