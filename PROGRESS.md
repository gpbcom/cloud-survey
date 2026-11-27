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

## 4. Limitations and next steps

1. **Storage class requirement** on items (standard / infrequent / archive): both the Compare and the Optimise modes
   pick an archive class for "object storage" (Data archive −43 % to −96 % against references; "Uploads" at
   $0.0018/GiB-month in Optimise).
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
  `llm/exception.py`, `crawler/factory.py`, `llm/base/base_factory.py`, `tests/storage/repositories/pricing/
  test_price_series_queries.py`).
- Full suite (2026-11-27): the failures left are documents that do not exist in the repository (compounding,
  ecosystems, niches, markets, price sources guide, chronology guide), crawler fixtures and the main-script source list:
  none in the files of this work. Two main-window GUI tests fail only inside the full run (they pass alone).
