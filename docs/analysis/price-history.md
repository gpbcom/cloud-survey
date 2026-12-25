# Prices: comparing the cloud providers

The Analysis tab's **Prices** card holds every price of the explorer in one place, in three modes:

| Mode | What it answers |
|---|---|
| **Compare** | Which provider is cheaper for *my* workload, where my company is, as it grows, and which set of its services is the best? |
| **Evolution** | How did a provider's or a service's prices move over the stored history (the archived past included)? |
| **Indicators** | How transparent, cheap and stable is each provider's pricing, and who leads the price moves? |

Every indicator is defined in the card's **glossary** (ⓘ Glossary, or hover any ⓘ or table header): its formula with
coloured terms, how to read and use it, its colour scale, an example and its pitfalls. The same definitions are
generated below ([Glossary](#glossary-of-the-indicators)).

## Compare

### What is compared

- **Use case · usage profile**: a workload (Prices > Usage profiles), each item billed under the usage assumptions
  at its cheapest compliant price in the regions chosen, summed per month, or per year (twelve months, the stored
  data growing).
- **Use case · category**: the monthly median price of a taxonomy category's services (per unit).
- **Equivalent services**: the services picked and their equivalents at the other providers (the correspondences).
- **Optimise**: the best set of services of a use case at each provider, its ranked alternatives and its spread
  (below).
- **Growth scenario**: a company founded at a month, growing from start-up to large corporation
  (`src/conf/prices/growth-scenarios.yaml`): each stage runs a usage profile, the cost ramping from one stage to
  the next. A month before the stored history is priced at the prices of that month; a service not launched yet at
  a provider (its first catalogue product of the item's concept), or a region allowed not open yet, gives that month
  no cost, and the reason is shown in the provider's tab. Past the stored history, the latest prices apply (dashed).
  The always-free quotas apply every month, the trials while the account is young, then the largest sign-up credit
  pays the bills until spent or expired.

### Optimise: the best set of services

The **FinOps levers** menu (commitments, spot, office hours, sustained use, negotiated discounts, own licences, ARM,
storage tiering) decides what the optimiser may pull. Each lever serves only the items flagged for it. Every
configuration is measured against its baseline (list prices, no lever), and the results say what each lever saved,
what is available, and what data is missing: see [FinOps levers of the cost simulator](finops-levers.md).

**Optimise · best set of services** searches, for a use case, the cheapest set of services at each provider among
**every priced service**, not only the one the correspondences name, and shows how much choosing well matters:

1. **Every compliant offer.** An item's offers are the current prices of a product of its concept, of a product in one
   of the concept's taxonomy categories, or (at a provider without product of the concept) of one of its price
   families, in a unit converted to the item's, its minimums and operating system met, the 200 cheapest per provider,
   region and pricing model. The offers another one beats on price and size are left out (a dominated offer never
   makes a configuration cheaper).
2. **Ranked (separable).** Each item its cheapest offer is the best configuration; the next ones are enumerated
   exactly, cheapest first (the k smallest sums).
3. **Programme (MILP, HiGHS).** The machines are packed: an item needing *n* instances of *v* vCPUs and *m* GiB may
   use whole instances of any shape whose vCPUs and memory sum to *n·v* and *n·m* (each instance at least half of one
   needed: two halves or one larger machine, never a swarm of tiny ones). With the **commitments** lever, reserved,
   savings-plan and commitment prices of every term and payment option are weighed (an upfront fee spread over the
   term): a committed instance is billed 730 hours a month, so it is picked only where the usage pays for it. With
   **One region**, every item sits in one region. The alternatives
   exclude each configuration found and solve again.
4. **The spread.** Beside the best, each provider shows its median, 90th-percentile and dearest compliant pick: the bar
   is the best set, the whisker reaches the 90th-percentile pick, the diamond marks the median pick. The **configuration
   gap** (glossary) is how much dearer a configuration is than the best.

The costs are list prices: the free tiers are not applied, and only the first volume tier is read. Each provider's tab
lists the best configuration item by item (offer, region, pricing model, quantity, unit price, cost), its alternatives
and its spread.

### Services without an equivalent at every provider

A use case may rely on a service only some providers offer (a managed document database, a vector search, quantum
emulators). An item can say what to do elsewhere, so that the comparison still runs at every provider:

- **Fallbacks**: the items replacing it, all together, where the provider has no equivalent service: a self-managed
  three-node replica set and its volumes for a managed document database, a vector database on a larger server for a
  vector search. Each fallback is priced under its own label (`Document database ▸ Replica set nodes`).
- **Optional**: an item left out where the provider has no equivalent and no fallback (quantum emulation in an AI
  research lab), rather than leaving the provider out of the comparison.
- The choice is made per provider and region, and per month in a growth scenario (a service launched later runs its
  fallbacks until then). Every replacement or omission is said in the provider's tab ("Document database: no
  equivalent service, replaced by Replica set nodes + Database volumes."), in the Compare and the Optimise modes.
- The shipped use cases *Scale-up document store platform*, *Startup semantic search API* and *Scale-up AI research
  lab* show it (`src/conf/prices/usage-profiles.yaml`: `fallbacks`, `optional`). The profile editor keeps an item's
  fallbacks, optional flag and usage drivers when it is saved.

### Where the company is

- **Company location**: a country (`src/conf/prices/regions.yaml`, its business centre).
- **Residency**: nearest region (latency), same jurisdiction (the European Union, or the country), same country,
  or anywhere. A provider without a region allowed is listed in *Not compared* with the reason.
- **Redundancy**: single zone, multi-zone (a region with two zones at least) or multi-region (two regions allowed),
  multiplying the cost by the factors of `growth-scenarios.yaml`.
- **Regions…**: pick a provider's regions by hand, replacing the location.
- The regions of `regions.yaml` (country, city, coordinates, zones, opening year) place the stored region codes: a
  zone or local zone is read with its region (`eu-west-3-wl1-cmn1` is `eu-west-3`, Scaleway's `fr-par-1` is
  `fr-par`), unknown codes by the longest curated prefix, then by the city or country they name. A price named
  `global` applies in every region of its provider.

### How the prices are drawn

- **Absolute** US dollars (per month or per year for a workload), or the **reference index**: each value over the
  reference provider's of the same month, times 100.
- **Regions as one**: the median, cheapest, mean or dearest of a provider's regions chosen, or a line per region.
- **Partial costs**: leave out the items without price instead of the provider (said in its tab).
- The chart takes the space. Its legend sits at its right (click an entry to hide its line). The controls fold
  into a one-line summary. The hint and the **Glossary** button share the mode bar's row. The table and the details
  fold behind one toggle under the chart, with a one-line summary beside it. In the Analysis column, the chart grows
  until the Prices section is one screen tall, never below 420 px. Widened, it takes the window's free height.
  **⤢ Focus** (on the mode bar) shows the chart alone: the mode bar, the controls, the toggle and, widened, the
  window's header are hidden, and the chart takes the whole card or window. **⤡ Show the controls** (bottom-right)
  or Esc brings them back. An outlier spanning over 50× the other values switches the axis to logarithmic.
- **Details per provider** (the tab beside the table): a ranking (cheapest first), a tab per provider (regions,
  distance, zones, latest value, the cost of each item and its share, free tiers saved, the growth gaps grouped by
  reason) and the providers not compared with their reasons.

### Usage assumptions

The **Usage assumptions…** panel sets how an item's driver becomes a quantity billed, at four levels, each over the
one below: the global defaults, the company stage (start-up, scale-up, SME, mid-market, large enterprise, public
sector), the use-case profile, and the item.

| Driver | Quantity billed a month |
|---|---|
| Fixed | the quantity as written × `scale` |
| Instances | count × `scale` × `active_days` × the time billed a day (`hours_per_day` × `uptime`, rounded by the billing rule) |
| Runs | count × `scale` runs, each `run_minutes` rounded up to the billing increment, at least the minimum |
| Users | users (else `users`) × rate (else `requests_per_user_day`, or `egress_gib_per_user` over the days) × `active_days` |
| Storage | GiB × `scale` × (1 + `storage_growth`) ^ month |

The hours are converted into the item's unit (a month is 730 hours; a vCPU-hour bills each vCPU of the item's
minimum). The **billing rules** give each provider's increment (per second, minute or hour) and minimum charge, the
first rule matching an item at a provider winning. The assumptions live in the database (`usage_assumptions`): the
shipped `src/conf/prices/usage-assumptions.yaml` seeds it, a person's edits are kept until *Restore defaults*.

## Scope of the indicators

<!-- pricing:scope:start -->
- **Months:** from 2010-01-01, a price counted in each month it was valid at the end of.
- **Compute:** on-demand hourly prices with a vCPU count, systems linux, ubuntu linux, amazon linux, open linux, standard, rocky linux or none, services not matching `%dedicated%`, `%bare metal%`, `%baremetal%`, `%gpu%`. AWS: `RunInstances` on a shared tenancy only.
- **Egress rules:** amazon-web-services, microsoft-azure, google-cloud-platform, oracle-cloud, ibm-cloud, ovh-cloud, gcore, arsys, krystal.
- **Rules studied:** 2024-01-11 EU Data Act enters into force; 2025-09-12 EU Data Act applies (switching charges limited to cost); 2027-01-12 EU Data Act: switching charges abolished, 12 months on each side.
- **Reactions and back-tests:** indexes of at least 24 months.
<!-- pricing:scope:end -->

## Glossary of the indicators

<!-- pricing:glossary:start -->
#### Price transparency

`T = P_pub / P_live`, where `P_pub` the live catalogue products with a public price (free included); `P_live` the live catalogue products of the provider.

How much of a provider's catalogue you can price without asking a salesperson. **How to read it:** The higher, the more of a workload you can cost from public prices alone. Use it before trusting a comparison: a provider at 40 % may look cheap only because its dear services have no public price.

Scale: < 0.5: Most of the catalogue is priced on quote (bad); 0.5 to 0.8: A good part has no public price (caution); ≥ 0.8: Mostly public prices (good).

*Example:* AWS at 92 %: 920 of 1,000 live products have a public price.

*Pitfalls:* A product priced only as 'free' counts as priced. The share says nothing about the level of the prices.

#### Without public price

`Q = P_quote / P_live`, where `P_quote` the products stated without public price (quote, included in another, not public); `P_live` the live catalogue products of the provider.

The share of the catalogue you can only price by asking. **How to read it:** The lower the better for a comparison. Above 30 %, expect negotiation (and opaque discounts) to decide the bill.

Scale: < 0.1: Almost everything is public (good); 0.1 to 0.3: Some services need a quote (caution); ≥ 0.3: Much of it needs a quote (bad).

*Example:* 12 % at an enterprise-focused provider: its managed databases are sold on quote.

*Pitfalls:* Products whose price is simply not crawled are neither priced nor quoted: the two shares need not add up to 100 %.

#### vCPU-hour price

`C = median(p_m / v_m)`, where `p_m` the on-demand hourly price of a plain Linux machine m, in US dollars at the month's rate; `v_m` its vCPUs.

What one vCPU costs for an hour, the median over a provider's plain virtual machines. **How to read it:** Compare providers at a glance on general-purpose compute. Lower is cheaper. For a real workload, use Compare > Use case: the machines you need may sit far from the median.

Scale: < 0.02: Below 2 cents a vCPU-hour (good); 0.02 to 0.04: Market level (neutral); 0.04 to 0.06: Dearer than most (caution); ≥ 0.06: Premium compute (bad).

*Example:* 0.035 USD: a 4-vCPU machine costs about 0.14 USD an hour, 102 USD a month always on.

*Pitfalls:* The median mixes every region and family: a provider with many large, memory-heavy machines reads dearer. Bare metal, GPUs and dedicated hosts are left out.

#### Egress per GiB

`E = median_r(e_r)`, where `e_r` the first paid tier of internet egress in region r, in US dollars per GiB.

What sending one GiB out to the internet costs, the median over a provider's regions. **How to read it:** Egress decides the bill of media, APIs and data exports, and the cost of leaving a provider. Lower is better; 0 means free egress (often within a quota).

Scale: < 0.02: Cheap or free egress (good); 0.02 to 0.06: Moderate (neutral); 0.06 to 0.1: Hyperscaler level (caution); ≥ 0.1: Dear egress (bad).

*Example:* 0.09 USD per GiB: 10 TiB sent a month costs about 920 USD.

*Pitfalls:* Only the first paid tier is read: large volumes pay less per GiB. Free monthly allowances are not deducted here.

#### Free tiers

`F = count(free offers)`, where `F` the live always-free quotas, trials and sign-up credits of the provider.

How many free offers a provider lists. **How to read it:** Matters most for a start-up: the growth scenario applies them month by month. A count, not a value: one 300 USD credit can be worth more than twenty small quotas.

Scale: < 1: No free offer (caution); 1 to 5: A few offers (neutral); ≥ 5: A broad free tier (good).

*Example:* 24 offers, among them 750 machine-hours a month for a year and a 200 USD credit.

*Pitfalls:* Offers without a stated quantity cannot be costed: they count here but save nothing in a scenario.

#### Compute index

`I_t = 100 × C_t / C_0`, where `I_t` the index of month t; `C_t` the median vCPU-hour price (or the usage profile's cost) of month t; `C_0` the same at the provider's first month.

How a provider's own prices moved since its first stored month. **How to read it:** Below 100 the provider got cheaper, above it dearer. Compare the slopes, not the levels: every provider starts at 100. To compare levels, use the reference index.

Scale: < 90: Cheaper than at its start (good); 90 to 110: About the same (neutral); 110 to 130: Dearer (caution); ≥ 130: Much dearer (bad).

*Example:* 82 in 2026 from 100 in 2016: 18 % cheaper over ten years.

*Pitfalls:* It moves with the machines offered as well as with their prices: launching large machines lifts the median. The like-for-like lines of the Evolution mode follow the same items instead.

#### Price increases

`N_up = count(p_t > p_t-1)`, where `N_up` the prices raised in the month; `p_t` a stored price of a key at month t.

How many stored prices a provider raised in a month. **How to read it:** Spikes show list-price increases (inflation, currency, energy). Read it with the decreases: a provider changing many prices both ways is re-pricing, not inflating.

*Example:* 312 increases in March 2023: the euro price list moved with the exchange rate.

*Pitfalls:* A key reset (marked) is a change of keys by the crawler, not of prices: its months are not comparable.

#### Price decreases

`N_down = count(p_t < p_t-1)`, where `N_down` the prices lowered in the month; `p_t` a stored price of a key at month t.

How many stored prices a provider lowered in a month. **How to read it:** Spikes show price cuts, often answering a rival (see Reactions). Many decreases in a quiet market are a competitive signal.

*Example:* 1,040 decreases in one month: a new machine generation priced below the old one.

*Pitfalls:* As for the increases, a key reset is not a price change.

#### Median change

`M_t = median(p_t / p_t-1 − 1)`, where `M_t` the median relative change of the month; `p_t` a price changed at month t.

How large the typical change of a month is, over the prices changed. **How to read it:** Negative: the changes were cuts; positive: increases. Its size tells a 1 % currency adjustment from a 30 % price cut.

Scale: < -0.05: Marked cuts (good); -0.05 to 0.05: Small adjustments (neutral); ≥ 0.05: Marked increases (bad).

*Example:* -12 %: the prices changed that month fell by 12 % (median).

*Pitfalls:* Only the prices that changed count: a month with one cut of 50 % reads -50 % for the whole provider.

#### Lead-lag (months)

`L = argmax_k |ρ(Δa_t, Δb_t+k)|`, where `L` the lag, in months, of the strongest correlation; `Δa_t` the monthly log change of the first provider's index; `Δb_t+k` that of the second provider, k months later.

How many months the second provider's price moves follow the first's. **How to read it:** Positive: the second follows the first (the first leads the market); negative: the reverse; 0: they move together. Read it with ρ and the Granger p: a lag with a weak correlation means nothing.

*Example:* Lag 3 between AWS and Azure: Azure's changes come about three months after AWS's.

*Pitfalls:* Correlation, not causation: both may answer a third cause (hardware generations, currency).

#### Correlation ρ

`ρ = spearman(Δa_t, Δb_t+L)`, where `ρ` the Spearman rank correlation, from -1 to 1; `Δa_t` the monthly log change of the first provider's index; `Δb_t+L` that of the second provider at the lag.

How closely two providers' price changes move together at their lead-lag. **How to read it:** Near 1 they move in step (a follower market, less price competition); near 0 they price independently; negative, they move apart.

Scale: < -0.3: They move apart (caution); -0.3 to 0.3: No link (neutral); 0.3 to 0.6: A moderate link (caution); ≥ 0.6: They price in step (bad).

*Example:* ρ = 0.72 at lag 2: the second provider's moves mirror the first's two months later.

*Pitfalls:* Few changing months make ρ unstable: check the Months column (24 at least).

#### Granger p-value

`p = F-test(Δb_t | Δb_t-k, Δa_t-k)`, where `p` the p-value that the past of the first provider adds nothing to forecast the second; `Δa_t-k` the first provider's past changes; `Δb_t-k` the second provider's own past changes.

Whether one provider's past price changes help forecast another's (a lead), first leading second then the reverse. **How to read it:** Below 0.05: a statistically significant lead. Both below 0.05: a feedback loop. Both above: no evidence of a lead.

Scale: < 0.01: Strong evidence of a lead (caution); 0.01 to 0.05: A lead at 5 % (caution); 0.05 to 0.1: Weak evidence (neutral); ≥ 0.1: No lead (neutral).

*Example:* 0.003 then 0.41: the first provider leads the second, not the reverse.

*Pitfalls:* Many pairs are tested: one in twenty passes at 5 % by chance. Prefer the q-value when it is shown.

#### EU regions change

`ΔEU = mean(log e_after) − mean(log e_before)`, where `ΔEU` the change of the EU regions' egress price across the rule; `e_after` an EU region's egress price in the months after the rule; `e_before` the same in the months before.

How much the EU regions' egress prices moved around an EU Data Act date. **How to read it:** Negative: the EU egress got cheaper after the rule. Compare with the other regions (the EU effect) before crediting the rule.

Scale: < -0.05: Cheaper after (good); -0.05 to 0.05: Unchanged (neutral); ≥ 0.05: Dearer after (bad).

*Example:* -0.18: about 16 % cheaper (e^-0.18 = 0.84).

*Pitfalls:* Log points: -0.18 is not -18 %. Few regions priced on both sides make it noisy.

#### Other regions change

`ΔRoW = mean(log e_after) − mean(log e_before)`, where `ΔRoW` the change of the provider's other regions' egress price across the rule; `e_after` a non-EU region's egress price in the months after the rule; `e_before` the same in the months before.

The same change for the provider's regions outside the EU: the control group. **How to read it:** If it moved as much as the EU regions, the rule is not what moved the prices.

Scale: < -0.05: Cheaper after (good); -0.05 to 0.05: Unchanged (neutral); ≥ 0.05: Dearer after (bad).

*Example:* -0.02: the other regions barely moved.

*Pitfalls:* A provider cutting egress worldwide on the same date shows no EU effect, rightly.

#### EU effect

`D = ΔEU − ΔRoW`, where `D` the difference in differences; `ΔEU` the EU regions' change across the rule; `ΔRoW` the other regions' change across the rule.

How much more the EU egress prices moved than the rest of the provider's regions: the effect attributed to the rule. **How to read it:** Negative: the rule lowered the EU prices only (the switching charges falling, as the Data Act asks). Near 0: no EU-specific effect.

Scale: < -0.05: The rule lowered EU prices (good); -0.05 to 0.05: No EU-specific effect (neutral); ≥ 0.05: EU prices rose relatively (bad).

*Example:* D = -0.16: the EU regions became about 15 % cheaper relative to the others.

*Pitfalls:* A difference in differences assumes the two groups would have moved alike without the rule.

#### Naive error

`E_naive = mean|log I_t+1 − log I_t|`, where `E_naive` the mean absolute error of the naive forecast, in log points; `I_t` the compute index of month t (next month forecast as this month).

How wrong 'next month as this month' is, on average. **How to read it:** The benchmark every forecast must beat. Small: the prices are stable month to month.

Scale: < 0.02: Stable prices (good); 0.02 to 0.05: Some movement (neutral); ≥ 0.05: Volatile prices (caution).

*Example:* 0.012: the index moves about 1.2 % a month.

*Pitfalls:* Log points: 0.012 is about 1.2 %.

#### Drift error

`E_drift = mean|log I_t+1 − (log I_t + μ_t)|`, where `E_drift` the mean absolute error of the drift forecast; `I_t` the compute index of month t; `μ_t` the mean past monthly log change up to month t.

How wrong 'this month plus the usual trend' is, on average. **How to read it:** Compare with the naive error (the ratio): a drift that beats it means the prices follow a steady trend you can plan with.

Scale: < 0.02: Predictable (good); 0.02 to 0.05: Some error (neutral); ≥ 0.05: Hard to forecast (caution).

*Example:* 0.009 against a naive 0.012: the trend helps.

*Pitfalls:* A trend broken by one big cut makes the drift worse than naive for months.

#### Forecast ratio

`R = E_drift / E_naive`, where `R` the error ratio; `E_drift` the drift forecast's error; `E_naive` the naive forecast's error.

Whether the provider's price trend is steady enough to forecast. **How to read it:** Below 1: the drift beats the benchmark, budget with the trend. Above 1: assume today's prices.

Scale: < 0.95: The trend forecasts better (good); 0.95 to 1.05: On par with naive (neutral); ≥ 1.05: Naive forecasts better (bad).

*Example:* 0.75: the drift forecast is 25 % more accurate than the naive one.

*Pitfalls:* Needs 24 months at least (min_months): short indexes are left out.

#### Reference index

`X_p,t = 100 × V_p,t / V_ref,t`, where `X_p,t` the index of provider p at month t; `V_p,t` the value compared of provider p (a workload cost, a median price) at month t; `V_ref,t` the same for the reference provider picked.

Every provider's price relative to a reference provider, month by month, the reference at 100. **How to read it:** Below 100 cheaper than the reference, above dearer: 80 is 20 % cheaper, 125 is 25 % dearer. The line of a provider moving towards 100 is closing the gap.

Scale: < 90: Over 10 % cheaper than the reference (good); 90 to 98: Slightly cheaper (good); 98 to 102: On par (±2 %) (neutral); 102 to 125: Up to 25 % dearer (caution); ≥ 125: Over 25 % dearer (bad).

*Example:* Scaleway at 62 with AWS = 100: the same workload costs 38 % less at Scaleway.

*Pitfalls:* A month the reference has no price is left out. The index inherits the assumptions of the value compared (regions, redundancy, usage).

#### Workload cost

`W = Σ_i max(0, q_i − f_i) × u_i × R`, where `q_i` the quantity of item i billed (its driver times the usage assumptions, rounded by the billing rule); `f_i` its free quota (always-free; trials in a growth scenario); `u_i` its cheapest compliant price of the month in the regions chosen, in US dollars per unit; `R` the redundancy factor (multi-zone, multi-region).

What a use case costs at a provider, per month or per year (twelve months, the storage growing). **How to read it:** The absolute amount to budget. Compare providers on the same use case, location and assumptions; open the table for the item breakdown and the regions chosen.

*Example:* Small web application at 148 USD a month: 146 USD of servers, 2 USD of storage.

*Pitfalls:* A provider missing one item's price has no cost (unless partial costs are on, then it is cheaper only because something is missing).

#### Category median

`M = median_s(p_s)`, where `p_s` the like-for-like monthly price of service s of the category, in US dollars per unit.

The typical price of a provider's services of a category (a use case written as a category). **How to read it:** A quick view of a provider's price level in a category, per unit (hour, GiB-month...).

*Example:* Managed databases at 0.21 USD an hour, median of 40 services.

*Pitfalls:* The mix of services differs by provider: a provider offering only large instances reads dearer. Use a usage profile for a like-for-like workload.

#### Cumulative cost

`S_T = Σ_t≤T W_t − credits`, where `S_T` the total spent from the founding to month T; `W_t` the cost of month t of the growth scenario; `credits` the sign-up credit used up to month T.

The total a growing company would have spent at a provider since its founding. **How to read it:** The provider whose line ends lowest was the cheapest over the company's life. Crossing lines show a provider cheap for a start-up but dear at scale (or the reverse).

*Example:* 312,000 USD over eight years, of which 300 USD paid by the sign-up credit.

*Pitfalls:* Months without cost (a service not launched, no price archived) add nothing: compare totals over the months every provider covers.

#### Free tiers saved

`F_s = Σ_t (quota_t + credit_t)`, where `quota_t` what the free quotas saved in month t; `credit_t` what the sign-up credit paid in month t.

What the free offers saved a company over a growth scenario. **How to read it:** Large for a start-up, negligible at scale: it tells whether a free tier should weigh in the choice.

*Example:* 1,850 USD: a 300 USD credit and a year of 750 free machine-hours a month.

*Pitfalls:* Only offers with a stated quantity, on a product of the item's concept, in a convertible unit, apply.

#### Region distance

`d = 2r × asin(√hav(φ, λ))`, where `d` the great-circle distance from the company to the region, in km; `r` the Earth's radius, 6,371 km; `φ, λ` the latitudes and longitudes of the company (its country's business centre) and the region.

How far the region priced is from the company. **How to read it:** A proxy of latency: under 1,000 km is typically below 20 ms round trip. Pick the residency rule (country, jurisdiction) when the law matters more than latency.

Scale: < 1000: Nearby (low latency) (good); 1000 to 3000: Same continent (neutral); 3000 to 6000: Far (caution); ≥ 6000: Another continent (bad).

*Example:* eu-west-3 (Paris, 0 km) for a French company; eu-central-1 (Frankfurt, 890 km) from Warsaw.

*Pitfalls:* The company is placed at its country's business centre: a company in Marseille is 660 km from Paris.

#### Configuration gap

`G = C_k / C_best − 1`, where `G` the gap of a configuration; `C_k` the monthly cost of the configuration (ranked, median, 90th-percentile or dearest pick); `C_best` the monthly cost of the best configuration found at the provider.

How much dearer a configuration of a use case's services is than the best one at the same provider: what choosing badly costs. **How to read it:** The ranked alternatives close to 0 are near-ties (pick on other grounds: support, sovereignty, habits). A large median gap says the provider's catalogue punishes careless choices: optimise before comparing providers.

Scale: < 0.05: A near-tie with the best (good); 0.05 to 0.25: Somewhat dearer (neutral); 0.25 to 1: Up to twice the best (caution); ≥ 1: Over twice the best (bad).

*Example:* Startup MVP SaaS at AWS: best $48.42 a month (reserved), the median pick $432.98, a gap of +794 %.

*Pitfalls:* The dearest compliant pick is an upper bound, not a realistic choice: it may take a GPU machine for a web server. List prices only: the free tiers and the volume tiers past the first are not applied.
<!-- pricing:glossary:end -->

## Results

<!-- pricing:run:start -->
Computed on 2026-11-27 from the development database by `render-prices-doc`: 31 providers, compute indexes over 2014 to 2026, 384 provider months of changes, latest month 2026-11-30.
<!-- pricing:run:end -->

### Indicators per provider

<!-- pricing:providers:start -->
| Provider | Bloc | Products | Priced | Without public price | vCPU-hour | Machines | Egress per GiB | Regions | Free tiers |
|---|---|---|---|---|---|---|---|---|---|
| amazon-web-services | us | 333 | 65 % | 31 % | 0.0668 | 60,774 | 0.1080 | 106 | 257 |
| microsoft-azure | us | 233 | 79 % | 21 % | - | 0 | 0.0835 | 79 | 86 |
| google-cloud-platform | us | 204 | 69 % | 31 % | - | 0 | 0.0850 | 45 | 60 |
| ibm-cloud | us | 107 | 67 % | 33 % | 0.0164 | 6,210 | 0.1001 | 13 | 24 |
| oracle-cloud | us | 150 | 53 % | 46 % | - | 0 | 0.0250 | 1 | 23 |
| ovh-cloud | eu | 160 | 58 % | 24 % | 0.1111 | 4,335 | 0.0110 | 2 | 1 |
| scaleway | eu | 80 | 84 % | 16 % | 0.0321 | 1,092 | - | 0 | 1 |
| combell | eu | 56 | 46 % | 54 % | - | 0 | - | 0 | 0 |
| proximus-nxt | eu | 42 | 0 % | 100 % | - | 0 | - | 0 | 0 |
| stackit | eu | 45 | 87 % | 13 % | 0.1080 | 569 | - | 0 | 0 |
| t-cloud-public | eu | 63 | 89 % | 11 % | 0.1025 | 1,504 | - | 0 | 0 |
| aruba-cloud | eu | 39 | 82 % | 18 % | 0.0170 | 72 | - | 0 | 0 |
| seeweb | eu | 26 | 69 % | 31 % | 0.0347 | 23 | - | 0 | 0 |
| gcore | eu | 47 | 49 % | 51 % | 0.0261 | 451 | 0.0013 | 2 | 5 |
| deep-post-luxembourg | eu | 57 | 0 % | 100 % | - | 0 | - | 0 | 0 |
| arsys | eu | 49 | 55 % | 45 % | - | 0 | 0.0329 | 1 | 0 |
| gigas | eu | 17 | 0 % | 100 % | - | 0 | - | 0 | 0 |
| exoscale | other | 36 | 50 % | 19 % | 0.2796 | 213 | - | 0 | 0 |
| infomaniak | other | 43 | 40 % | 60 % | 0.0087 | 386 | - | 0 | 1 |
| civo | other | 27 | 74 % | 26 % | 0.0536 | 64 | - | 0 | 1 |
| krystal | other | 25 | 100 % | 0 % | - | 0 | 0.0262 | 1 | 0 |
| alibaba-cloud | cn | 208 | 39 % | 60 % | 0.0488 | 15,500 | - | 0 | 92 |
| huawei-cloud | cn | 167 | 69 % | 30 % | 0.0245 | 48,828 | - | 0 | 0 |
| tencent-cloud | cn | 219 | 53 % | 46 % | 0.0337 | 10,802 | - | 0 | 0 |
| baidu-ai-cloud | cn | 253 | 31 % | 65 % | - | 0 | - | 0 | 0 |
| volcano-engine | cn | 129 | 77 % | 23 % | - | 0 | - | 0 | 0 |
| china-telecom-cloud | cn | 169 | 0 % | 100 % | - | 0 | - | 0 | 0 |
| china-mobile-cloud | cn | 204 | 0 % | 0 % | - | 0 | - | 0 | 0 |
| yandex-cloud | ru | 72 | 94 % | 6 % | - | 0 | - | 0 | 46 |
| vk-cloud | ru | 51 | 45 % | 55 % | - | 0 | - | 0 | 1 |
| cloud-ru | ru | 135 | 76 % | 24 % | 0.0319 | 873 | - | 0 | 9 |
<!-- pricing:providers:end -->

### By geopolitical bloc

<!-- pricing:blocs:start -->
| Bloc | Provider | Products | Priced | Without public price | vCPU-hour | Egress per GiB |
|---|---|---|---|---|---|---|
| us | 5 | 1,027 | 67 % | 31 % | 0.0416 | 0.0850 |
| eu | 12 | 681 | 56 % | 40 % | 0.0347 | 0.0110 |
| cn | 7 | 1,349 | 36 % | 47 % | 0.0337 | - |
| ru | 3 | 258 | 75 % | 25 % | 0.0319 | - |
| other | 4 | 131 | 61 % | 31 % | 0.0536 | 0.0262 |
<!-- pricing:blocs:end -->

### Compute index

<!-- pricing:index:start -->
| Provider | First month | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| amazon-web-services | 2014-03 | 71 (0.0875) | 71 (0.0875) | 60 (0.0741) | 63 (0.0780) | 54 (0.0670) | 55 (0.0680) | 53 (0.0655) | 51 (0.0635) | 52 (0.0645) | 52 (0.0640) | 52 (0.0646) | 52 (0.0646) | 54 (0.0668) |
| alibaba-cloud | 2026-11 | - | - | - | - | - | - | - | - | - | - | - | - | 100 (0.0488) |
| huawei-cloud | 2022-04 | - | - | - | - | - | - | - | - | 100 (0.0570) | 100 (0.0570) | 100 (0.0570) | 100 (0.0570) | 43 (0.0245) |
| tencent-cloud | 2026-11 | - | - | - | - | - | - | - | - | - | - | - | - | 100 (0.0337) |
| ibm-cloud | 2026-11 | - | - | - | - | - | - | - | - | - | - | - | - | 100 (0.0164) |
| ovh-cloud | 2026-10 | - | - | - | - | - | - | - | - | - | - | - | - | 114 (0.1111) |
| scaleway | 2026-02 | - | - | - | - | - | - | - | - | - | - | - | - | 74 (0.0321) |
| exoscale | 2026-11 | - | - | - | - | - | - | - | - | - | - | - | - | 100 (0.2796) |
| stackit | 2026-11 | - | - | - | - | - | - | - | - | - | - | - | - | 100 (0.1080) |
| t-cloud-public | 2026-11 | - | - | - | - | - | - | - | - | - | - | - | - | 100 (0.1025) |
| cloud-ru | 2026-10 | - | - | - | - | - | - | - | - | - | - | - | - | 172 (0.0319) |
<!-- pricing:index:end -->

### Price changes

<!-- pricing:changes:start -->
| Provider | 2010 | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| amazon-web-services | +4 / -130 | +0 / -6 | +0 / -4 | +1 / -162 | +0 / -62 | +759 / -27641 | +563 / -49920 | +194 / -11373 | +25 / -980 | +37 / -290606 | +3217 / -33128 | +121 / -12753 | +4567 / -1769 | +638863 / -203797 | +288 / -33383 | +27 / -492 |
| microsoft-azure | - | +3 / -3 | +1 / -5 | +8 / -4 | +15 / -8 | +34 / -63 | +0 / -3 | +13 / -5 | +0 / -16 | - | +36 / -27 | - | - | +17 / -32 | +6 / -6 | +249 / -107 |
| google-cloud-platform | - | - | - | +0 / -43 | +0 / -12 | +0 / -40 | +2 / -0 | - | - | +0 / -4 | - | +0 / -8 | +32 / -0 | +2 / -1 | +128 / -316 | +558 / -23 |
| ibm-cloud | - | - | - | - | - | - | - | - | - | - | - | +1 / -0 | - | - | - | - |
| ovh-cloud | - | - | - | - | - | - | - | - | +0 / -18 | +15 / -22 | +17 / -16 | +54 / -104 | +1 / -1 | +0 / -11 | +12 / -13 | +180 / -21 |
| scaleway | - | - | - | - | - | +1 / -0 | +0 / -2 | - | - | +10 / -70 | - | +265 / -278 | +477 / -792 | +13 / -42 | - | - |
| combell | - | - | - | - | +2 / -0 | - | +13 / -0 | - | - | - | +8 / -0 | - | +12 / -0 | +9 / -0 | +9 / -1 | - |
| stackit | - | - | - | - | - | - | - | - | - | - | - | - | - | +0 / -32 | - | - |
| aruba-cloud | - | - | - | +6 / -1 | +0 / -1 | +1 / -0 | - | +6 / -0 | +10 / -3 | - | +0 / -2 | +2 / -5 | - | +1 / -9 | +0 / -5 | - |
| gcore | - | - | - | - | - | - | - | - | - | - | - | +24 / -13 | +13 / -79 | +0 / -8 | +177 / -22 | +4 / -20 |
| arsys | - | - | - | - | - | - | - | - | - | - | - | - | - | +6 / -4 | +1 / -0 | - |
| infomaniak | - | - | - | - | - | - | - | - | - | - | - | - | +10 / -0 | - | +1 / -0 | - |
| civo | - | - | - | - | - | - | - | - | - | - | - | +3 / -0 | +0 / -10 | +45 / -9 | +0 / -25 | +1 / -0 |
| krystal | - | - | - | - | - | - | - | - | - | +0 / -2 | - | - | - | - | - | - |
| alibaba-cloud | - | - | - | - | - | - | - | - | +9 / -36 | +983 / -89 | +72 / -91 | +278 / -242 | +311 / -563 | +30 / -47 | - | +5 / -158 |
| tencent-cloud | - | - | - | - | - | - | - | - | +1 / -0 | - | - | - | - | - | - | - |
| baidu-ai-cloud | - | - | - | - | - | - | - | - | - | - | - | +95 / -67 | +46 / -55 | +443 / -301 | +224 / -87 | +45 / -4 |
| china-telecom-cloud | - | - | - | - | - | - | - | - | - | - | - | - | +1 / -0 | +1 / -0 | +1 / -1 | +0 / -2 |
| yandex-cloud | - | - | - | - | - | - | - | - | +1 / -0 | - | +3 / -1 | +47 / -2 | - | - | - | - |
| selectel | - | - | - | - | - | - | - | - | - | +167 / -69 | +665 / -519 | +3228 / -2723 | +1366 / -1051 | +1248 / -2146 | +2939 / -2863 | +4793 / -1101 |
<!-- pricing:changes:end -->

### Reactions (lead-lag)

<!-- pricing:reactions:start -->
| Pair | Months | Lag | ρ | Granger p |
|---|---|---|---|---|
| amazon-web-services / infomaniak | 48 | 2 | -0.37 | 0.221 / 0.053 |
| amazon-web-services / huawei-cloud | 55 | 3 | -0.29 | 0.088 / 0.330 |
| infomaniak / huawei-cloud | 48 | -1 | -0.25 | 0.775 / 0.000 |
<!-- pricing:reactions:end -->

### EU Data Act

<!-- pricing:events:start -->
| Rule | Provider | EU regions | Other regions | EU effect |
|---|---|---|---|---|
| data-act-in-force | amazon-web-services | 0.000 (17) | 0.000 (76) | -0.000 |
| data-act-applies | amazon-web-services | 0.000 (20) | 0.000 (83) | 0.000 |
<!-- pricing:events:end -->

### Forecast back-test

<!-- pricing:backtest:start -->
| Provider | Months | Naive error | Drift error | Ratio |
|---|---|---|---|---|
| amazon-web-services | 141 | 0.0091 | 0.0147 | 1.62 |
| infomaniak | 37 | 0.0259 | 0.0262 | 1.01 |
| huawei-cloud | 44 | 0.0192 | 0.0190 | 0.99 |
<!-- pricing:backtest:end -->

## How credible is it?

The simulated costs are checked against costs recomputed from the providers' official price lists in
[simulator-credibility.md](simulator-credibility.md) (`uv run render-credibility-doc`).
