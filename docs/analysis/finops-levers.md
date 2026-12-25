# FinOps levers of the cost simulator

The Optimise mode of the **Prices** card ranks the best combinations of services of each provider for a use case.
Since 2026-11-30 it can pull the **FinOps levers** that the FinOps Foundation and the providers' own
cost-optimisation guides name. The ranking then measures each configuration against its **baseline** (list prices,
on demand, always on, no lever), and says lever by lever what was **saved**, what is **available** but not
cheaper, and what data is **missing** (a warning).

## Sources

| Source | What it says |
|---|---|
| [FinOps Framework 2025](https://www.finops.org/wp-content/uploads/2025/05/English-FinOps-Framework-2025.pdf) ([2026 update](https://www.finops.org/insights/2026-finops-framework/)) | *Rate optimization* (the prices paid: commitments, discounts) and *workload/usage optimization* (what is used: rightsizing, scheduling) are separate capabilities, and they interact: a commitment can conflict with a resizing. |
| [FinOps Foundation, rate optimization](https://www.finops.org/framework/capabilities/rate-optimization/) | Rate levers exist in every consumption-priced category, not only compute. |
| [AWS Well-Architected, cost optimization pillar](https://docs.aws.amazon.com/wellarchitected/latest/cost-optimization-pillar/welcome.html), [AWS cost optimization](https://aws.amazon.com/aws-cost-management/optimize-and-save/) | Savings Plans and Reserved Instances up to 72 % on predictable usage, Spot up to 90 % on fault-tolerant workloads, rightsizing, Graviton. |
| [Google Cloud Well-Architected Framework, cost optimization](https://docs.cloud.google.com/architecture/framework/cost-optimization/printable), [sustained-use discounts](https://cloud.google.com/compute/docs/sustained-use-discounts), [CUD strategy](https://cloud.google.com/resources/maximize-cost-efficiency-with-cud-optimization-whitepaper) | Committed-use discounts for steady usage (1 or 3 years), automatic sustained-use discounts, Spot VMs for batch jobs that tolerate preemption. |
| [Azure Well-Architected, get the best rates](https://learn.microsoft.com/azure/well-architected/cost-optimization/get-best-rates) | Reservations for predictable workloads, the savings plan for dynamic ones, Azure Hybrid Benefit (Windows and SQL licences brought), Spot VMs, and "commit to the maximum consistent usage". |
| [FOCUS 1.2, PricingCategory](https://focus.finops.org/docs/specification/v1-2/columns/pricing-category/), [CommitmentDiscountCategory](https://focus.finops.org/docs/specification/v1-2/columns/commitment-discount-category/) | The vocabulary of the billing data: standard, committed and dynamic (spot) prices, usage- or spend-based commitments. The simulator's pricing models follow it. |

## The levers

| Lever | What the optimiser does | Serves | Data |
|---|---|---|---|
| 💳 **Commitments** | Reserved instances, savings plans and commitments, **every term and payment option**. A partial or all upfront fee is spread over the hours of its term (AWS: the fee row of the same SKU and offer term). A committed instance is billed every hour of its term, so the programme (milp) commits **only the steady baseline**. In a growth scenario, each month commits the least usage of the term ahead (waterline ladder). | The machines (packed items, milp method) | Prices |
| ⚡ **Spot** | Spot or preemptible prices. | Items flagged **interruptible** | Prices |
| 🕗 **Office hours** | A scheduled item runs `office_hours_per_day × office_days` (10 × 21.7 = 217 h a month by default) instead of always on. | Items flagged **scheduled** | Usage, no price needed |
| 🔁 **Sustained use** | Google's automatic discount, computed from its published rule: the share billed in each quarter of the month a machine runs (N1, M1, M2: 100/80/60/40 %, so 30 % off always on; N2, N2D, C2: up to 20 %; E2 and the newer families: none). **Rule-based**, not a price read. | On-demand machines matching a rule | Rule (database, seeded) |
| 🤝 **Negotiated** | A percent off a provider's list prices (EDP, MACC, private price), **off by default**, set by hand. Not public: flagged as such. | Every price of the provider | Set by hand |
| 🪪 **Own licences** | Bring-your-own-licence prices (AWS BYOL rows) and, at Azure, a Windows machine's Linux price (**Azure Hybrid Benefit**). The licences themselves are not priced. | Items whose company **owns its licences** | Prices |
| 🦾 **ARM** | ARM machines (Graviton, Ampere, Cobalt, Axion, Kunpeng, Yitian). The software must run on ARM. | Every machine | Prices |
| 🧊 **Storage tiering** | Infrequent-access (Standard-IA, cool, nearline) and archive (Glacier, archive, coldline) classes. Retrieval fees and minimum durations are **not** priced. | Storage items whose **access** is infrequent or archive | Prices |

Without a lever, the optimiser reads only the baseline offers: on demand, x86, licence included, standard storage.
Before 2026-11-30, archive storage classes and AWS BYOL Windows prices could be picked without any flag. Dedicated-host
licence fees (AWS `Tenancy: Host`) could be read as machine prices. Azure and Google spot and commitment prices were
stored as on demand. All four are corrected.

### Where the flags are set

The flags are usage assumptions, layered like the others: **global defaults < company stage < use-case profile <
item** (Prices > Compare > Usage assumptions…):

- `interruptible`: the item tolerates being stopped at short notice (a batch job, a stateless worker), never a
  database.
- `scheduled`: the item may stop outside office hours (a development or test environment). The hours come from
  `office_hours_per_day` and `office_days`.
- `own_licences`: the company owns its Windows Server and SQL Server licences (a large enterprise often does).
- `access` is a field of a storage item (Prices > Usage profiles): `frequent` (default), `infrequent`, `archive`.

The negotiated discounts and the sustained-use rules are edited in the **FinOps levers** tab of the same panel and
saved in the database (`usage_assumptions`), never in a file.

## What is available, what is missing

The results print, for each provider and lever, one of: ✅ used (with the saving), 🟦 available (priced, not cheaper
here), ⚠️ **missing** (no price stored: the provider may be cheaper than shown), · not applicable (no item may use it),
⭘ off. The data audit of 2026-11-30 (current prices, 32 providers) explains most warnings:

| Lever | Available | Missing |
|---|---|---|
| 💳 Commitments | AWS (reserved, savings plans, 1y/3y, every payment option), Azure (reservations, savings plans, 1y/3y/5y), Google (committed-use SKUs, relabelled by migration 0032), Huawei, Alibaba, Tencent, OVH, Volcano Engine, T Cloud Public, Baidu, Aruba, Civo, Arsys, Krystal, Seeweb | IBM, Oracle, Scaleway, Selectel, cloud.ru, Yandex, STACKIT, Gcore, Exoscale, Infomaniak, VK, Combell |
| ⚡ Spot | Azure (Spot and Low Priority meters, relabelled), Google (Spot and Preemptible SKUs, relabelled), AWS (current spot feed, new crawl step) | Every other provider. AWS keeps no spot history (current prices only). |
| 🦾 ARM | AWS (Graviton), Huawei (Kunpeng), Tencent, Azure, Baidu | The others |
| 🪪 Own licences | AWS (BYOL rows), Azure (Hybrid Benefit as the Linux price) | The others price Linux only, or have no BYOL price |
| 🧊 Tiering | AWS, Azure, Google, Alibaba, Huawei, OVH, Selectel | About 20 providers |
| Machine sizes | AWS, Alibaba, Huawei, Tencent, IBM, T Cloud, OVH and 16 more | ⚠️ **Azure and Google have no vCPU/RAM sizes**: the optimiser cannot match their machines to an item's minimums, so they get no machine offer (named in the notes) |

## Reading the results

- **FinOps levers tab**: a row per provider (best, baseline, saved) and a column per lever. A ⚠️ cell means the
  provider's cost may be overstated for lack of data.
- **A provider's tab**: each item with the levers its cost uses and what they saved, then each lever's status and why,
  missing data first.
- **A growth scenario** with the commitments lever: the note of each provider says the term, the share of the cost
  committable, the discount and what the ladder saved. The share and the discount come from the scenario's last stage
  optimised with commitments only. This is an approximation of a ladder item by item.

A live run on 2026-11-30 (Startup MVP SaaS, France, jurisdiction): **AWS 83.83 → 35.48 USD a month** (commitments
38.31, ARM 10.04: a t4g.medium and a db.t4g.small on 3-year partial-upfront reservations). OVH 52.01 → 51.52 (a 1-year
commitment). Azure and Google got no machine offer (no sizes), and Scaleway no database. The warnings named Google and
Scaleway commitments and the ARM machines of Azure, Google, OVH and Scaleway as missing.

After migration 0032 and the AWS spot crawl (38,305 spot prices, 45 regions), with the application server flagged
interruptible and the uploads read infrequently: **AWS 83.83 → 27.31 USD a month** (a t4g.small on spot, ARM: −28.26;
the database on a 3-year partial-upfront reservation: −28.28). OVH 52.01 → 51.36 (a 1-year commitment, an
infrequent-access class). Google's commitments are no longer missing. The warnings are spot at OVH and Scaleway, ARM
at Azure, Google, OVH and Scaleway, and tiering at Azure and Scaleway.

## Limits

- The optimiser costs one month in steady state. Only a growth scenario lays commitments over time (the ladder), and
  it does so on the machines' share of the cost, not item by item.
- Spot prices are current prices: a spot price is volatile and capacity is not guaranteed.
- Storage tiering ignores retrieval fees, early-deletion minimums and request prices: a warning for data read
  often.
- Own-licence prices do not price the licences themselves, nor the licence-mobility rules (dedicated hosts at
  AWS for some Windows licences).
- Negotiated discounts are what a person types: nothing public supports them.
- The sustained-use rule is Google's published one for Compute Engine, not read from a price.
