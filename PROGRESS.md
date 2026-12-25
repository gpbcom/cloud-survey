# Prices refactor: progress and choices

Refactor of the Analysis tab's "Price history" section into one **Prices** card (2026-11-27), then the
**Optimise** mode (best set of services per provider, steps 1–3) and the **credibility check** of the simulator.
Every choice below records what was decided, what was rejected, and why.

| Step | Status |
|---|---|
| Interview (3 rounds + follow-ups) | ✅ done |
| Data layer: regions, assumptions, growth scenarios, glossary | ✅ done |
| Costing: drivers, billing rules, free tiers, $/month or $/year | ✅ done |
| Compare: use case (profile, category), equivalent services, growth scenario, location | ✅ done |
| Prices card GUI (modes, glossary, side legends, folded tables, provider tabs) | ✅ done |
| Usage assumptions panel (database-backed) | ✅ done |
| Reference costs collected and imported, credibility check | ✅ done (first run) |
| Optimise: step 1 (every offer), step 2 (ranked), step 3 (MILP) | ✅ done |
| Docs (`docs/analysis/price-history.md`, `simulator-credibility.md`, technical docs) | ✅ done |
| Services without equivalent at every provider (fallbacks, optional items) | ✅ done |
| Storage-class requirement on items; Azure/Google machine sizes | ⏭️ next (see Limitations) |

## 1. Decisions taken in the interview

| Topic | Decision | Rejected alternatives |
|---|---|---|
| Layout | One **Prices** card, mode bar Compare / Evolution / Indicators; the old "Prices" view of "Cloud Provider general trends" removed | Extra tabs in the old card (too many tabs); one scrolling dashboard (charts squeezed) |
| Definitions | **Both** a colourized popover (ⓘ, table headers) and a glossary pane (closed by default, floating) | Popover only; pane only |
| Use case | Selectable: a **usage profile** (workload cost) or a **taxonomy category** (median price) | One of them only |
| Growth | A **timeline of profiles** (start-up → scale-up → large corporation, ramps), any founding month, historical prices in the past, latest prices projected | A growth multiplier on one profile (the service mix never changes); side-by-side segments (no timeline) |
| Location | **All of**: nearest compliant region per provider, per-provider override, region groups, multi-AZ / multi-region cost; residency rule selectable (nearest / jurisdiction / country / anywhere) | Manual picks only; region groups only |
| Region data | Curated `src/conf/prices/regions.yaml` | Guessing with the language model (cost, unverifiable) |
| Index | **Reference provider = 100**; absolute prices with a selectable aggregate (median / cheapest / mean / dearest / by region) | Cheapest = 100; own first month = 100 (kept in Indicators); today = 100 |
| Space | Controls fold into a one-line summary, tables folded, legends at the side and clickable, glossary floating | — |
| Output unit | **$/month or $/year**; a year is the **sum of 12 months** (each company year in a growth scenario) | Monthly × 12 everywhere; calendar years |
| Item model | **Both, per item**: a fixed quantity, or drivers × assumptions | Fixed quantities with multipliers only |
| Assumption levels | Global defaults < company stage < use-case profile < item | Fewer levels |
| Billing granularity | **Per-provider rules** (increment, minimum charge) applied with a run length | Ignore granularity; one global rounding |
| Storage | **No price data in files**: assumptions, billing rules and reference costs live in the database | A YAML file of a person's edits (first implemented, then moved to the database at your request) |
| Logging | DEBUG/INFO/WARNING/ERROR in every behavioural file touched; **models do not log** (project convention, enforced by `tests/conventions/errors`) | Logging in the models (would break the convention) |

## 2. Architecture

```
conf/prices/regions.yaml ─┐        conf/prices/usage-assumptions.yaml ─(seeds)─► usage_assumptions (DB)
conf/prices/growth-scenarios.yaml ─┤                                                        │
conf/help.yaml (pricing.indicators)┘                                                         ▼
                 RegionLocator ─► PriceComparison ─► ProfileCostHistory ─► WorkloadCalculator ─► UsageQuantifier
                                      │   ├─► PriceEvolution (category, equivalents)          (billing rules)
                                      │   ├─► GrowthCoster (timeline, launches, credits)
                                      │   ├─► WorkloadOptimiser ─► CandidateFinder ─► ProfileCostQueries.OFFER_CANDIDATES
                                      │   │        ├─► DominanceFilter ─► RankedEnumerator (step 2)
                                      │   │        └─► MilpOptimiser (step 3, SciPy/HiGHS)
                                      │   └─► PriceScale (aggregates, reference index)
                                      ▼
                              CompareResult ─► ComparePanel (chart / bars, table, ProviderNotes tabs)
cost_references (DB) ◄─ ReferenceImporter ;  SimulatorCredibility ─► docs/analysis/simulator-credibility.md
```

Folders follow CS-7 (at most five source files): `models/pricing/{location,compare,growth,glossary,assumptions,
credibility,optimise}`, `analytics/pricing/{location,costing,compare,growth,credibility,optimise}`,
`gui/analysis/prices/{glossary,layout,compare,assumptions}`.

## 3. Choices per feature

### 3.1 Regions and location
- **Stored codes resolve to curated regions**: exact code, else the longest curated prefix (AWS local zones, IBM's
  suffixed codes, Scaleway zones `fr-par-1` → `fr-par`), else city/country guesses (Gcore `Frankfurt-2`). *Why:* the
  database holds ~1,700 region codes; curating each one is not maintainable.
- **A `global` price** joins every region of its provider that has prices of its own; a provider pricing only `global`
  is placed at its sites, else its regions, else its headquarters. *Why:* AWS `global` (Route 53) made a pseudo-region
  at Stockholm, giving a Polish company "global" as nearest region (caught by a test).
- **Region codes collide across providers** (`ap-southeast-1` = Singapore at AWS, Hong Kong at Huawei): prices are read
  over the union of every provider's codes, then each provider keeps its own. *Why:* one query instead of one per
  provider.
- **Region opening years** gate the growth scenario: a region opened later is not eligible that year.
- **Distance** is great-circle from the country's business centre (documented pitfall: a company in Marseille).

### 3.2 Costing
- **Drivers**: fixed, instances, users, storage (monthly growth), runs. Hours convert to the item's unit through the
  existing `UnitConverter` durations (a month is 730 h; a vCPU-hour bills each vCPU of the minimum). *Why:* reuse
  (CS-1), and the 730-hour month providers bill.
