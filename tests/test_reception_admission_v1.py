"""Verify literal receiving columns, chronology, role, eligibility and preservation."""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pull"))
import reception_admission_v1 as rec


class TestReceptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.observations, cls.receipt = rec.load_retained_rec_observations()
        cls.obs = next(r for r in cls.observations if r["value"] == 0)
        cls.now = rec.hist.clock(rec.FIRST_CHECK)

    def test_pinned_source_graph(self):
        self.assertEqual(self.receipt["games"], 63)
        self.assertEqual(self.receipt["counts"], {
            "explicit_rows": 995, "explicit_zero": 114, "no_unique_direct_id": 747,
            "no_unique_direct_id_zero": 86,
        })
        self.assertEqual(len(self.observations), 248)
        self.assertEqual(rec.hist.digest(self.observations), rec.CORPUS)
        self.assertTrue(all(r["targets"] > 0 for r in self.observations))

    def test_no_implicit_zero(self):
        group = {"labels": ["REC"], "keys": ["receptions"]}
        for value in (None, False, "", "0.0", -1, "--", " - "):
            with self.subTest(value=value), self.assertRaises(ValueError):
                rec._cell(group, {"stats":[value]}, "REC", "receptions")
        with self.assertRaises(ValueError):
            rec._cell(group, {"stats":["0"]}, "REC", "receivingYards")

    def test_bound_population(self):
        fake = deepcopy(self.observations)
        fake[0]["event_id"] = "unrelated"
        for variant in (fake, self.observations[1:], self.observations + self.observations[:1]):
            with self.assertRaisesRegex(ValueError, "INPUT_CORPUS"):
                rec.reconcile_receptions({}, variant, forecast_season=2026, forecast_week=17,
                                         cutoff=self.now.isoformat(), native_bound=rec.FIRST_CHECK)

    def fixture(self):
        # Construct a synthetic native row. No claim that this role is historical.
        x = self.obs
        member = {k:x[k] for k in ("season", "week", "event_id", "team", "opponent", "player_id")}
        member.update(position="WR", position_state="RETAINED_EVENT_POSITION",
                      schema_version=rec.hist.MEMBERSHIP_VERSION, available_at=rec.FIRST_CHECK)
        member["record_id"] = rec.hist.digest(member)
        stats = {"gp":1, "off_snp":1, "tm_off_snp":60, "rec_tgt":x["targets"]}
        stats["_presence"] = {
            "kind":"actual", "version":rec.scoring.PRESENCE_VERSION,
            "source_context":{"adapter":"sleeper-week-stats-v1", "season":2026, "week":x["week"]},
            "original_row":{"player_id":x["player_id"], "team":x["team"],
                            "opponent":x["opponent"], "stats":dict(stats)},
        }
        return {"team":x["team"], "opp":x["opponent"], "_history_membership_v1":member, "stats":stats}

    def test_copy_preserves_native(self):
        key = (2026, self.obs["week"])
        pid = self.obs["player_id"]
        original = {key:{pid:self.fixture()}}
        before = rec.hist.digest(original[key])
        view, receipt = rec.reconcile_receptions(original, self.observations, forecast_season=2026,
                                                 forecast_week=17, cutoff=rec.FIRST_CHECK, native_bound=rec.FIRST_CHECK)
        self.assertEqual(before, rec.hist.digest(original[key]))
        effective = view[key][pid]["stats"]
        self.assertEqual(effective["rec"], 0)
        self.assertNotIn("rec_yd", effective)
        self.assertNotIn("rec", effective["_presence"]["original_row"]["stats"])
        self.assertIsNone(view[key][pid]["_history_reception_v1"]["native_observed_at"])
        with self.assertRaisesRegex(ValueError, "NATIVE_BOUND"):
            rec.reconcile_receptions(original, self.observations, forecast_season=2026,
                forecast_week=17, cutoff=rec.FIRST_CHECK,
                native_bound=(self.now + timedelta(seconds=1)).isoformat())
        self.assertEqual(receipt["states"]["SUPPLEMENTAL_KNOWN"], 1)

    def test_period_and_availability(self):
        self.assertEqual(rec._review(self.obs, self.fixture(), 2026, 17,
                                     self.now - timedelta(microseconds=1)), "EXCLUDED_CUTOFF")
        for season, week in ((2027, 17), (2026, self.obs["week"]), (2026, 1)):
            self.assertEqual(rec._review(self.obs, self.fixture(), season, week, self.now), "EXCLUDED_PERIOD")

    def test_participation_and_conflicts(self):
        for key, value, expected in [
            ("off_snp", 0, "EXCLUDED_PARTICIPATION"), ("off_snp", 61, "EXCLUDED_PARTICIPATION"),
            ("gp", None, "EXCLUDED_PARTICIPATION"), ("rec_tgt", 0, "CONFLICT_TARGETS"),
            ("rec", 1, "CONFLICT_NATIVE_VALUE"), ("rec", 0, "CORROBORATED_NATIVE_KNOWN"),
            ("rec", None, "EXCLUDED_NATIVE_INVALID_OR_DIVERGENT"),
            ("rec", False, "EXCLUDED_NATIVE_INVALID_OR_DIVERGENT"),
        ]:
            with self.subTest(key=key, value=value):
                row = self.fixture()
                row["stats"][key] = row["stats"]["_presence"]["original_row"]["stats"][key] = value
                self.assertEqual(rec._review(self.obs, row, 2026, 17, self.now), expected)

    def test_membership(self):
        for key, value in [("event_id","wrong"), ("position",None), ("position","QB"),
                           ("season",2025), ("team","wrong"), ("player_id","wrong")]:
            with self.subTest(key=key, value=value):
                row = self.fixture()
                member = row["_history_membership_v1"]
                member[key] = value
                member.pop("record_id")
                member["record_id"] = rec.hist.digest(member)
                self.assertEqual(rec._review(self.obs, row, 2026, 17, self.now), "EXCLUDED_MEMBERSHIP")
        row = self.fixture()
        row["_history_membership_conflict_v1"] = {"reason":"conflict"}
        self.assertEqual(rec._review(self.obs, row, 2026, 17, self.now), "EXCLUDED_MEMBERSHIP")
        row = self.fixture()
        row["stats"]["_presence"]["original_row"]["team"] = "wrong"
        self.assertEqual(rec._review(self.obs, row, 2026, 17, self.now), "EXCLUDED_NATIVE_IDENTITY")


if __name__ == "__main__":
    unittest.main()
