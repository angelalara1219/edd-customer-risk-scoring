"""Make synthetic EDD customers for the US, Canada and Australia.

Nothing here comes from a real customer or a former employer. Each made-up customer has a
hidden "profile" (ordinary, a scam victim, a money mule, a higher-risk professional, and so on)
that drives their attributes, plus a synthetic outcome: whether a SAR/STR/SMR was later filed.
The outcome is never used for scoring. It's only there to check afterward whether the model
put the right people at the top.
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SEED = 1219
N = 1500

FIELDS = ["customer_id", "jurisdiction", "onboarded", "last_review", "occupation",
          "residence_area_risk", "source_of_funds", "sof_inconsistent_with_occupation",
          "expected_90d", "actual_90d", "channel", "max_wallet_risk_score", "wallet_exposure",
          "shared_wallet_customers", "pep", "sanctions_screening", "adverse_media",
          "id_verification", "elder_scam_indicators", "docs_requested_not_provided",
          "outcome_report_filed"]

FX = {"US": 1.0, "CA": 1.36, "AU": 1.52}
OCCUPATIONS = ["Teacher", "Nurse", "Retail manager", "Software engineer", "Truck driver",
               "Retired", "Student", "Small business owner", "Construction", "Accountant",
               "Real estate agent", "Unemployed", "Restaurant owner", "Government employee"]

PROFILES = [  # name, share, chance a report gets filed
    ("ordinary", 0.72, 0.01),
    ("high_volume_legit", 0.10, 0.03),
    ("scam_victim", 0.06, 0.55),
    ("money_mule", 0.04, 0.80),
    ("pep_or_professional", 0.03, 0.10),
    ("sanctions_or_darknet", 0.02, 0.90),
    ("third_party_buyer", 0.03, 0.60),
]


def pick(rng, weights: dict):
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def make_customer(rng: random.Random, i: int) -> dict:
    j = rng.choices(["US", "CA", "AU"], weights=[60, 25, 15])[0]
    profile = rng.choices([p[0] for p in PROFILES], weights=[p[1] for p in PROFILES])[0]
    fx = FX[j]
    onboarded = date(2023, 1, 1) + timedelta(days=rng.randint(0, 1000))
    last_review = max(onboarded, date(2025, 1, 1) + timedelta(days=rng.randint(0, 670)))

    c = {
        "customer_id": f"C{100000 + i}",
        "jurisdiction": j,
        "onboarded": onboarded.isoformat(),
        "last_review": min(last_review, date(2026, 11, 1)).isoformat(),
        "occupation": rng.choice(OCCUPATIONS),
        "residence_area_risk": pick(rng, {"low": 70, "medium": 22, "high": 8}),
        "source_of_funds": pick(rng, {"salary": 55, "business_income": 12, "savings": 15,
                                      "investments": 8, "pension": 7, "gift_or_loan": 2,
                                      "not_provided": 1}),
        "sof_inconsistent_with_occupation": "no",
        "channel": pick(rng, {"bank_linked": 45, "mixed": 25, "cash_kiosk": 30}),
        "wallet_exposure": "none",
        "shared_wallet_customers": 1,
        "pep": "none",
        "sanctions_screening": pick(rng, {"clear": 93, "false_positive_cleared": 7}),
        "adverse_media": "none",
        "id_verification": pick(rng, {"verified": 96, "pending": 4}),
        "elder_scam_indicators": "no",
        "docs_requested_not_provided": "no",
    }
    expected = rng.choice([2000, 5000, 8000, 12000, 20000])
    actual = expected * rng.uniform(0.3, 1.4)
    wallet = rng.uniform(0, 4)

    if profile == "high_volume_legit":
        expected = rng.choice([30000, 50000, 80000])
        actual = expected * rng.uniform(0.6, 1.3)
        c["source_of_funds"] = rng.choice(["business_income", "investments", "salary"])
        c["channel"] = "bank_linked"
    elif profile == "scam_victim":
        c["occupation"] = "Retired" if rng.random() < 0.6 else c["occupation"]
        c["elder_scam_indicators"] = "yes" if c["occupation"] == "Retired" else "no"
        c["channel"] = "cash_kiosk"
        c["source_of_funds"] = rng.choice(["savings", "pension", "savings"])
        actual = expected * rng.uniform(2.5, 8)
        wallet = rng.uniform(5, 9.5)
        c["wallet_exposure"] = "scam" if rng.random() < 0.7 else "high_risk_exchange"
        c["shared_wallet_customers"] = rng.choice([1, 2, 3, 5])
    elif profile == "money_mule":
        c["channel"] = rng.choice(["cash_kiosk", "mixed"])
        c["source_of_funds"] = rng.choice(["gift_or_loan", "not_provided", "salary"])
        c["sof_inconsistent_with_occupation"] = "yes" if rng.random() < 0.6 else "no"
        actual = expected * rng.uniform(3, 10)
        wallet = rng.uniform(4, 9)
        c["wallet_exposure"] = rng.choice(["scam", "mixer", "high_risk_exchange", "none"])
        c["shared_wallet_customers"] = rng.choice([2, 3, 4, 6])
        c["docs_requested_not_provided"] = "yes" if rng.random() < 0.5 else "no"
        c["id_verification"] = "mismatch" if rng.random() < 0.2 else c["id_verification"]
    elif profile == "pep_or_professional":
        c["pep"] = pick(rng, {"domestic": 50, "foreign": 25, "rca": 25})
        expected = rng.choice([20000, 40000])
        actual = expected * rng.uniform(0.5, 1.5)
        c["source_of_funds"] = rng.choice(["salary", "investments", "business_income"])
        c["adverse_media"] = "unconfirmed" if rng.random() < 0.2 else "none"
    elif profile == "sanctions_or_darknet":
        c["wallet_exposure"] = rng.choice(["darknet", "sanctioned", "darknet", "mixer"])
        wallet = rng.uniform(8, 10)
        c["sanctions_screening"] = "potential_match" if rng.random() < 0.3 else c["sanctions_screening"]
        c["adverse_media"] = "confirmed" if rng.random() < 0.2 else c["adverse_media"]
        actual = expected * rng.uniform(1, 5)
    elif profile == "third_party_buyer":
        c["channel"] = "cash_kiosk"
        c["shared_wallet_customers"] = rng.choice([3, 4, 5, 8])
        actual = expected * rng.uniform(2, 6)
        wallet = rng.uniform(3, 7)
        c["sof_inconsistent_with_occupation"] = "yes" if rng.random() < 0.4 else "no"

    if c["occupation"] in {"Student", "Unemployed"} and actual > 20000:
        c["sof_inconsistent_with_occupation"] = "yes"

    c["expected_90d"] = round(expected * fx, -2)
    c["actual_90d"] = round(actual * fx, 2)
    c["max_wallet_risk_score"] = round(wallet, 1)
    rate = next(p[2] for p in PROFILES if p[0] == profile)
    c["outcome_report_filed"] = "yes" if rng.random() < rate else "no"
    return c


def main():
    rng = random.Random(SEED)
    rows = [make_customer(rng, i) for i in range(N)]
    DATA.mkdir(exist_ok=True)
    with open(DATA / "customers.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} synthetic customers to data/customers.csv")


if __name__ == "__main__":
    main()
