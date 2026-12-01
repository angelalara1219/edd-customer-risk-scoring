"""Customer risk scoring for enhanced due diligence (EDD).

Every customer gets points for each risk factor in model_config.json. The points add up to a
score, the score maps to a tier, and a few hard triggers (an unresolved sanctions match, a
foreign PEP, a confirmed financial-crime news hit) set a floor the tier can't drop below.
Every point is tied to a written reason, so an analyst or an examiner can see exactly why a
customer landed where they did.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "model_config.json"
TIER_ORDER = ["Low", "Medium", "High"]


def load_config(path: Path = CONFIG_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def band(value: float, bands: list) -> int:
    """Points for the highest band the value reaches. Bands are [[floor, points], ...]."""
    points = 0
    for floor, pts in bands:
        if value >= floor:
            points = pts
    return points


def higher(a: str, b: str) -> str:
    return a if TIER_ORDER.index(a) >= TIER_ORDER.index(b) else b


@dataclass
class Rating:
    customer_id: str
    jurisdiction: str
    score: int
    model_tier: str
    floor_tier: str = "Low"
    floor_reasons: list = field(default_factory=list)
    reasons: list = field(default_factory=list)   # (points, factor, text), highest first

    @property
    def tier(self) -> str:
        return higher(self.model_tier, self.floor_tier)


def _num(row: dict, key: str) -> float:
    try:
        return float(row.get(key) or 0)
    except ValueError:
        return 0.0


def _yes(row: dict, key: str) -> bool:
    return str(row.get(key, "")).strip().lower() in {"1", "true", "yes", "y"}


def score_customer(row: dict, cfg: dict) -> Rating:
    p = cfg["points"]
    j = row["jurisdiction"]
    ccy = cfg["currency"][j]
    reasons = []

    def add(points: int, factor: str, text: str):
        if points:
            reasons.append((points, factor, text))

    add(p["residence_area_risk"][row["residence_area_risk"]], "Geographic risk",
        f"Lives in an area rated {row['residence_area_risk']} risk in the geographic risk assessment")

    sof = row["source_of_funds"]
    add(p["source_of_funds"][sof], "Source of funds", f"Source of funds: {sof.replace('_', ' ')}")
    if _yes(row, "sof_inconsistent_with_occupation"):
        add(p["sof_inconsistent_with_occupation"], "Source of funds vs occupation", "Source of funds doesn't fit stated occupation")

    actual, expected = _num(row, "actual_90d"), _num(row, "expected_90d")
    add(band(actual, cfg["volume_bands_90d"][j]), "90-day volume", f"90-day volume of {actual:,.0f} {ccy}")
    if expected > 0:
        ratio = actual / expected
        add(band(ratio, p["activity_vs_expected"]), "Activity vs expected",
            f"Activity is {ratio:.1f}x what the customer said to expect")

    add(p["channel"][row["channel"]], "Funding channel", f"Funding channel: {row['channel'].replace('_', ' ')}")

    wscore = _num(row, "max_wallet_risk_score")
    add(band(wscore, p["wallet_risk_score"]), "Wallet risk score", f"Highest destination wallet risk score {wscore:.1f}/10")
    exposure = row["wallet_exposure"]
    add(p["wallet_exposure"][exposure], "Wallet exposure", f"Wallet exposure to {exposure.replace('_', ' ')}")
    shared = int(_num(row, "shared_wallet_customers") or 1)
    add(band(shared, p["shared_wallet_customers"]), "Shared wallet",
        f"Destination wallet shared with {shared - 1} other customer(s)")

    add(p["pep"][row["pep"]], "PEP", f"PEP status: {row['pep']}")
    add(p["sanctions_screening"][row["sanctions_screening"]], "Sanctions screening",
        f"Sanctions screening: {row['sanctions_screening'].replace('_', ' ')}")
    add(p["adverse_media"][row["adverse_media"]], "Adverse media", f"Adverse media: {row['adverse_media']}")
    add(p["id_verification"][row["id_verification"]], "ID verification", f"ID verification: {row['id_verification']}")
    if _yes(row, "elder_scam_indicators"):
        add(p["elder_scam_indicators"], "Elder scam indicators",
            "Elder scam indicators: 65+, new to crypto, large or rushed purchases")
    if _yes(row, "docs_requested_not_provided"):
        add(p["docs_requested_not_provided"], "Documents not provided", "Requested EDD documents were not provided")

    score = sum(r[0] for r in reasons)
    model_tier = "Low"
    for tier, cutoff in cfg["tiers"].items():
        if score >= cutoff:
            model_tier = tier

    floor_tier, floor_reasons = "Low", []
    for trigger, tier in cfg["floors"].items():
        if trigger.startswith("_"):
            continue
        key, value = trigger.split("=")
        if row.get(key) == value:
            floor_tier = higher(floor_tier, tier)
            floor_reasons.append(f"{key.replace('_', ' ')} = {value.replace('_', ' ')} (minimum {tier})")

    reasons.sort(key=lambda r: -r[0])
    return Rating(row["customer_id"], j, score, model_tier, floor_tier, floor_reasons, reasons)


def recommended_actions(row: dict, rating: Rating) -> list:
    """What the EDD analyst should do next. Recommendations, not automatic decisions."""
    actions = []
    if row.get("sanctions_screening") == "potential_match":
        actions.append("Hold and escalate to sanctions review before any further activity")
    if row.get("wallet_exposure") in {"sanctioned", "darknet"}:
        actions.append("Escalate wallet exposure to investigations; consider SAR/STR/SMR")
    if _yes(row, "elder_scam_indicators") or row.get("wallet_exposure") == "scam":
        actions.append("Call the customer for a scam interview before the next purchase")
    if rating.tier == "High":
        actions.append("Request source of funds documentation and complete an EDD review")
        if _yes(row, "docs_requested_not_provided") or row.get("wallet_exposure") in {"sanctioned", "darknet", "scam"}:
            actions.append("Recommend restriction or account closure for compliance approval")
    elif rating.tier == "Medium":
        actions.append("Enhanced monitoring; refresh KYC at next review")
    if row.get("id_verification") in {"pending", "mismatch"}:
        actions.append("Resolve identity verification")
    return actions or ["Standard monitoring"]
