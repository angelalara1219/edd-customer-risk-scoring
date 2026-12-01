# Customer risk ratings

Model version 1.0, run as of 2026-12-01. 1,500 synthetic customers.

## Tier by jurisdiction

| Jurisdiction | Low | Medium | High | Total |
|---|---|---|---|---|
| US | 719 | 43 | 136 | 898 |
| CA | 285 | 31 | 41 | 357 |
| AU | 196 | 16 | 33 | 245 |
| **All** | 1200 | 90 | 210 | 1500 |

## Does it rank the right people high?

Each synthetic customer has an outcome the model never sees: whether a SAR/STR/SMR was later filed. A useful model puts most of those customers in the higher tiers while keeping the High tier small enough to review.

| Tier | Customers | Later reported | Report rate |
|---|---|---|---|
| High | 210 | 140 | 67% |
| Medium | 90 | 39 | 43% |
| Low | 1200 | 8 | 1% |

75% of later-reported customers were rated High, and 96% were Medium or High.

## What drives High ratings

| Factor | High-rated customers with it |
|---|---|
| Activity vs expected | 198 |
| Funding channel | 196 |
| Wallet risk score | 196 |
| 90-day volume | 194 |
| Wallet exposure | 169 |
| Shared wallet | 144 |
| Source of funds | 130 |
| Geographic risk | 71 |

## Overrides

| Customer | Model tier | Final tier | Result |
|---|---|---|---|
| C100001 | Low | Low | Expired on 2026-10-31; re-approve or let the model tier stand |
| C100003 | Low | High | Applied (upgrade) - Law enforcement request received on this customer [BSA Officer, 2026-11-20] |
| C100015 | Medium | Low | Applied (downgrade) - Volume spike traced to a one-time home sale; closing statement on file [BSA Officer, 2026-11-12] |
| C100069 | Medium | Medium | Rejected: an override needs a reason, an approver and an approval date |
| C100097 | Low | Medium | Rejected: can't go below Medium because of pep = domestic (minimum Medium) |

## Reviews

102 customers are past their next review date (High every 12 months, Medium every 24, Low every 36).
