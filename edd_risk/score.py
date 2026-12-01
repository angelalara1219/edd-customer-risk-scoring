"""Score every customer, apply approved overrides, and write the ratings and a summary.

Usage:
    python -m edd_risk.score                 # as of today
    python -m edd_risk.score --as-of 2026-12-01
"""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from .model import TIER_ORDER, load_config, recommended_actions, score_customer

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUTPUT = ROOT / "output"


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    day = min(d.day, [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


def read_csv(path: Path) -> list:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def check_override(ov: dict, rating, as_of: date):
    """Return (applied, note). Overrides need a reason, an approver and a date, can't go below
    a hard-trigger floor, and stop applying once they expire."""
    tier = ov.get("override_tier", "").strip()
    if tier not in TIER_ORDER:
        return False, f"Rejected: '{tier}' is not a valid tier"
    if not all(ov.get(k, "").strip() for k in ("reason", "approved_by", "approved_on")):
        return False, "Rejected: an override needs a reason, an approver and an approval date"
    if TIER_ORDER.index(tier) < TIER_ORDER.index(rating.floor_tier):
        return False, (f"Rejected: can't go below {rating.floor_tier} because of "
                       f"{'; '.join(rating.floor_reasons)}")
    expires = ov.get("expires_on", "").strip()
    if expires and date.fromisoformat(expires) < as_of:
        return False, f"Expired on {expires}; re-approve or let the model tier stand"
    change = TIER_ORDER.index(tier) - TIER_ORDER.index(rating.tier)
    direction = "upgrade" if change > 0 else "downgrade" if change < 0 else "no change"
    return True, f"Applied ({direction}) - {ov['reason'].strip()} [{ov['approved_by'].strip()}, {ov['approved_on'].strip()}]"


def run(as_of: date, cfg: dict | None = None, data_dir: Path = DATA, out_dir: Path = OUTPUT) -> list:
    cfg = cfg or load_config()
    customers = read_csv(data_dir / "customers.csv")
    overrides = {o["customer_id"]: o for o in read_csv(data_dir / "overrides.csv")}
    results = []
    for row in customers:
        r = score_customer(row, cfg)
        final, override_note = r.tier, ""
        if row["customer_id"] in overrides:
            applied, override_note = check_override(overrides[row["customer_id"]], r, as_of)
            if applied:
                final = overrides[row["customer_id"]]["override_tier"].strip()
        next_review = add_months(date.fromisoformat(row["last_review"]), cfg["review_cycle_months"][final])
        results.append({
            "customer_id": r.customer_id,
            "jurisdiction": r.jurisdiction,
            "score": r.score,
            "model_tier": r.model_tier,
            "floor_tier": r.floor_tier if r.floor_reasons else "",
            "final_tier": final,
            "top_reasons": "; ".join(f"{text} (+{pts})" for pts, _, text in r.reasons[:4]),
            "hard_triggers": "; ".join(r.floor_reasons),
            "override": override_note,
            "next_review": next_review.isoformat(),
            "review_status": "Overdue" if next_review < as_of else "Current",
            "actions": "; ".join(recommended_actions(row, r)),
            "_reasons": r.reasons,
            "_outcome": row.get("outcome_report_filed", ""),
        })

    out_dir.mkdir(exist_ok=True)
    public = [k for k in results[0] if not k.startswith("_")] if results else []
    with open(out_dir / "risk_ratings.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=public, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)
    (out_dir / "summary.md").write_text(summary(results, cfg, as_of), encoding="utf-8")
    return results


def summary(results: list, cfg: dict, as_of: date) -> str:
    lines = [f"# Customer risk ratings", "",
             f"Model version {cfg['model_version']}, run as of {as_of.isoformat()}. "
             f"{len(results):,} synthetic customers.", "",
             "## Tier by jurisdiction", "",
             "| Jurisdiction | Low | Medium | High | Total |", "|---|---|---|---|---|"]
    by_j = defaultdict(Counter)
    for r in results:
        by_j[r["jurisdiction"]][r["final_tier"]] += 1
    for j in ["US", "CA", "AU"]:
        c = by_j[j]
        lines.append(f"| {j} | {c['Low']} | {c['Medium']} | {c['High']} | {sum(c.values())} |")
    total = Counter(r["final_tier"] for r in results)
    lines.append(f"| **All** | {total['Low']} | {total['Medium']} | {total['High']} | {len(results)} |")

    filed = [r for r in results if r["_outcome"] == "yes"]
    if filed:
        lines += ["", "## Does it rank the right people high?", "",
                  "Each synthetic customer has an outcome the model never sees: whether a "
                  "SAR/STR/SMR was later filed. A useful model puts most of those customers in "
                  "the higher tiers while keeping the High tier small enough to review.", "",
                  "| Tier | Customers | Later reported | Report rate |", "|---|---|---|---|"]
        for t in reversed(TIER_ORDER):
            in_t = [r for r in results if r["final_tier"] == t]
            n = sum(1 for r in in_t if r["_outcome"] == "yes")
            rate = f"{n / len(in_t):.0%}" if in_t else "-"
            lines.append(f"| {t} | {len(in_t)} | {n} | {rate} |")
        caught = sum(1 for r in filed if r["final_tier"] in {"High", "Medium"})
        high = sum(1 for r in filed if r["final_tier"] == "High")
        lines += ["", f"{high / len(filed):.0%} of later-reported customers were rated High, and "
                  f"{caught / len(filed):.0%} were Medium or High."]

    drivers = Counter()
    for r in results:
        if r["final_tier"] == "High":
            for _, factor, _ in r["_reasons"]:
                drivers[factor] += 1
    lines += ["", "## What drives High ratings", "", "| Factor | High-rated customers with it |", "|---|---|"]
    for factor, n in drivers.most_common(8):
        lines.append(f"| {factor} | {n} |")

    ovs = [r for r in results if r["override"]]
    lines += ["", "## Overrides", ""]
    if ovs:
        lines += ["| Customer | Model tier | Final tier | Result |", "|---|---|---|---|"]
        for r in ovs:
            lines.append(f"| {r['customer_id']} | {r['model_tier']} | {r['final_tier']} | {r['override']} |")
    else:
        lines.append("No overrides on file.")

    overdue = sum(1 for r in results if r["review_status"] == "Overdue")
    lines += ["", "## Reviews", "",
              f"{overdue:,} customers are past their next review date (High every "
              f"{cfg['review_cycle_months']['High']} months, Medium every "
              f"{cfg['review_cycle_months']['Medium']}, Low every {cfg['review_cycle_months']['Low']})."]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default=date.today().isoformat())
    args = ap.parse_args()
    results = run(date.fromisoformat(args.as_of))
    tiers = Counter(r["final_tier"] for r in results)
    print(f"Scored {len(results):,} customers: {tiers['High']} High, {tiers['Medium']} Medium, {tiers['Low']} Low")
    print("Wrote output/risk_ratings.csv and output/summary.md")


if __name__ == "__main__":
    main()
