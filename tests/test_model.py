import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from edd_risk.model import band, load_config, recommended_actions, score_customer
from edd_risk.score import add_months, check_override, run

CFG = load_config()


def customer(**changes):
    base = {
        "customer_id": "T1", "jurisdiction": "US", "onboarded": "2024-01-01",
        "last_review": "2026-01-15", "occupation": "Teacher", "residence_area_risk": "low",
        "source_of_funds": "salary", "sof_inconsistent_with_occupation": "no",
        "expected_90d": "5000", "actual_90d": "4000", "channel": "bank_linked",
        "max_wallet_risk_score": "1.0", "wallet_exposure": "none", "shared_wallet_customers": "1",
        "pep": "none", "sanctions_screening": "clear", "adverse_media": "none",
        "id_verification": "verified", "elder_scam_indicators": "no",
        "docs_requested_not_provided": "no", "outcome_report_filed": "no",
    }
    base.update(changes)
    return base


class ScoringTests(unittest.TestCase):
    def test_band_takes_highest_band_reached(self):
        bands = [[0, 0], [10, 5], [20, 9]]
        self.assertEqual(band(5, bands), 0)
        self.assertEqual(band(10, bands), 5)
        self.assertEqual(band(99, bands), 9)

    def test_ordinary_customer_is_low_with_no_reasons(self):
        r = score_customer(customer(), CFG)
        self.assertEqual(r.score, 0)
        self.assertEqual(r.tier, "Low")
        self.assertEqual(r.reasons, [])

    def test_every_point_has_a_reason(self):
        r = score_customer(customer(channel="cash_kiosk", source_of_funds="not_provided",
                                    actual_90d="30000", max_wallet_risk_score="8.5"), CFG)
        self.assertEqual(r.score, sum(pts for pts, _, _ in r.reasons))
        self.assertTrue(all(text for _, _, text in r.reasons))

    def test_scam_victim_profile_scores_high(self):
        r = score_customer(customer(occupation="Retired", channel="cash_kiosk",
                                    source_of_funds="savings", expected_90d="5000",
                                    actual_90d="30000", max_wallet_risk_score="8.2",
                                    wallet_exposure="scam", elder_scam_indicators="yes"), CFG)
        self.assertEqual(r.tier, "High")

    def test_volume_bands_are_per_jurisdiction(self):
        us = score_customer(customer(actual_90d="12000", expected_90d="12000"), CFG)
        au = score_customer(customer(jurisdiction="AU", actual_90d="12000", expected_90d="12000"), CFG)
        self.assertGreater(us.score, au.score)  # 12,000 AUD is a smaller amount than 12,000 USD

    def test_sanctions_match_forces_high_even_with_low_score(self):
        r = score_customer(customer(sanctions_screening="potential_match"), CFG)
        self.assertEqual(r.tier, "High")
        self.assertTrue(r.floor_reasons)

    def test_domestic_pep_floor_is_medium(self):
        r = score_customer(customer(pep="domestic"), CFG)
        self.assertEqual(r.model_tier, "Low")
        self.assertEqual(r.tier, "Medium")


class OverrideTests(unittest.TestCase):
    AS_OF = date(2026, 12, 1)

    def ov(self, **changes):
        base = {"customer_id": "T1", "override_tier": "Low", "reason": "Documented",
                "approved_by": "BSA Officer", "approved_on": "2026-11-01", "expires_on": ""}
        base.update(changes)
        return base

    def test_valid_downgrade_applies(self):
        r = score_customer(customer(channel="cash_kiosk", actual_90d="30000"), CFG)
        applied, note = check_override(self.ov(override_tier="Low"), r, self.AS_OF)
        self.assertTrue(applied)
        self.assertIn("downgrade", note)

    def test_missing_approver_is_rejected(self):
        r = score_customer(customer(), CFG)
        applied, _ = check_override(self.ov(override_tier="High", approved_by=""), r, self.AS_OF)
        self.assertFalse(applied)

    def test_cannot_override_below_hard_trigger(self):
        r = score_customer(customer(pep="foreign"), CFG)
        applied, note = check_override(self.ov(override_tier="Medium"), r, self.AS_OF)
        self.assertFalse(applied)
        self.assertIn("can't go below High", note)

    def test_expired_override_stops_applying(self):
        r = score_customer(customer(), CFG)
        applied, note = check_override(self.ov(override_tier="Medium", expires_on="2026-10-31"), r, self.AS_OF)
        self.assertFalse(applied)
        self.assertIn("Expired", note)


class ActionAndReviewTests(unittest.TestCase):
    def test_sanctions_match_is_held_first(self):
        row = customer(sanctions_screening="potential_match")
        actions = recommended_actions(row, score_customer(row, CFG))
        self.assertTrue(actions[0].startswith("Hold"))

    def test_closure_recommended_when_docs_refused_and_high(self):
        row = customer(channel="cash_kiosk", actual_90d="60000", source_of_funds="not_provided",
                       docs_requested_not_provided="yes", max_wallet_risk_score="8")
        actions = recommended_actions(row, score_customer(row, CFG))
        self.assertTrue(any("closure" in a for a in actions))

    def test_add_months_handles_month_end(self):
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(add_months(date(2027, 11, 30), 12), date(2028, 11, 30))

    def test_end_to_end_run_writes_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "data").mkdir()
            rows = [customer(customer_id="A"), customer(customer_id="B", pep="foreign")]
            with open(tmp / "data" / "customers.csv", "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            results = run(date(2026, 12, 1), CFG, tmp / "data", tmp / "out")
            self.assertEqual([r["final_tier"] for r in results], ["Low", "High"])
            self.assertTrue((tmp / "out" / "risk_ratings.csv").exists())
            self.assertIn("Tier by jurisdiction", (tmp / "out" / "summary.md").read_text())


if __name__ == "__main__":
    unittest.main()