- **Default active days = 730 / 24**, not 30.42: 24 × 30.42 gave 730.08 h (caught by a test).
- **Billing rounding**: a run's length is rounded to the microsecond before the increment (24 × 0.05 × 3600 =
  4320.0000000001 s billed 4321 s otherwise; caught by a test).
- **Free tiers**: always-free quotas apply everywhere; trials only in a growth scenario (account age); the largest
  sign-up credit pays the first bills until spent or expired. Quotas match an item through the **product names of its
  concept** and a convertible unit; vague units (`unit`, `other`) never match. *Why:* stored quotas name services
  ("Amazon CloudFront"), not concepts ("CDN").
- **Per-region prices** take the cheapest of a region's codes (zones, local zones); a region pricing an item itself
  wins over a `global` price.
- **Partial costs** (option): items without price are left out and said so. Off by default: a partial cost is not
  like-for-like.
- **Assumptions in the database** (`usage_assumptions`, migration 0030): seeded from the shipped YAML, written again
  when the YAML changes while nobody edited it, a person's set kept until "Restore defaults". Profile-level
  assumptions are a column of `usage_profiles` (migration 0029); item-level ones live in the items' JSONB.

### 3.3 Compare and growth
- **Use case by category / equivalents** reuse `PriceEvolution` (no second engine, CS-1).
- **Growth**: per month, the stage started last, ramped linearly from the stage before; price month = the month
  itself, or the latest month with every item priced (projected, dashed). Gaps are typed (`not-launched`,
  `region-not-open`, `not-archived`, `not-priced`, `not-eligible`) and shown per provider. Launch = the first catalogue
  product of the item's concept at the provider (`products.added_at`).
- **Aggregate "by region" in a growth scenario** falls back to the median (a growth line per region was judged
  unreadable); said in the docs.
- **Logarithmic axis** switches on automatically when values span over 50× (an outlier flattened every other line).

### 3.4 GUI
- **Mode bar** = the card's own tab bar (`ResultsCard`), the mode remembered. Indicators keep their sub-tabs.
- **Glossary**: 25 definitions in `help.yaml` (formula, coloured terms, meaning, reading, scale, example, pitfalls); a
  test checks every `PriceIndicator` is defined and every term appears in its formula. Terms are coloured with
  word-boundary matching (so `p` does not colour inside `F-test`). Table cells take the tone of the indicator's scale.
- **Readable details**: the notes paragraph was replaced, at your request, by **tabs per provider** (ranking first,
  then each provider, then "Not compared" with reasons).
- **Side legend** added to `TimeSeriesChart` (opt-in, the other charts unchanged); bar charts got a `ChartLegend`.
- **Chart space**: the event strip is reserved only when events are drawn. The hint and the Glossary button moved
  onto the mode bar's row. The table and the per-provider details fold behind one toggle (`ChartDrawer` tabs). The
  empty notes line is hidden. In the Analysis column the chart grows until the Prices section is one screen tall.
  Measured on a 1600×1000 window (Compare, reference index, 5 providers):

  | View | Before | After |
  |---|---|---|
  | Regular: chart height | 420 px, 69% of the card | 794 px, 89% of the card, the section as tall as the visible column (980 px) |
  | Widened 1900×1150: chart height | 79% of the window | 994 px, 86% of the window |
  | Focus on, regular | — | 890 px, 100% of the card (1524×890), the section as tall as the visible column |
  | Focus on, widened 1900×1150 | — | 1150 px, 100% of the window (1900×1150), its header and margins hidden |

  Without Focus, what is left besides the chart is the mode bar (29 px), the folded controls (25 px), the drawer
  toggle (about 25 px) and the layout spacing, plus the window's own header (48 px) when widened. You confirmed
  (2026-11-27, after the interview record was re-read to you) the decisions of section 1 as recorded, and chose a
  **Focus mode** over keeping or merging these rows: `⤢ Focus` on the mode bar hides them all, `⤡ Show the controls`
  (bottom-right, under the legend) or Esc brings them back. In the regular view the Analysis section's own title row
  stays: it is how the page is navigated and folded. Widen + Focus is the chart alone on the whole window.
- **Usage assumptions panel**: four tabs (defaults, stages, profiles and items, billing rules), each assumption "set
  here" or "kept from below" with the inherited value greyed, a live preview of the quantities billed.

### 3.5 Optimise (steps 1–3)
- **Step 1, every offer**: `OFFER_CANDIDATES` matches a price by capability: the concept's products (row or service
  link), any product in the concept's **taxonomy categories**, or (only at a provider without product of the concept)
  the concept's **price families**. *Why the restriction:* the family path let OVHcloud database compute in as an
  "application server" (seen on live data). Commitments are read **without upfront only**: AWS partial/all-upfront
  rows carry only the hourly part, which made a reserved fleet look 3× too cheap (seen on live data). The 200 cheapest
  per provider, region and model are read, then the **dominance filter** drops offers another beats on price and size
  (only offers knowing the same sizes compare: an unknown size may be larger; caught by a test).
- **Step 2, ranked**: each item's offers sorted, the k cheapest configurations enumerated exactly with a heap (the
  "k smallest sums" problem); spread = median, 90th-percentile and dearest offer of each item. *Why not true
  percentiles of all configurations:* the product space is too large; per-item percentiles are explainable and
  bounded.
- **Step 3, MILP** (SciPy `milp` = HiGHS; no new dependency, SciPy was already required):
  - non-packed item: binary choice of one offer, cost = quantity × price;
  - packed item (hourly, vCPU or memory minimum): integer instances of any offer, `u ≤ k ≤ 1000·u`, vCPU and memory
    sums ≥ the needed instances' (each instance ≥ **half** an instance needed: eight 0.5 GiB nanos as one app server
    appeared on live data);
  - committed offers billed 730 h, on-demand the hours run: the solver commits only where usage pays;
  - one region (binary per region, `global` fits any) when "One region" is on;
  - alternatives by **no-good cuts** (the binaries used may not all be used again), so each is a different set;
  - limits: 60 offers per item, 1,000 instances per offer, 20 s per solve.
- **Not modelled in step 3** (documented): volume tiers past the first, free tiers inside the solver, upfront
  payments, data-transfer coupling between regions (only co-location), licence-per-core beyond what prices include.
