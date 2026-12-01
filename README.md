# EDD Customer Risk Scoring

An explainable customer risk scoring model for enhanced due diligence (EDD) across the US, Canada, and Australia. Every customer gets a score, a Low/Medium/High tier, the reasons behind it, a next review date, and a recommended next step.

**All data in this repo is synthetic.** The customers, wallets, and outcomes are made up.

## Why I built this

At Bitcoin Depot I built the customer risk scoring model for our EDD customers in the US, Canada, and Australia. The math was never the hard part. The hard part was making a score that an analyst could act on, a manager could defend, and an examiner could follow from start to finish: *why is this customer High, and what are we doing about it?*

This is a clean-room rebuild of that idea. The factors and weights are my own, written for this project, and it runs on synthetic customers.

— Angela Lara, CAMS

## How it works

```
data/customers.csv ──> score each factor ──> add up points ──> tier ──> apply hard-trigger floors ──> apply approved overrides ──> output/risk_ratings.csv
                         (model_config.json)                                                                                      output/summary.md
```

1. **Each risk factor adds points**, and every point comes with a plain-English reason ("Activity is 4.4x what the customer said to expect (+10)").
2. **Points add up to a score**, and the score sets the tier: Low under 25, Medium 25 to 49, High 50 and up.
3. **Hard triggers set a floor.** Some facts make a customer High (or at least Medium) no matter what the rest of the score says.
4. **Approved overrides are applied last**, with guardrails (see below).
5. **Each customer gets a next review date** based on their final tier, and a recommended next step.

All the weights, bands, and cutoffs live in [`model_config.json`](model_config.json), not in the code, so a change to the model is a reviewable change to one file.

## Risk factors

| Factor | What it looks at | Points |
|---|---|---|
| Geographic risk | The customer's area, as rated in the company's own geographic risk assessment | 0 to 8 |
| Source of funds | Salary and pension score lowest; gifts, loans, and "not provided" score highest | 0 to 12 |
| Source of funds vs occupation | Funds that don't fit the stated job (a student moving $40K a quarter) | 8 |
| 90-day volume | Banded **per jurisdiction in local currency**, so 12,000 AUD isn't treated like 12,000 USD | 0 to 15 |
| Activity vs expected | Actual 90-day activity compared to what the customer said at onboarding | 0 to 15 |
| Funding channel | Cash at a kiosk scores higher than bank-linked funding | 0 to 6 |
| Wallet risk score | Highest blockchain analytics risk score on the customer's destination wallets | 0 to 18 |
| Wallet exposure | Exposure to high-risk exchanges, gambling, mixers, scams, darknet markets, or sanctioned wallets | 0 to 25 |
| Shared wallet | The same destination wallet used by several customers, a common sign of scams and third-party buying | 0 to 12 |
| PEP | Relative or close associate, domestic, or foreign | 0 to 20 |
| Sanctions screening | Clear, false positive cleared, or an unresolved potential match | 0 to 25 |
| Adverse media | Unconfirmed or confirmed | 0 to 15 |
| ID verification | Pending or mismatched documents | 0 to 12 |
| Elder scam indicators | 65 or older, new to crypto, large or rushed purchases | 12 |
| Documents not provided | Requested EDD documents never came in | 10 |

## Hard triggers

These set the lowest tier a customer can have. A low score can't pull them down, and neither can an override.

| Trigger | Minimum tier |
|---|---|
| Unresolved potential sanctions match | High |
| Exposure to a sanctioned wallet | High |
| Foreign PEP | High |
| Confirmed adverse media | High |
| Domestic PEP, or a PEP's relative or close associate | Medium |

## Overrides

Sometimes an analyst knows something the model doesn't, like a documented one-time home sale behind a volume spike. Overrides go in [`data/overrides.csv`](data/overrides.csv), and the model checks each one:

- **It needs a reason, an approver, and an approval date**, or it's rejected.
- **It can't go below a hard-trigger floor.** A domestic PEP can't be overridden to Low.
- **It can expire.** Once the expiry date passes, the model tier stands again until someone re-approves.

Every override, applied or rejected, shows up in the summary with its result. Here are the five sample overrides from the latest run:

| Customer | Model tier | Final tier | Result |
|---|---|---|---|
| C100001 | Low | Low | Expired on 2026-10-31; re-approve or let the model tier stand |
| C100003 | Low | High | Applied (upgrade): law enforcement request received |
| C100015 | Medium | Low | Applied (downgrade): volume spike traced to a one-time home sale |
| C100069 | Medium | Medium | Rejected: no approver |
| C100097 | Low | Medium | Rejected: can't go below Medium because the customer is a domestic PEP |

## Results from the sample run

1,500 synthetic customers, as of December 1, 2026.

| Jurisdiction | Low | Medium | High | Total |
|---|---|---|---|---|
| US | 719 | 43 | 136 | 898 |
| CA | 285 | 31 | 41 | 357 |
| AU | 196 | 16 | 33 | 245 |
| **All** | **1,200** | **90** | **210** | **1,500** |

### Does it rank the right people high?

A risk model is only useful if the customers who turn out to be a problem were already near the top. Each synthetic customer has an outcome the model never sees: whether a SAR, STR, or SMR was later filed on them.

| Tier | Customers | Later reported | Report rate |
|---|---|---|---|
| High | 210 | 140 | 67% |
| Medium | 90 | 39 | 43% |
| Low | 1,200 | 8 | 1% |

**75% of later-reported customers were already rated High, and 96% were Medium or High**, while the High tier stayed at 14% of the book. The 8 reported customers rated Low are the ones to study when the model is next tuned.

## What each customer gets

[`output/risk_ratings.csv`](output/risk_ratings.csv) has one row per customer:

| Column | What it is |
|---|---|
| `score` | Total points |
| `model_tier` | Tier from the score alone |
| `floor_tier` / `hard_triggers` | Any minimum tier and why |
| `final_tier` | Tier after floors and approved overrides |
| `top_reasons` | The four biggest point drivers, in plain English |
| `override` | Override result, if there was one |
| `next_review` / `review_status` | Next EDD review date (High every 12 months, Medium every 24, Low every 36) and whether it's overdue |
| `actions` | Recommended next steps, like holding for sanctions review, a scam interview call, requesting source of funds documents, or recommending restriction or closure for compliance approval |

Actions are recommendations for an analyst, not automatic decisions.

## Model governance

- **Version and effective date** are in `model_config.json` and printed on every summary.
- **Weights are config, not code**, so every model change is a single, reviewable diff with a clear history.
- **Explainability:** every point has a reason, and the top reasons travel with the rating.
- **Back-testing:** the summary compares tiers to later outcomes on every run, so drift shows up early.
- **Override governance:** reason, approver, and date required; floors respected; expiry enforced; every override reported.

## Run it yourself

```bash
python -m edd_risk.generate          # writes data/customers.csv (1,500 synthetic customers)
python -m edd_risk.score             # writes output/risk_ratings.csv and output/summary.md
python -m unittest discover -s tests
```

Standard library only, Python 3.10 or newer. Use `--as-of 2026-12-01` to reproduce the numbers above.

## Notes

- Synthetic data only. Nothing here comes from any employer or real customer.
- The factors and weights are illustrative. A real model should be calibrated to a company's own customer base, products, and risk appetite, and validated before use.
- This is a portfolio project, not legal advice.

## Related projects

- [Sanctions List Tracker](https://github.com/angelalara1219/sanctions-list-tracker)
- [Travel Rule Checker](https://github.com/angelalara1219/travel-rule-checker)

## License

MIT
