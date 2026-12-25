# Can the project validate "Economic analysis of proposed regulations of cloud services in Europe"?

**Paper.** Joshua S. Gans, Mikaël Hervé and Muath Masri, *Economic analysis of proposed regulations of cloud services in
Europe*, European Competition Journal 19(3), 522–568, 2023.
DOI [10.1080/17441056.2023.2228668](https://doi.org/10.1080/17441056.2023.2228668). It is open access (CC BY-NC-ND).

**Short answer: partly.** The project's data can test about half of the paper's empirical claims. It cannot reproduce
the paper's central result, because that result rests on Amazon Web Services' private customer billing data.

The validation script in this folder runs every test that the data allows. It is standalone: it reads the cloud-survey
PostgreSQL database with its own queries and imports none of the project's packages.

```bash
uv run validate-regulation-paper                    # the desktop report
uv run validate-regulation-paper --text             # the same results, as Markdown in the terminal
uv run validate-regulation-paper --export FILE.md   # the same results, written to a file
```

The database address comes from `CRAWLER_DATABASE_URL`, else from the project's `.env`, else the Docker default
(`postgresql://crawler:crawler@localhost:5432/poc_crawler`). The connection is read-only.

## Contents

- [What the paper says](#what-the-paper-says)
- [Before reading the evidence](#before-reading-the-evidence)
- [Claim by claim](#claim-by-claim)
- [A test the paper could not run](#a-test-the-paper-could-not-run)
- [What to collect first](#what-to-collect-first)
- [Literature on both sides](#literature-on-both-sides)
- [How the script tests each claim](#how-the-script-tests-each-claim)

## What the paper says

The paper assesses three measures of the EU Data Act proposal: phasing out the fees for data transfer out ("DTO" or
"egress" fees) when a customer switches provider or uses several clouds, functional equivalence after a switch, and
open interfaces. The same analysis applies to the UK and French proposals. It reaches three conclusions:

1. **No clear market failure.** Concentration is lower than regulators estimate, smaller providers grow as fast as the
   large ones, the services are differentiated, customers use several clouds, and nothing points to market tipping.
2. **A ban on egress fees backfires.** Providers cannot tell a transfer made to switch from an ordinary one, so the ban
   would in practice cover every transfer. A simple model and a simulation on AWS's 2021 EU customer data show that
   the cost would move into other prices. Under that simulation, 79% of customers would pay more, with a median of
   +5.5% and +6.0% for small customers.
3. **Standardisation dampens innovation.** Functional equivalence and open interfaces would push services towards a
   lowest common denominator and invite free riding.

## Before reading the evidence

- **Funding.** The paper states: "This work was supported by Amazon Web Services." The authors have advised Amazon on
  competition matters, including cloud services.
- **Its sources are mostly proprietary.** These include the IDC Public Cloud Services Tracker, Gartner, ITCandor,
  AWS's profit and loss account, and AWS's revenue and usage data per customer. Only Flexera's survey and the
  Commission's 2018 switching study are public.
- **It was written before any regulation took effect.** The hyperscalers waived egress fees for customers who leave
  between January and March 2024. The Data Act has applied since 12 September 2025, and switching charges are banned
  from 12 January 2027. The paper's predictions can now be compared with what happened.

## Claim by claim

| # | Claim of the paper | What the project holds | Verdict | What is missing, and where to find it |
|---|---|---|---|---|
| 1 | **Concentration is lower than regulators say.** IDC gives the top two (Microsoft 19%, AWS 13%) 32% of EU public cloud in H1 2022. | Synergy shares for Europe: the big three at 66% to 72% from 2020 to 2024, and the share of European providers from 2017 to 2023. | **Contradicted** for infrastructure and platform services. The difference comes from definitions: IDC counts SaaS. | EU shares per provider and year: IDC or Gartner (paid). Free sources: the UK CMA's final decision on cloud services (2025, appendices with UK shares) and the Dutch ACM study (2022). |
| 2 | **Shares are not persistent.** Gartner: AWS's IaaS share fell from 51.8% in 2017 to 38.9% in 2021. | Synergy worldwide shares by quarter, 2012–2026. | **Partly supported.** AWS loses share, but much more slowly than Gartner shows, and Microsoft gains what AWS loses. | — |
| 3 | **Smaller providers grow fast in the EU.** Providers outside the big three went from $7.4bn to $23bn (IDC, H1 2017 to H1 2022). | Nothing per provider for the EU. | **Not testable.** | Revenue of the European providers: annual reports in ESEF format at [filings.xbrl.org](https://filings.xbrl.org) (free: OVHcloud, IONOS, Deutsche Telekom…). The share of European providers, which Synergy publishes, falls from 2017 to 2023. |
| 4 | **Size does not limit growth.** The top ten grow 30% to 40% a year with no significant correlation to size (IDC, EU). | Cloud revenue of the hyperscalers by quarter, worldwide, 2019–2026. | **Partly supported**, worldwide only, on a handful of providers. | Segment revenue: SEC EDGAR (the project already has the crawler, but holds no recent data) and the ESEF filings. |
| 5 | **Services are differentiated.** AWS, Microsoft, Google, IBM and Oracle each offer more than 200 products. | The catalogues of 32 providers. | **Partly supported.** True for AWS, Azure and Google, not for IBM and Oracle as their catalogues count them. | — |
| 6 | **Innovation is constant.** | Dated product launches per provider and quarter. | **Supported.** Every provider launches products every year. The script also compares launches before and after the Data Act. | — |
| 7 | **Customers multi-home.** Gartner 81%, Flexera 87%. | None. | **Not testable.** | Flexera State of the Cloud report (flexera.com, free with registration), Eurostat survey `isoc_cicce_use`, the CMA's customer research, HashiCorp's State of Cloud Strategy survey. |
| 8 | **Egress prices follow costs.** AWS's unit price −44% and unit cost −48% from 2019 to 2022, so 106% of cost savings passed on. | The egress price histories of AWS (2010–2026) and Google Cloud (Wayback captures, 2016–2026). | **Not confirmed.** The list cost of 1 TB a month fell a median 4.8% from 2019 to 2022 at the two providers priced in both years: −9.7% at AWS, unchanged at Google. AWS's first paid tier in eu-west-1 has stayed at $0.09/GB since 2015, and its only change, the free allowance rising from 1 GB to 100 GB (December 2021), is the −10%. The −44% is a realised price that includes discounts and volume mix. | Costs: TeleGeography IP transit prices (paid), the CMA's egress analysis, Cloudflare's published estimates of egress markups. AWS's realised prices are not public. |
| 9 | **Egress is too small to deter switching.** Moving all data out costs under 0.4% of a year's bill (EC switching study, 2018). | The 29 use cases of the database, priced by the script from the stored prices, with their stored volumes. | **Partly supported at list prices.** A one-time export of all stored data costs a median 1.56% of a year's bill (29 use cases, 8 providers with an egress price): above the paper's 0.4%, but under the 2% the script still counts as small. It is above 0.4% in 20 of them. Storage-heavy use cases pay most: up to 206% of a year's bill for a records archive at AWS. AWS, Google and Azure now waive the fee for a customer leaving altogether. | The 2018 study itself: [Switching of Cloud Services Providers](https://data.europa.eu/doi/10.2759/457551). |
| 10 | **Switching saves far more than egress costs.** Savings of 7% to 222% between the five providers at list prices. | The same use cases, every provider with prices. | **Supported.** The dearest and the cheapest provider of a use case differ by a median 125% (2% to 791%, 12 use cases), and moving to the cheapest repays a full export within a year in 18 of 23 moves. | — |
| 11 | **A ban would raise most bills.** 79% of AWS's EU customers would pay more. | None. | **Not testable.** It needs billing data per customer. | Only AWS holds it. Proxies: the Vantage Cloud Cost Report (vantage.sh, data transfer's share of spend, free, quarterly) and the CMA's analysis of provider data. |
| 12 | **A ban moves egress costs into storage prices** (the model's prediction). | Standard object storage prices around the 2024 exit waivers and the Data Act. | **Not confirmed so far.** Unchanged at the three providers priced since December 2023: AWS $0.023, Azure $0.0196, Alibaba $0.017 per GB-month. | Keep crawling. The full ban starts on 12 January 2027. |
| 13 | **Standardisation dampens innovation.** | — | **Not testable.** The paper argues it from the literature (David & Steinmueller 1994, Blind et al. 2017, Foucart & Li 2021). | Launch counts before and after the Data Act's interoperability obligations apply (claim 6) are the closest proxy. |

The verdicts above are the ones the data gave on 2026-12-23, after the price fixes of that night (licence, fee and
add-on line items are no longer read as prices, and Google's archived egress prices are read). The script recomputes
them from the live database, so they follow the data.

## A test the paper could not run

The paper's model predicts that once egress fees are banned, providers recover the cost through storage prices.
Regulation now offers a natural experiment:

| Date | Event |
|---|---|
| 2021-12-01 | AWS raises its free egress allowance from 1 GB to 100 GB a month. |
| 2024-01-11 | Google Cloud waives egress fees for customers who leave. |
| 2024-03-05 | AWS does the same. |
| 2024-03-13 | Microsoft Azure does the same. |
| 2025-09-12 | The Data Act applies. Switching charges are capped at cost. |
| 2027-01-12 | Switching charges are banned. |

So far, S3 Standard in eu-west-1 has not moved ($0.023/GB-month since 2017), and neither has the first paid egress tier
($0.09/GB). This does not refute the paper yet. The waivers are narrow (on request, for a full exit), and the case the
paper models, where every egress fee is banned, has not happened. The test becomes decisive after January 2027. It
should then extend to every provider, with non-EU regions as a control group.

## What to collect first

1. **Recent financials.** Extend the EDGAR crawler past 2000 (`company_financials` stops there) and add the European
   ESEF filings. Both are free. They would make claims 3 and 4 testable for Europe.
2. **Multi-cloud and switching.** Collect Flexera, Eurostat `isoc_cicce_use` and the CMA's published survey results
   (claim 7).
3. **Longer price series beyond AWS.** Most providers' prices have been crawled only since late 2026. Their history
   comes from archived pages, some too noisy to use (Scaleway, OVHcloud and T-Cloud storage were left out of
   `offers.yaml` for that reason). Cleaning them would add providers to claims 8 and 12.
4. **Price coverage of the use cases.** Several use cases still miss prices at some providers (GPU nodes, managed Kafka,
   block volumes), which narrows claims 9 and 10.

## Literature on both sides

- Agreeing with the paper:
  - Bania & Géradin, *The regulation of cloud computing: why the European Union failed to get it right*, Information &
    Communications Technology Law, 2023.
  - Ennis & Evans, *Cloud Portability and Interoperability under the EU Data Act: Dynamism versus Equivalence*, SSRN,
    2023. This is a preprint, not peer-reviewed.
- Disagreeing:
  - Tyagi, *Cloud sovereignty and contestability: what role for the EU Digital Markets Act and the Data Act?*, Computer
    Law & Security Review, 2026.
  - The UK CMA's cloud services market investigation (final decision, 2025) found that egress fees and software
    licensing harm competition.
- Related: Bauer & Lamprecht (ECIPE, 2023) estimate the GDP cost of the EUCS sovereignty requirements.

## How the script tests each claim

The claims, the paper's figures and the sources to collect are in [`conf/claims.yaml`](conf/claims.yaml). Each testable
claim has one check:

| Check | Reads | Verdict rule |
|---|---|---|
| Concentration | Synergy shares, Europe | Contradicted if the big three hold a majority |
| Share trend | Synergy shares, worldwide | Supported if AWS lost at least half the share the paper reports over the same years, partly if it lost less |
| Growth vs size | Cloud revenue per quarter | Partly supported if the rank correlation between 2019 size and growth is negative (worldwide only) |
| Breadth | Catalogue products per provider | Supported if all five exceed 200, partly if some do |
| Innovation | Dated launches per provider | Supported if at least 90% of the provider-years have launches |
| Egress price | Internet egress tiers of every provider in `offers.yaml` | Supported if the median list cost of 1 TB a month, across the providers priced in both 2019 and 2022, fell at least 80% as much as the paper says |
| Storage shift | Standard object storage of every provider in `offers.yaml` | Supported if the median storage price rose at least 5% after the first waiver, contradicted if it fell as much |
| Egress share | Use cases priced from `service_prices`, every provider with prices; egress from `offers.yaml` | Supported if the median one-time export costs at most 0.4% of a year's bill, partly up to 2% |
| Switching savings | Use cases priced from `service_prices`, every provider with prices; egress from `offers.yaml` | Supported if at least 75% of the moves from a dearer provider to the cheapest repay the export within a year, partly from 50% |

The breadth verdict covers the five providers the paper names; the chart shows every provider counted. Innovation
counts each provider from its first dated launch, and draws the six most active, with the others summed.

No check names a provider. The price checks read the rows that [`conf/offers.yaml`](conf/offers.yaml) selects for each
provider: its internet egress and its standard object storage. To add a provider, add an entry there. Prices are
converted to US dollars at the latest exchange rate, so a series moves with the price list, not with the currency.

The cost checks price the 29 use cases (`usage_profiles`) themselves, item by item. Each item takes the cheapest
current price row of its concept that fits it (unit, pricing model, term, minimum vCPU and memory, operating system),
in any region, tiers included. Storage and egress items take the provider's offer from `offers.yaml`, since few of
those rows are linked to a concept. An item without a price falls back to its stored fallbacks; an optional item
counts as free; otherwise the provider is left out of that use case. This is simpler than the explorer's cost
simulator (no commitment discounts, no regional pairing between items), so a bill here is a list-price floor.

### Files

| Path | What it holds |
|---|---|
| `main.py` | The command: the window by default, `--text` or `--export FILE` for Markdown |
| `conf/claims.yaml` | The paper's claims, its figures, the dated events and the verdict thresholds |
| `conf/offers.yaml` | The egress and storage price rows read at each provider |
| `conf/providers.yaml` | Each provider's display name and chart colour |
| `db/` | The read-only connection, the database settings and the readers |
| `queries/` | The SQL, one query per file, loaded with aiosql |
| `study/` | Loads the three files, runs the checks, writes the Markdown |
| `checks/` | One check per kind of claim: market, catalogue, prices, costs |
| `models/` | The claims, the offers, the rows read and the results |
| `gui/` | The report window |