- **Live check (Startup MVP SaaS, France, jurisdiction)**: AWS best **$48.42/month** with 3-year/1-year no-upfront
  reservations vs **$80.10** on demand (≈40 % saving, consistent with AWS's published no-upfront discounts); median
  pick $432.98, a +794 % configuration gap. OVHcloud best $51.36.

### 3.6 Credibility
- A background agent collected **393 references** (234 recomputed from official price lists at 9 provider/regions,
  159 published estimates) with every source; they are imported into `cost_references` (migration 0031); the staging
  JSON is not kept in the repository. Sources and limitations are in `docs/analysis/simulator-credibility.md`.
- Two Redcentric (UK G-Cloud) references are skipped: the provider is not followed.
- **First run**: exact on like-for-like machines (Compute fleet to the cent at AWS, Exoscale, Scaleway); coverage 39 /
  234 (17 %); storage-heavy use cases far too cheap (archive class picked). Verdict and causes in the doc.

### 3.7 Services without an equivalent at every provider
- **Request:** the simulator must compare a use case relying on a service only some providers offer.
- **Choice:** per item, `fallbacks` (a recipe of items replacing it, all together) and `optional` (left out). *Why
  both:* a managed service usually has a self-managed equivalent (fallback); a niche capability (quantum emulation)
  has none, and should not disqualify a provider (optional). *Rejected:* leaving such providers out (the previous
  behaviour: unfair, a third of the comparison vanished); pricing the closest other concept automatically (silent
  and unexplainable).
- **One level of fallbacks** (a fallback has none, validated): simple, predictable, enough for self-managed recipes.
- **Resolution** (`ItemResolver`, pure) per provider and region (costs, Optimise) and per month (growth: a service
  launched later runs its fallbacks until then; launch gaps are not raised for items with fallbacks or optional).
  Fallbacks are priced under `item ▸ fallback` labels so two items' fallbacks never mix.
- **Transparency:** every replacement or omission becomes a note of the provider (`ProfileCost.substitutions`, the
  Optimise notes), shown in its tab.
- **Profile editor** (`UsageItemRow`) now writes back the fields it does not edit (`usage`, `fallbacks`,
  `optional`): saving a profile there used to drop them (found while implementing this).
- **Use cases added:** *Scale-up document store platform* (managed document database, priced only at Azure, else a
  replica set on VMs + block volumes), *Startup semantic search API* (vector search, only Google Cloud, else a vector
  database server + volume), *Scale-up AI research lab* (quantum emulators, only OVHcloud, optional). The concepts
  fixture of the catalogue test gained `Managed document database` and `Block storage volumes` (both in the database).
- **Live check** (document store, France): AWS $667.60, OVHcloud $503.45, Scaleway $359.36, Exoscale $743.20 a month,
  each with "Document database: no equivalent service, replaced by Replica set nodes + Database volumes." Azure still
  drops out, on its machine sizes (limitation 2), not on the document database.

### 3.8 FinOps levers (2026-11-30)

Goal: rank the best combinations of services of each provider with the FinOps levers, print what is available and
warn what is missing. Doc: [docs/analysis/finops-levers.md](docs/analysis/finops-levers.md).

| Decision (interview 2026-11-30) | Implementation |
|---|---|
| Spot: crawl real prices | Azure "Spot"/"Low Priority" meters (354,972 rows stored as on demand) and Google "Spot/Preemptible" SKUs relabelled as spot. Google "Commitment …" SKUs (CUDs, stored as on demand) relabelled as commitments with their term. Migration 0032 recomputes the fingerprints and clears the compare keys. New AWS spot step (`spot.json` feed, sizes from the Spot Instance Advisor data, `AWS_PRICE_STEPS`). Done by a sub-agent in its own worktree, then applied. |
| Flags with the 4 levels | `interruptible`, `scheduled`, `own_licences`, `office_hours_per_day`, `office_days` in `UsageAssumptions`. `access` (frequent / infrequent / archive) on storage items. |
| Commit the steady baseline, every term and payment | Offer query pairs AWS partial/all-upfront fees (rate code `2TG2D8R56U`) and spreads them over the term's hours. The milp commits only where 730 h a month pays. Growth: `CommitmentLadder` (waterline over the term) on each provider's machines' share, from the last stage optimised with commitments only. |
| Sustained use, own licences, negotiated %, ARM + tiering | `SustainedUseRule` (Google, seeded, rule-based), `ProviderDiscount` (off by default, not public), BYOL rows and Azure Hybrid Benefit (Linux price for Windows), ARM detection, storage-class classification, all in `OfferScope` / `LeverPricer`. |
| Print what is available, warn what is missing | `LeverCoverage` per provider and lever (used / available / missing / not applicable / off). A "FinOps levers" tab (matrix and baseline), a section per provider, item levers and savings. |

Fixes found on the way:
- AWS Dedicated Host licence fees (`Tenancy: Host`, e.g. $0.125/h "SUSE … Host") were read as machine prices.
- S3 Intelligent-Tiering archive tiers (`INT-DAA`) were read as standard storage.
- AWS BYOL Windows prices and archive storage classes were picked without any flag.
- Saving the assumptions panel would have dropped the levers set by hand.

Live runs (Startup MVP SaaS, France):
- before the crawl work: AWS 83.83 → 35.48 USD a month (commitments 38.31, ARM 10.04);
- after migration 0032 (370,335 rows relabelled) and the AWS spot crawl (38,305 prices), with the application server
  interruptible and the uploads infrequent: AWS 83.83 → 27.31 (spot + ARM 28.26, commitments 28.28), OVH 52.01 →
  51.36. Warnings: spot at OVH and Scaleway, ARM at Azure, Google, OVH and Scaleway. Azure and Google get no machine
  offer (no sizes).

## 4. Limitations and next steps

1. ~~Storage class requirement on items~~: done in the Optimise mode (`access`, lever `tiering`, 2026-11-30). The
   Compare mode's cost history still reads any class: to align.
2. **Machine sizes for Azure and Google Cloud**: Azure prices carry no vCPU or memory, Google prices cores and RAM as
   separate SKUs, so machine minimums cannot be met there (Optimise: "no offer for Application server").
3. **Credibility of the Optimise mode**: rerun `SimulatorCredibility` on the Optimise mode per reference region to
   measure the coverage gained by capability matching.
4. **Correspondence coverage**: "Managed Redis cache", "Persistent block volumes" and other concepts have no product
   at several providers.
5. Step 3 extensions: volume tiers (piecewise linear), free tiers as zero-cost capacity, egress coupling between
   regions, upfront payments amortised over the term.
6. Region catalogue: 42 Azure and 66 Google Cloud stored codes are not placed yet (warnings logged); add them.
7. Block-storage matching in Optimise can pick a snapshot price for "Block storage volumes" (seen at AWS): same root
   cause as limitation 1, a class or kind requirement on storage items.
8. Fallbacks and the optional flag are edited in `usage-profiles.yaml` (the profile editor keeps them but has no
   column for them yet).

## 5. Database migrations (applied to the local database)

| Revision | Change | Reversible |
|---|---|---|
| 0029 | `usage_profiles.assumptions` (JSONB) | yes (`migrate-db downgrade 0028`) |
| 0030 | `usage_assumptions` table (name, defaults, stages, billing, origin, edited) | yes |
| 0031 | `cost_references` table (+ index on profile) | yes |
| 0032 | Spot and commitment price models: Azure and Google rows relabelled, fingerprints recomputed, compare keys cleared | yes |

## 6. Tests and rules

- New tests: models (location, compare, growth, glossary, assumptions, optimise, credibility), analytics (locator,
  quantifier, calculator, free offers, scale, growth, comparison, credibility, optimise), storage (assumptions,
  references, on the test database), GUI (glossary, layout, compare, optimisation view, assumptions panel, card).
- Coding rules: CS-1, 2, 3, 4, 6, 7, 11, 14, 15, 16 checked on the change. **Not applied, with reason:** CS-3 to the
  SQLAlchemy rows and TypedDicts (the project's rows and keys declare no constructor, the established pattern); CS-7
  to `scripts/migrations/versions` (Alembic's own layout). CS-8/9/10/12/13 are out of scope (other projects, Lambda,
  CloudFormation, no retries added).
- Convention tests (`tests/conventions`): every failure of the files touched was fixed (method layout, typing,
  prose, error logging). The remaining failures are in files this work did not touch (`check_picker.py`,
  `llm/exception.py`, `crawler/factory.py`, `llm/base/factory.py`, `tests/storage/repositories/pricing/
  test_price_series_queries.py`).
- Full suite (2026-11-27): the failures left are documents that do not exist in the repository (compounding,
  ecosystems, niches, markets, price sources guide, chronology guide), crawler fixtures and the main-script source list:
  none in the files of this work. Two main-window GUI tests fail only inside the full run (they pass alone).

<!-- repair:start -->
## 7. Price data repair (2026-12-23)

The crawler and merge fixes below are applied and tested, and the archived history of the providers read again today is re-read from scratch, one provider at a time (back up, delete, read again), so that the database matches what a fresh clone builds. Backups: `output/backups/history-reread/`. Live rows whose key changed with fix 8 are renamed in place (rename lists in `output/backups/*-rekey-*.csv`), so their history goes on.

> ⏯️ Paused on 2026-12-23 at 23:51 (the Internet Archive answered busy from 23:29), **resumed on 2026-12-24 at 08:24** with `output/recrawl/resume.sh` (at Volcano, its 86 recorded captures kept).

> ⏸️ 2026-12-24 10:04: the archive refused every page from 08:47 while the crawler kept asking. The crawler units are stopped; unit `recrawl-wait-archive` (`output/recrawl/wait-for-archive.sh`) probes once every 10 minutes and runs `resume.sh` after 3 good answers in a row. Its log: `output/recrawl/wait-for-archive.log`. It resumed the re-read at 10:25.

> ⏸️ 2026-12-24 16:06: from 10:36 the archive again refused nearly every page (2 served in 5.5 hours). Stopped on request; request spacing raised from 5 s to 10 s (`request_delay_ms: 10000` in `src/conf/prices/archive.yaml`). The waiter sleeps one hour, probes from 17:07 and runs `resume.sh` after 3 good answers in a row (Volcano resumes without a new deletion, its recorded captures kept). It resumed at 17:27; the archive served pages until 17:43, then refused them again.

> ⏸️ 2026-12-25 00:55: stopped by request (no page served since 18:05). From 08:00 unit `recrawl-bursts` (`output/recrawl/bursts.sh`, log `output/recrawl/bursts.log`) runs the re-read in 10-minute bursts, one an hour, until the sequence ends; then the help pages and the catch-up finish. Each step of `history-reread.sh` now resumes safely wherever a burst stops it.

### 7.0 Every provider, every step (updated 2026-12-25 11:13)

Steps: 1. live price crawl, 2. live keys renamed after fix 8, 3. archived history backed up, deleted and read again, 4. archive requests dropped in step 3 read again. Fixes 7 to 11 reached the live crawler on 2026-12-23 at 20:21: a ⚠️ crawl ran before them. They change only the rows read from pricing pages and documentation (`page`, `docs`), counted in brackets; API, calculator and price list rows are read by each provider's own code and are not affected. The dated steps are in §7.5.

| Provider | Open rows | Archived rows | 1. Live crawl (latest) | 2. Key renaming (fix 8) | 3. Archived history re-read | 4. Catch-up of dropped requests | Still open |
|---|---|---|---|---|---|---|---|
| Oracle | 797 | 165 | ✅ 12-24 19:17: 0 closed / 0 inserted | – not run | 1/12 ✅ done | – | – |
| China Telecom | 169 | 47 | ✅ 12-24 19:17: 0 closed / 0 inserted | – not run | 2/12 ✅ done | – | Help price pages (`ctyun.cn/help/price/`) read after the re-read |
| Volcano | 39,154 | 30 | ✅ 12-23 22:21: 151 closed / 133 inserted | ✅ 2,618 renamed | 3/12 ⏸️ paused | ⏳ 3 request(s) queued | – |
| Aruba | 944 | 1,823 | ✅ 12-23 23:08: 11 closed / 11 inserted | ✅ 20 renamed | 4/12 ⏳ waiting, data untouched | – | – |
| Scaleway | 5,294 | 5,204 | ✅ 12-24 19:20: 0 closed / 0 inserted | – not run | 5/12 ⏳ waiting, data untouched | – | – |
| OVH | 73,863 | 33,764 | ✅ 12-23 23:06: 10 closed / 10 inserted | ✅ 16 renamed | 6/12 ⏳ waiting, data untouched | – | – |
| Azure | 1,382,396 | 6,918 | ✅ 12-24 20:25: 0 closed / 486 inserted | – not run | 7/12 ⏳ waiting, data untouched | – | – |
| Cloud.ru | 3,751 | 5,656 | ✅ 12-24 19:23: 0 closed / 0 inserted | – not run | 8/12 ⏳ waiting, data untouched | – | `other` rows left from the bad-price list |
| Tencent | 74,719 | 4,383 | ✅ 12-23 22:15: 48 closed / 18 inserted | ✅ 11,587 renamed | 9/12 ⏳ waiting, data untouched | – | – |
| Alibaba | 229,777 | 51,323 | ✅ 12-23 22:25: 62 closed / 58 inserted | ✅ 3,264 renamed | 10/12 ⏳ waiting, data untouched | – | – |
| Baidu | 7,877 | 46,286 | ✅ 12-23 23:08: 24 closed / 2 inserted | ✅ 3,300 renamed | 11/12 ⏳ waiting, data untouched | – | SSL rows left from the bad-price list |
| Google | 111,746 | 23,377 | ✅ 12-24 19:23: 2 closed / 35 inserted | – not run | 12/12 ⏳ waiting, data untouched | – | Rerun the regulation-paper study (claim 8) after its re-read |
| AWS | 8,712,025 | 4,479 | ✅ 12-24 20:24: 29,869 closed / 56,328 inserted | – not run | – not in this re-read (old reader's rows) | – | 10,802,785 `list-version` rows from AWS's own price list archive (2014-12 to 2026-10), not read through the Internet Archive; licence rows among them: decision pending |
| Arsys | 267 | 149 | ✅ 12-24 19:20: 0 closed / 0 inserted | – not run | – not in this re-read (old reader's rows) | – | – |
| Civo | 576 | 482 | ✅ 12-23 23:28: 2 closed / 370 inserted | ✅ 0 renamed | – not in this re-read (old reader's rows) | – | Competitor prices on its pages kept (decided); London zone only |
| Combell | 271 | 3,010 | ✅ 12-24 19:19: 0 closed / 0 inserted | – not run | – not in this re-read (old reader's rows) | – | – |
| DEEP (POST Luxembourg) | 57 | 0 | ✅ 12-24 19:17: 0 closed / 0 inserted | – not run | – no archived rows | – | – |
| Exoscale | 300 | 5 | ✅ 12-24 19:30: 289 closed / 293 inserted | – not run | – not in this re-read (old reader's rows) | – | – |
| Gcore | 1,043 | 9,240 | ✅ 12-24 20:06: 3 closed / 3 inserted | – not run | – not in this re-read (old reader's rows) | – | – |
| Gigas | 17 | 0 | ✅ 12-24 19:17: 0 closed / 0 inserted | – not run | – no archived rows | – | – |
| Huawei | 318,962 | 6,135 | ✅ 12-23 23:02: 0 closed / 0 inserted | ✅ 0 renamed | – not in this re-read (old reader's rows) | – | – |
| IBM | 34,326 | 619 | ✅ 12-24 21:26: 0 closed / 0 inserted | – not run | – not in this re-read (old reader's rows) | – | False price of 7 read from an image; per-TB rows left from the bad-price list |
| Infomaniak | 413 | 208 | ✅ 12-24 19:22: 0 closed / 0 inserted | – not run | – not in this re-read (old reader's rows) | – | – |
| Krystal | 967 | 116 | ✅ 12-24 19:20: 0 closed / 0 inserted | – not run | – not in this re-read (old reader's rows) | – | Rows left from the bad-price list |
| Proximus NXT | 42 | 0 | ✅ 12-24 19:17: 0 closed / 0 inserted | – not run | – no archived rows | – | – |
| STACKIT | 1,160 | 5,098 | ✅ 12-24 19:17: 9 closed / 13 inserted | – not run | – not in this re-read (old reader's rows) | – | – |
| Seeweb | 222 | 0 | ✅ 12-23 22:27: 0 closed / 0 inserted | ✅ 2 renamed | – no archived rows | – | – |
| Selectel | 3,831 | 35,139 | ✅ 12-24 19:21: 9 closed / 9 inserted | – not run | – not in this re-read (old reader's rows) | – | – |
| T-Cloud | 19,606 | 61 | ✅ 12-24 19:22: 0 closed / 0 inserted | – not run | – not in this re-read (old reader's rows) | – | – |
| VK Cloud | 375 | 0 | ✅ 12-24 19:19: 218 closed / 293 inserted | – not run | – no archived rows | – | – |
| Yandex | 1,946 | 318 | ✅ 12-24 19:18: 757 closed / 754 inserted | – not run | – not in this re-read (old reader's rows) | – | – |

### 7.0b Live price crawls re-run with every fix (updated 2026-12-25 11:13)

| Job | Provider | State | Rows closed / inserted | Closed rows back under the same key (same price) | Keys no longer read | Sources read whole | Errors in the job |
|---|---|---|---|---|---|---|---|
| aws | AWS | ✅ done | 29,869 / 56,328 | 29,604 (3) | 264 | 712 | 0 |
| europe | Scaleway | ✅ done | 0 / 0 | 0 (0) | 0 | 4 | 0 |
| europe | Cloud.ru | ✅ done | 0 / 0 | 0 (0) | 0 | 259 | 0 |
| europe | Krystal | ✅ done | 0 / 0 | 0 (0) | 0 | 29 | 0 |
| europe | T-Cloud | ✅ done | 0 / 0 | 0 (0) | 0 | 15 | 0 |
| europe | Selectel | ✅ done | 9 / 9 | 9 (0) | 0 | 64 | 0 |
| europe | Gcore | ✅ done | 3 / 3 | 3 (2) | 0 | 74 | 0 |
| europe | Combell | ✅ done | 0 / 0 | 0 (0) | 0 | 77 | 0 |
| europe | Arsys | ✅ done | 0 / 0 | 0 (0) | 0 | 73 | 0 |
| europe | Infomaniak | ✅ done | 0 / 0 | 0 (0) | 0 | 73 | 0 |
| hyperscalers | Azure | ✅ done | 0 / 486 | 0 (0) | 0 | 73 | 0 |
| hyperscalers | Google | ✅ done | 2 / 35 | 2 (2) | 0 | 77 | 0 |
| hyperscalers | IBM | ✅ done | 0 / 0 | 0 (0) | 0 | 30 | 0 |
| hyperscalers | Oracle | ✅ done | 0 / 0 | 0 (0) | 0 | 71 | 0 |
| others | China Telecom | ✅ done | 0 / 0 | 0 (0) | 0 | 1 | 0 |
| others | DEEP (POST Luxembourg) | ✅ done | 0 / 0 | 0 (0) | 0 | 1 | 0 |
| others | Exoscale | ✅ done | 286 / 289 | 8 (8) | 4 | 3 | 0 |
| others | Gigas | ✅ done | 0 / 0 | 0 (0) | 0 | 1 | 0 |
| others | Proximus NXT | ✅ done | 0 / 0 | 0 (0) | 0 | 1 | 0 |
| others | STACKIT | ✅ done | 9 / 13 | 9 (7) | 0 | 7 | 0 |
| others | VK Cloud | ✅ done | 218 / 293 | 172 (2) | 46 | 76 | 0 |
| others | Yandex | ✅ done | 757 / 754 | 692 (666) | 64 | 13 | 0 |

### 7.1 Fixes

| # | Fix | Status |
|---|---|---|
| Merge | A capture read again corrects the rows it stored the first time (same history as a fresh read) | ✅ done |
| 1 | Tencent targets read until 2019-12-31 (later captures are empty script shells); their rows end there | ✅ done |
| 2 | Alibaba prices embedded as JSON in `price/detail` pages are read | ✅ done |
| 3 | 21 TcaplusDB rows filed under Tencent Elasticsearch deleted (backed up); the page is excluded | ✅ done |
| 4 | Tracking parameters (`spm`, `scm`, `aly_as`, `userCode`, `from_qcintl`, `_vtm_`) dropped, no day lost | ✅ done |
| 5 | Escaped addresses compared the same way on both sides (no page re-read on every run) | ✅ done |
| 6 | The run log counts the snapshots merged | ✅ done |
| 7 | Validity columns (months, years) are not prices | ✅ done |
| 8 | Tier rows keyed by their labels and tabs, not their position | ✅ done |
| 9 | Spec columns with slash or size/count headers (`CPU/核`, `存储（G）`, `IP（个）`) are not prices | ✅ done |
| 10 | Script, style, font and image addresses skipped; heavy whole-site listings narrowed | ✅ done |
| 11 | Promotional banners (仅需, 低至, 限时, 爆款…) are not prices | ✅ done |

### 7.2 Archived history re-read (updated 2026-12-25 11:13)

| # | Provider | State | Rows before | Captures before | Captures to read (this run) | Captures recorded | Rows now | Rows ended / inserted |
|---|---|---|---|---|---|---|---|---|
| 1 | Oracle | ✅ done | 198 | 311 | 312 | 309 | 165 | 159 / 176 |
| 2 | China Telecom | ✅ done | 172 | 263 | 164 | 161 | 47 | 18 / 76 |
| 3 | Volcano | ⏸️ paused, waiting for the archive | 207 | 374 | 59 | 91 | 30 | 0 / 30 |
| 4 | Aruba | ⏳ waiting, data untouched | 1,823 | 418 | – | – | – | – |
| 5 | Scaleway | ⏳ waiting, data untouched | 5,204 | 413 | – | – | – | – |
| 6 | OVH | ⏳ waiting, data untouched | 33,764 | 328 | – | – | – | – |
| 7 | Azure | ⏳ waiting, data untouched | 6,918 | 1,539 | – | – | – | – |
| 8 | Cloud.ru | ⏳ waiting, data untouched | 5,656 | 698 | – | – | – | – |
| 9 | Tencent | ⏳ waiting, data untouched | 4,383 | 2,454 | – | – | – | – |
| 10 | Alibaba | ⏳ waiting, data untouched | 51,323 | 1,270 | – | – | – | – |
| 11 | Baidu | ⏳ waiting, data untouched | 46,286 | 2,240 | – | – | – | – |
| 12 | Google | ⏳ waiting, data untouched | 23,377 | 978 | – | – | – | – |

Archive, last 2 minutes: none. Whole re-read: 2 errors, 18 warnings, 2 requests dropped. Unit `recrawl-history-reread`: inactive.

### 7.3 Live key renaming, fix 8 (updated 2026-12-25 11:13)

| Provider | State | Rows renamed | Left unmatched | Live merge: closed / inserted |
|---|---|---|---|---|
| Tencent | ✅ done | 11,587 | 100 | 48 / 18 |
| Alibaba | ✅ done | 3,264 | 63 | 62 / 58 |
| Baidu | ✅ done | 3,300 | 16 | 24 / 2 |
| Volcano | ✅ done | 2,618 | 65 | 151 / 133 |
| Civo | ✅ done | 0 | 69 | 412 / 93 |
| Aruba | ✅ done | 20 | 0 | 11 / 11 |
| OVH | ✅ done | 16 | 10 | 10 / 10 |
| Huawei | ✅ done | 0 | 0 | 0 / 0 |
| Seeweb | ✅ done | 2 | 0 | 0 / 0 |

### 7.4 Left to do

- The 13 providers not re-read today (Selectel, Gcore, STACKIT, IBM, Combell, Yandex, Civo, Arsys, Krystal, T-Cloud, Infomaniak, Exoscale, AWS) still hold archived rows read by the old reader.
- ✅ **Civo live prices repaired (23:30):** Civo moved its pricing page to Next.js, the crawler read 3 prices and the 23:09 merge closed 411 rows. The parser now reads the page data (`flight_prices.py`, `price_fields.py`, 53 tests); the fixed crawl read 371 prices; 287 closed rows reopened (same key and fingerprint), 7 repriced rows start where the old ones ended; 118 keys the page no longer has stay closed (15 removed or renamed products, 102 generic Object Store table rows, 1 Konstruct). Backups: `output/backups/civo-reopen/`. Catalogue crawl fixed too (55 tests). Not fixed (by choice): competitor prices quoted on Civo product pages stay stored as Civo prices (decided 23:33: not filtered); other zones not read.
- Requests the archive refused 4 times are read again by unit `recrawl-catch-up` (`output/recrawl/catch-up-after.sh`) once the re-read and the help pages are over (so far: Volcano `pricing` and `docs/508/65935` listings, dropped 08:28 and 08:33). Since 09:25 the sequence probes the archive index and a page capture before each deletion and waits for 3 good answers 5 minutes apart, so no provider is deleted while the archive refuses listings or pages.
- The false IBM price of 7 read from an image is still stored.
- China Telecom help price pages (`ctyun.cn/help/price/`, 4 captures from 2013, 3 rows before): target added and surveyed; read by unit `recrawl-ctyun-help` once the re-read sequence ends.
- `uv run render-price-history-doc` fails: `docs/technical/22-price-sources.md`, the page it fills, no longer exists (it predates these fixes).
- Rerun the regulation-paper study (claim 8) once Google's history is read again.

### 7.5 Every step, per provider (updated 2026-12-25 11:13)

| Time | Provider | Step |
|---|---|---|
| 12-22 22:51 | Oracle | Live crawl finished (`azure-oracle-gcp.log`): 15 closed, 16 inserted |
| 12-22 23:03 | Google | Live crawl finished (`ibm-azure-gcp.log`): 4,672 closed, 5,065 inserted |
| 12-22 23:09 | Aruba | Live crawl finished (`europe.log`): 104 closed, 97 inserted |
| 12-22 23:09 | Krystal | Live crawl finished (`europe.log`): 69 closed, 787 inserted |
| 12-22 23:09 | T-Cloud | Live crawl finished (`europe.log`): 190 closed, 190 inserted |
| 12-22 23:12 | OVH | Live crawl finished (`europe.log`): 1,560 closed, 1,382 inserted |
| 12-22 23:13 | Cloud.ru | Live crawl finished (`europe.log`): 3,315 closed, 0 inserted |
| 12-22 23:32 | Cloud.ru | Live crawl finished (`cloud-ru.log`): 1,225 closed, 1,582 inserted |
| 12-22 23:43 | Aruba | Live crawl finished (`sweep.log`): 0 closed, 0 inserted |
| 12-22 23:43 | Combell | Live crawl finished (`sweep.log`): 4 closed, 4 inserted |
| 12-22 23:44 | Arsys | Live crawl finished (`sweep.log`): 0 closed, 0 inserted |
| 12-22 23:44 | Infomaniak | Live crawl finished (`sweep.log`): 0 closed, 107 inserted |
| 12-22 23:44 | Krystal | Live crawl finished (`sweep.log`): 0 closed, 4 inserted |
| 12-22 23:44 | Scaleway | Live crawl finished (`sweep.log`): 174 closed, 259 inserted |
| 12-22 23:45 | Seeweb | Live crawl finished (`sweep.log`): 2 closed, 2 inserted |
| 12-22 23:45 | Selectel | Live crawl finished (`sweep.log`): 341 closed, 326 inserted |
| 12-22 23:46 | Huawei | Live crawl finished (`huawei-pass1.log`): 28 closed, 3,118 inserted |
| 12-22 23:48 | OVH | Live crawl finished (`sweep.log`): 0 closed, 0 inserted |
| 12-22 23:52 | Krystal | Live crawl finished (`krystal.log`): 7 closed, 3 inserted |
| 12-22 23:55 | Alibaba | Live crawl finished (`asia.log`): 5,621 closed, 6,032 inserted |
| 12-23 00:01 | Tencent | Live crawl finished (`asia.log`): 5,409 closed, 5,792 inserted |
| 12-23 00:07 | Volcano | Live crawl finished (`asia.log`): 1,226 closed, 1,225 inserted |
| 12-23 00:24 | Azure | Live crawl finished (`ibm-azure-gcp.log`): 31,269 closed, 83,277 inserted |
| 12-23 00:30 | Baidu | Live crawl finished (`asia.log`): 1,551 closed, 761 inserted |
| 12-23 00:31 | Gcore | Live crawl finished (`sweep.log`): 13 closed, 11 inserted |
| 12-23 01:00 | Huawei | Live crawl finished (`huawei.log`): 0 closed, 16 inserted |
| 12-23 01:13 | IBM | Live crawl finished (`ibm-azure-gcp.log`): 24,424 closed, 24,577 inserted |
| 12-23 01:35 | AWS | Live crawl finished (`aws.log`): 283,418 closed, 333,932 inserted |
| 12-23 20:10 | All | Merge fix and crawler fixes 1 to 11 applied (tests pass); live crawler fixes 7–11 in `src/crawler/cloud/base.py` at 20:21 |
| 12-23 20:36 | Oracle | History re-read: backed up 198 rows, 311 captures |
| 12-23 20:36 | Oracle | History re-read: deleted |
| 12-23 22:01 | China Telecom | History re-read: backed up 172 rows, 263 captures |
| 12-23 22:01 | China Telecom | History re-read: deleted |
| 12-23 22:01 | Oracle | History re-read: read, exit 0 |
| 12-23 22:15 | Tencent | Keys renamed (fix 8): 11,587, 100 left unmatched |
| 12-23 22:15 | Tencent | Live crawl finished (`rekey-tencent-cloud.log`): 48 closed, 18 inserted |
| 12-23 22:21 | Volcano | Keys renamed (fix 8): 2,618, 65 left unmatched |
| 12-23 22:21 | Volcano | Live crawl finished (`rekey-volcano-engine.log`): 151 closed, 133 inserted |
| 12-23 22:25 | Alibaba | Keys renamed (fix 8): 3,264, 63 left unmatched |
| 12-23 22:25 | Alibaba | Live crawl finished (`rekey-alibaba-cloud.log`): 62 closed, 58 inserted |
| 12-23 22:27 | Seeweb | Keys renamed (fix 8): 2, 0 left unmatched |
| 12-23 22:27 | Seeweb | Live crawl finished (`rekey-seeweb.log`): 0 closed, 0 inserted |
| 12-23 22:47 | China Telecom | History re-read: read, exit 0 |
| 12-23 22:47 | Volcano | History re-read: backed up 207 rows, 374 captures |
| 12-23 22:47 | Volcano | History re-read: deleted |
| 12-23 23:02 | Huawei | Keys renamed (fix 8): 0, 0 left unmatched |
| 12-23 23:02 | Huawei | Live crawl finished (`rekey-huawei-cloud.log`): 0 closed, 0 inserted |
| 12-23 23:05 | OVH | Keys renamed (fix 8): 16, 10 left unmatched |
| 12-23 23:06 | OVH | Live crawl finished (`rekey-ovh-cloud.log`): 10 closed, 10 inserted |
| 12-23 23:08 | Aruba | Keys renamed (fix 8): 20, 0 left unmatched |
| 12-23 23:08 | Aruba | Live crawl finished (`rekey-aruba-cloud.log`): 11 closed, 11 inserted |
| 12-23 23:08 | Baidu | Keys renamed (fix 8): 3,300, 16 left unmatched |
| 12-23 23:08 | Baidu | Live crawl finished (`rekey-baidu-ai-cloud.log`): 24 closed, 2 inserted |
| 12-23 23:09 | Civo | Keys renamed (fix 8): 0, 195 left unmatched |
| 12-23 23:09 | Civo | Keys renamed (fix 8): 0, 69 left unmatched |
| 12-23 23:09 | Civo | Live crawl finished (`rekey-civo.log`): 412 closed, 93 inserted |
| 12-23 23:28 | Civo | Live crawl finished (`civo-fixed.log`): 2 closed, 370 inserted |
| 12-23 23:30 | Civo | Wrongly closed rows repaired: 287 reopened (same key and fingerprint), 7 repriced, 118 left closed; backups in `output/backups/civo-reopen/` |
| 12-23 23:51 | All | Paused by request (the archive answered busy from 23:29) |
| 12-24 08:24 | All | Resumed by request (`output/recrawl/resume.sh`) |
| 12-24 08:24 | Volcano | History re-read: already backed up and deleted, reading again |
| 12-24 08:28 | Volcano | Archive request dropped, queued for the catch-up: `www.volcengine.com/pricing` |
| 12-24 08:32 | Volcano | Archive request dropped, queued for the catch-up: `www.volcengine.com/docs/508/65935` |
| 12-24 08:34 | All | Restarted after adding the archive index check before each deletion |
| 12-24 08:34 | Volcano | History re-read: already backed up and deleted, reading again |
| 12-24 09:25 | All | Restarted after adding the archive page check before each deletion |
| 12-24 09:25 | Volcano | History re-read: already backed up and deleted, reading again |
| 12-24 10:04 | All | Stopped: the archive refused every page from 08:47; waiter started |
| 12-24 10:25 | All | archive answering: resuming |
| 12-24 10:25 | Volcano | History re-read: already backed up and deleted, reading again |
| 12-24 16:06 | All | paused: stopped by request, restart with 10 s spacing after one hour |
| 12-24 17:27 | All | archive answering: resuming |
| 12-24 17:27 | Volcano | History re-read: already backed up and deleted, reading again |
| 12-24 17:56 | Volcano | Archive request dropped, queued for the catch-up: `https://www.volcengine.com/pricing?product=CLB&tab=2` |
| 12-24 18:02 | All | Catch-up also reads requests dropped after 3 timeouts (job restarted while waiting) |
| 12-24 19:17 | China Telecom | Live crawl finished (`live-others.log`): 0 closed, 0 inserted |
| 12-24 19:17 | DEEP (POST Luxembourg) | Live crawl finished (`live-others.log`): 0 closed, 0 inserted |
| 12-24 19:17 | Exoscale | Broken read: the pricing page moved to static `data-price` cells, 0 API endpoints found; 286 API rows closed, 289 page-text rows stored (backed up) |
| 12-24 19:17 | Exoscale | Live crawl finished (`live-others.log`): 286 closed, 289 inserted |
| 12-24 19:17 | Gigas | Live crawl finished (`live-others.log`): 0 closed, 0 inserted |
| 12-24 19:17 | Oracle | Live crawl finished (`live-hyperscalers.log`): 0 closed, 0 inserted |
| 12-24 19:17 | Proximus NXT | Live crawl finished (`live-others.log`): 0 closed, 0 inserted |
| 12-24 19:17 | STACKIT | Live crawl finished (`live-others.log`): 9 closed, 13 inserted |
| 12-24 19:18 | Yandex | Live crawl finished (`live-others.log`): 757 closed, 754 inserted |
| 12-24 19:19 | Combell | Live crawl finished (`live-europe.log`): 0 closed, 0 inserted |
| 12-24 19:19 | VK Cloud | Live crawl finished (`live-others.log`): 218 closed, 293 inserted |
| 12-24 19:20 | Arsys | Live crawl finished (`live-europe.log`): 0 closed, 0 inserted |
| 12-24 19:20 | Krystal | Live crawl finished (`live-europe.log`): 0 closed, 0 inserted |
| 12-24 19:20 | Scaleway | Live crawl finished (`live-europe.log`): 0 closed, 0 inserted |
| 12-24 19:21 | All | Live price crawls re-run with every fix, in 4 parallel jobs (AWS; Azure, Google, IBM, Oracle; 9 European providers; 8 providers not crawled during the repair) |
| 12-24 19:21 | Selectel | Live crawl finished (`live-europe.log`): 9 closed, 9 inserted |
| 12-24 19:22 | Infomaniak | Live crawl finished (`live-europe.log`): 0 closed, 0 inserted |
| 12-24 19:22 | T-Cloud | Live crawl finished (`live-europe.log`): 0 closed, 0 inserted |
| 12-24 19:23 | Cloud.ru | Live crawl finished (`live-europe.log`): 0 closed, 0 inserted |
| 12-24 19:23 | Google | Live crawl finished (`live-hyperscalers.log`): 2 closed, 35 inserted |
| 12-24 19:30 | Exoscale | Live crawl finished (`exoscale-fixed.log`): 289 closed, 293 inserted |
| 12-24 19:31 | Exoscale | Parser fixed (75 tests); fixed crawl read 18 endpoints. 274 rows reopened (same key and fingerprint), 289 wrong rows deleted, 14 rows start at 19:17, 4 renamed keys stay closed; 300 open rows, 300 keys. Backups: `output/backups/exoscale-reopen/` |
| 12-24 20:06 | Gcore | Live crawl finished (`live-europe.log`): 3 closed, 3 inserted |
| 12-24 20:24 | AWS | Live crawl finished (`live-aws.log`): 29,869 closed, 56,328 inserted |
| 12-24 20:25 | Azure | Live crawl finished (`live-hyperscalers.log`): 0 closed, 486 inserted |
| 12-24 21:26 | IBM | Live crawl finished (`live-hyperscalers.log`): 0 closed, 0 inserted |
| 12-25 00:54 | All | paused: stopped by request until 08:00, then 10-minute bursts every hour |
| 12-25 00:55 | All | Re-read stopped by request; hourly 10-minute bursts from 08:00 (unit `recrawl-bursts`) |
| 12-25 08:00 | Volcano | History re-read: already backed up and deleted, reading again |
| 12-25 09:00 | Volcano | History re-read: already backed up and deleted, reading again |
| 12-25 10:00 | Volcano | History re-read: already backed up and deleted, reading again |
| 12-25 11:00 | Volcano | History re-read: already backed up and deleted, reading again |
<!-- repair:end -->
