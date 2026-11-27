# Is the cost simulator credible?

The Prices card's **Compare** mode costs a use case (a usage profile) at each provider and region
([price-history.md](price-history.md)). This document checks those simulated costs against **independent reference
costs** collected from credible public sources, for every use case the explorer ships.

The generated blocks are written by `uv run render-credibility-doc` (add `--import <file>` to load a collected JSON
file of references into the database first). The references live in the `cost_references` table only.

## Method

1. **References.** For each of the 26 shipped use cases (`src/conf/prices/usage-profiles.yaml`), the monthly on-demand
   cost was **recomputed by hand from the providers' official public price lists** at 9 provider/region pairs: AWS
   eu-west-3 and us-east-1, Microsoft Azure francecentral and eastus, Google Cloud europe-west9 and us-east1, Scaleway
   fr-par, OVHcloud Gravelines and Exoscale de-fra-1 (234 references, prices read on 2026-11-27). Each item records its
   SKU, unit price, quantity and source URL. **Published third-party estimates** (159) were collected as item-level
   cross-checks: none prices a whole use case, so they are not graded below.
2. **Simulation.** Each use case is simulated once by the explorer (`SimulatorCredibility`, the same code as the
   Compare mode): at the providers of its references, each provider's regions picked as those of the references, a
   line per region, absolute US dollars a month, the usage assumptions in force, strict costs (a provider missing an
   item's price has no cost). A provider pricing every region alike (`global`) is read at its global prices.
3. **Verdict.** deviation = simulated ÷ reference − 1. **Agrees**: within ±10 %. **Near**: within ±25 %. **Diverges**:
   further. **Not simulated**: the explorer prices no cost (an item without stored price at the provider, see the
   note).
4. **Comparability** of the reference (exact, close, loose) is kept beside each check: a divergence on a *loose*
   reference (an item the provider does not offer, a GPU priced on another shape) says little about the simulator.

## Summary

<!-- pricing:credibility-summary:start -->
*Checked on 2026-11-27.*

| Measure | Value |
|---|---|
| Reference costs checked (use case × provider × region) | 234 |
| Simulated by the explorer | 39 (17%) |
| Within 10 % of the reference | 26% of those simulated |
| Within 25 % (10 to 25 %) | 18% of those simulated |
| Median absolute deviation | 30.9% |
<!-- pricing:credibility-summary:end -->

## Per provider and region

<!-- pricing:credibility-providers:start -->
| Provider | Region | Checked | Simulated | Agrees | Near | Diverges | Median deviation |
|---|---|---|---|---|---|---|---|
| amazon-web-services | eu-west-3 | 26 | 9 | 2 | 2 | 5 | -27.4 % |
| amazon-web-services | us-east-1 | 26 | 9 | 2 | 2 | 5 | -30.9 % |
| exoscale | de-fra-1 | 26 | 4 | 2 | 1 | 1 | -0.4 % |
| google-cloud-platform | europe-west9 | 26 | 1 | 0 | 0 | 1 | -89.1 % |
| google-cloud-platform | us-east1 | 26 | 1 | 0 | 0 | 1 | -94.0 % |
| microsoft-azure | eastus | 26 | 2 | 0 | 0 | 2 | -80.7 % |
| microsoft-azure | francecentral | 26 | 2 | 0 | 0 | 2 | -73.2 % |
| ovh-cloud | gra | 26 | 6 | 1 | 2 | 3 | -20.4 % |
| scaleway | fr-par | 26 | 5 | 3 | 0 | 2 | +0.2 % |
<!-- pricing:credibility-providers:end -->

## Reading the results

Run of 2026-11-27, Compare mode (per-item cheapest offer through the correspondences).

1. **Where the explorer simulates a use case made of machines, it is exact.** Compute fleet agrees to the cent at AWS
   (both regions), Exoscale and Scaleway; Startup MVP SaaS within 2 % at AWS and 0 % at Exoscale; Startup AI inference
   API within 2 % at Scaleway and OVHcloud. The explorer and the hand recomputation pick the same machines from the same
   official prices.
2. **Coverage is the first weakness: 39 of the 234 references are simulated (17 %).** A use case is simulated only
   when every item has a price through the service correspondences. Most items of the larger use cases (data volumes,
   CDN delivery, Windows and database hosts, GPU nodes) have no product of their concept at the provider, and Azure's
   prices carry no machine size (vCPU, memory), so no machine minimum can be met there. The **Optimise** mode matches
   offers by capability as well (taxonomy categories, price families) and closes part of this gap; enriching the Azure
   and Google Cloud machine sizes is the next data step.
3. **Storage-heavy use cases come out far too cheap (−43 % to −96 %).** Data archive, SME backup and archive and Public
   sector records archive price "object storage" at the cheapest storage class of the concept, an archive tier, where
   the references price standard storage (or the archive class only where the use case says so). The items need a
   storage-class requirement (standard, infrequent, archive) before these figures can be trusted.
4. **OVHcloud comes out 20 % to 47 % cheaper** (Compute fleet, Small web application, Startup MVP SaaS). Most likely
   the explorer picks OVHcloud's VPS range, cheaper than the Public Cloud instances the references price; to confirm on
   the items' offers (Optimise mode, the OVHcloud tab).
5. **Managed Kubernetes diverges both ways** (AWS −18 %, Scaleway +54 %, OVHcloud +30 %). The references price the
   paid control-plane tier at AWS and the free one at Scaleway: a likely cause is the control plane picked differently
   (a free tier at one provider, a dedicated one at another); to confirm item by item.
6. **Small web application at AWS is 22 % below its reference**, most likely the load balancer (the reference prices an
   Application Load Balancer hour, the explorer the cheapest load-balancer price of the concept); to confirm.

**Verdict:** the price data and the costing arithmetic are credible (exact on like-for-like machines); the use-case
results are not yet, because of the coverage of the correspondences and the storage classes. Until both are fixed,
read a use-case comparison with its provider tabs open (the offer of each item) and prefer the Optimise mode.

## Every check

<!-- pricing:credibility-checks:start -->
| Use case | Provider | Region | Reference ($/month) | Simulated ($/month) | Deviation | Verdict | Comparability | Note |
|---|---|---|---|---|---|---|---|---|
| Compute fleet | amazon-web-services | eu-west-3 | 548.96 | 548.96 | +0.0 % | ✅ agrees | exact |  |
| Compute fleet | amazon-web-services | us-east-1 | 490.56 | 490.56 | +0.0 % | ✅ agrees | exact |  |
| Compute fleet | exoscale | de-fra-1 | 746.51 | 748.15 | +0.2 % | ✅ agrees | exact | the provider's global prices |
| Compute fleet | google-cloud-platform | europe-west9 | 567.44 | - | - | ⬜ not simulated | exact |  |
| Compute fleet | google-cloud-platform | us-east1 | 489.18 | - | - | ⬜ not simulated | exact |  |
| Compute fleet | microsoft-azure | eastus | 490.56 | - | - | ⬜ not simulated | exact |  |
| Compute fleet | microsoft-azure | francecentral | 548.96 | - | - | ⬜ not simulated | exact |  |
| Compute fleet | ovh-cloud | gra | 297.55 | 157.03 | -47.2 % | ❌ diverges | exact | the provider's global prices |
| Compute fleet | scaleway | fr-par | 275.95 | 276.56 | +0.2 % | ✅ agrees | exact |  |
| Data archive | amazon-web-services | eu-west-3 | 245.76 | 18.43 | -92.5 % | ❌ diverges | exact |  |
| Data archive | amazon-web-services | us-east-1 | 235.52 | 10.14 | -95.7 % | ❌ diverges | exact |  |
| Data archive | exoscale | de-fra-1 | 225.24 | 51.39 | -77.2 % | ❌ diverges | exact | the provider's global prices |
| Data archive | google-cloud-platform | europe-west9 | 235.52 | 25.59 | -89.1 % | ❌ diverges | exact |  |
| Data archive | google-cloud-platform | us-east1 | 204.80 | 12.28 | -94.0 % | ❌ diverges | exact |  |
| Data archive | microsoft-azure | eastus | 212.99 | 36.86 | -82.7 % | ❌ diverges | exact |  |
| Data archive | microsoft-azure | francecentral | 196.61 | 46.08 | -76.6 % | ❌ diverges | exact |  |
| Data archive | ovh-cloud | gra | 79.61 | 44.98 | -43.5 % | ❌ diverges | exact | the provider's global prices |
| Data archive | scaleway | fr-par | 180.19 | 90.29 | -49.9 % | ❌ diverges | exact |  |
| Database host | amazon-web-services | eu-west-3 | 390.96 | - | - | ⬜ not simulated | exact | amazon-web-services: no price for Data volume in any region chosen. |
| Database host | amazon-web-services | us-east-1 | 334.34 | - | - | ⬜ not simulated | exact | amazon-web-services: no price for Data volume in any region chosen. |
| Database host | exoscale | de-fra-1 | 503.91 | - | - | ⬜ not simulated | exact | exoscale: no price for Data volume in any region chosen. |
| Database host | google-cloud-platform | europe-west9 | 364.19 | - | - | ⬜ not simulated | exact |  |
| Database host | google-cloud-platform | us-east1 | 313.97 | - | - | ⬜ not simulated | exact |  |
| Database host | microsoft-azure | eastus | 306.87 | - | - | ⬜ not simulated | exact |  |
| Database host | microsoft-azure | francecentral | 355.88 | - | - | ⬜ not simulated | exact |  |
| Database host | ovh-cloud | gra | 259.39 | - | - | ⬜ not simulated | exact | ovh-cloud: no price for Data volume in any region chosen. |
| Database host | scaleway | fr-par | 272.43 | - | - | ⬜ not simulated | exact | scaleway: no price for Data volume in any region chosen. |
| Enterprise HPC burst | amazon-web-services | eu-west-3 | 25,267.20 | 17,384.45 | -31.2 % | ❌ diverges | exact |  |
| Enterprise HPC burst | amazon-web-services | us-east-1 | 22,105.60 | 14,846.98 | -32.8 % | ❌ diverges | exact |  |
| Enterprise HPC burst | exoscale | de-fra-1 | 25,669.92 | - | - | ⬜ not simulated | loose | exoscale: no price for Shared file system in any region chosen. |
| Enterprise HPC burst | google-cloud-platform | europe-west9 | 19,788.54 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Compute nodes in any region chosen. |
| Enterprise HPC burst | google-cloud-platform | us-east1 | 17,167.00 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Compute nodes in any region chosen. |
| Enterprise HPC burst | microsoft-azure | eastus | 17,817.76 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Compute nodes in any region chosen. |
| Enterprise HPC burst | microsoft-azure | francecentral | 20,331.52 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Compute nodes in any region chosen. |
| Enterprise HPC burst | ovh-cloud | gra | 14,344.54 | - | - | ⬜ not simulated | exact | ovh-cloud: no price for Shared file system in any region chosen. |
| Enterprise HPC burst | scaleway | fr-par | 14,700.42 | - | - | ⬜ not simulated | exact | scaleway: no price for Shared file system in any region chosen. |
| Enterprise ML training on GPUs | amazon-web-services | eu-west-3 | 42,022.82 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Training nodes, Scratch volumes in any region chosen. |
| Enterprise ML training on GPUs | amazon-web-services | us-east-1 | 36,136.52 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Training nodes, Scratch volumes in any region chosen. |
| Enterprise ML training on GPUs | exoscale | de-fra-1 | 59,681.41 | - | - | ⬜ not simulated | loose | exoscale: no price for Shared file system, Scratch volumes in any region chosen. |
| Enterprise ML training on GPUs | google-cloud-platform | europe-west9 | 616,109.21 | - | - | ⬜ not simulated | loose | google-cloud-platform: no price for Training nodes, Scratch volumes, Orchestration servers in any region chosen. |
| Enterprise ML training on GPUs | google-cloud-platform | us-east1 | 44,913.97 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Training nodes, Scratch volumes, Orchestration servers in any region chosen. |
| Enterprise ML training on GPUs | microsoft-azure | eastus | 32,841.50 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Training nodes, Scratch volumes, Orchestration servers in any region chosen. |
| Enterprise ML training on GPUs | microsoft-azure | francecentral | 38,203.50 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Training nodes, Scratch volumes, Orchestration servers in any region chosen. |
| Enterprise ML training on GPUs | ovh-cloud | gra | 30,928.61 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Shared file system, Scratch volumes in any region chosen. |
| Enterprise ML training on GPUs | scaleway | fr-par | 51,634.14 | - | - | ⬜ not simulated | close | scaleway: no price for Shared file system, Scratch volumes in any region chosen. |
| Enterprise data lake | amazon-web-services | eu-west-3 | 32,601.20 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Ingestion brokers in any region chosen. |
| Enterprise data lake | amazon-web-services | us-east-1 | 28,430.81 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Ingestion brokers in any region chosen. |
| Enterprise data lake | exoscale | de-fra-1 | 50,272.40 | - | - | ⬜ not simulated | close | exoscale: no price for Cold archive, Ingestion brokers, Warehouse nodes in any region chosen. |
| Enterprise data lake | google-cloud-platform | europe-west9 | 38,336.77 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Cold archive, Processing nodes, Ingestion brokers in any region chosen. |
| Enterprise data lake | google-cloud-platform | us-east1 | 31,050.57 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Cold archive, Processing nodes, Ingestion brokers in any region chosen. |
| Enterprise data lake | microsoft-azure | eastus | 28,748.38 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Processing nodes, Ingestion brokers in any region chosen. |
| Enterprise data lake | microsoft-azure | francecentral | 30,933.79 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Processing nodes, Ingestion brokers in any region chosen. |
| Enterprise data lake | ovh-cloud | gra | 20,502.83 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Cold archive, Warehouse nodes in any region chosen. |
| Enterprise data lake | scaleway | fr-par | 24,617.44 | - | - | ⬜ not simulated | loose | scaleway: no price for Ingestion brokers, Warehouse nodes in any region chosen. |
| Enterprise datacenter lift-and-shift | amazon-web-services | eu-west-3 | 16,532.69 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Server volumes in any region chosen. |
| Enterprise datacenter lift-and-shift | amazon-web-services | us-east-1 | 14,859.72 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Server volumes in any region chosen. |
| Enterprise datacenter lift-and-shift | exoscale | de-fra-1 | 15,625.82 | - | - | ⬜ not simulated | loose | exoscale: no price for Server volumes, Backups, Load balancers, Redundant VPN tunnels in any region chosen. |
| Enterprise datacenter lift-and-shift | google-cloud-platform | europe-west9 | 18,837.54 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Linux servers, Windows servers, Database hosts, Server volumes, Backups in any region chosen. |
| Enterprise datacenter lift-and-shift | google-cloud-platform | us-east1 | 16,619.28 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Linux servers, Windows servers, Database hosts, Server volumes, Backups in any region chosen. |
| Enterprise datacenter lift-and-shift | microsoft-azure | eastus | 12,031.50 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Linux servers, Windows servers, Database hosts, Server volumes, Load balancers in any region chosen. |
| Enterprise datacenter lift-and-shift | microsoft-azure | francecentral | 13,608.40 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Linux servers, Windows servers, Database hosts, Server volumes, Load balancers in any region chosen. |
| Enterprise datacenter lift-and-shift | ovh-cloud | gra | 12,639.59 | - | - | ⬜ not simulated | loose | ovh-cloud: no price for Server volumes, Backups, Redundant VPN tunnels in any region chosen. |
| Enterprise datacenter lift-and-shift | scaleway | fr-par | 13,366.33 | - | - | ⬜ not simulated | loose | scaleway: no price for Server volumes, Backups in any region chosen. |
| Enterprise global web platform | amazon-web-services | eu-west-3 | 42,245.32 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Caches, Internet egress through the CDN in any region chosen. |
| Enterprise global web platform | amazon-web-services | us-east-1 | 40,214.34 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Caches, Internet egress through the CDN in any region chosen. |
| Enterprise global web platform | exoscale | de-fra-1 | 51,106.46 | - | - | ⬜ not simulated | close | exoscale: no price for Regional load balancers, Caches, DNS queries in any region chosen. |
| Enterprise global web platform | google-cloud-platform | europe-west9 | 36,700.56 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Worker nodes, Databases, Caches in any region chosen. |
| Enterprise global web platform | google-cloud-platform | us-east1 | 34,368.04 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Worker nodes, Databases, Caches in any region chosen. |
| Enterprise global web platform | microsoft-azure | eastus | 30,049.16 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Worker nodes, Regional load balancers, Databases, Caches in any region chosen. |
| Enterprise global web platform | microsoft-azure | francecentral | 32,170.58 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Worker nodes, Regional load balancers, Databases, Caches in any region chosen. |
| Enterprise global web platform | ovh-cloud | gra | 21,227.82 | - | - | ⬜ not simulated | loose | ovh-cloud: no price for Caches, Internet egress through the CDN, DNS queries in any region chosen. |
| Enterprise global web platform | scaleway | fr-par | 18,072.21 | - | - | ⬜ not simulated | close | scaleway: no price for Databases, Caches, Internet egress through the CDN, DNS queries in any region chosen. |
| Kubernetes cluster | amazon-web-services | eu-west-3 | 402.38 | 329.43 | -18.1 % | 🟡 near | exact |  |
| Kubernetes cluster | amazon-web-services | us-east-1 | 367.34 | 294.37 | -19.9 % | 🟡 near | exact |  |
| Kubernetes cluster | exoscale | de-fra-1 | 447.93 | 380.76 | -15.0 % | 🟡 near | exact | the provider's global prices |
| Kubernetes cluster | google-cloud-platform | europe-west9 | 413.47 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Worker nodes in any region chosen. |
| Kubernetes cluster | google-cloud-platform | us-east1 | 366.51 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Worker nodes in any region chosen. |
| Kubernetes cluster | microsoft-azure | eastus | 366.46 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Worker nodes in any region chosen. |
| Kubernetes cluster | microsoft-azure | francecentral | 401.50 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Worker nodes in any region chosen. |
| Kubernetes cluster | ovh-cloud | gra | 245.48 | 318.16 | +29.6 % | ❌ diverges | exact | the provider's global prices |
| Kubernetes cluster | scaleway | fr-par | 165.33 | 253.87 | +53.6 % | ❌ diverges | exact |  |
| Mid-market ERP on Windows and SQL Server | amazon-web-services | eu-west-3 | 6,631.67 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Application volumes in any region chosen. |
| Mid-market ERP on Windows and SQL Server | amazon-web-services | us-east-1 | 6,227.31 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Application volumes in any region chosen. |
| Mid-market ERP on Windows and SQL Server | exoscale | de-fra-1 | 1,522.68 | - | - | ⬜ not simulated | loose | exoscale: no price for Database primary and replica, Application volumes, Backups, Load balancer, Site VPN in any region chosen. |
| Mid-market ERP on Windows and SQL Server | google-cloud-platform | europe-west9 | 5,840.12 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Application servers, Database primary and replica, Application volumes, Backups in any region chosen. |
| Mid-market ERP on Windows and SQL Server | google-cloud-platform | us-east1 | 5,389.20 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Application servers, Database primary and replica, Application volumes, Backups in any region chosen. |
| Mid-market ERP on Windows and SQL Server | microsoft-azure | eastus | 5,367.98 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Application servers, Database primary and replica, Application volumes, Load balancer in any region chosen. |
| Mid-market ERP on Windows and SQL Server | microsoft-azure | francecentral | 6,249.94 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Application servers, Database primary and replica, Application volumes, Load balancer in any region chosen. |
| Mid-market ERP on Windows and SQL Server | ovh-cloud | gra | 1,818.07 | - | - | ⬜ not simulated | loose | ovh-cloud: no price for Database primary and replica, Application volumes, Backups, Site VPN in any region chosen. |
| Mid-market ERP on Windows and SQL Server | scaleway | fr-par | 2,610.14 | - | - | ⬜ not simulated | loose | scaleway: no price for Database primary and replica, Application volumes, Backups in any region chosen. |
| Mid-market analytics warehouse | amazon-web-services | eu-west-3 | 1,144.24 | 830.78 | -27.4 % | ❌ diverges | close |  |
| Mid-market analytics warehouse | amazon-web-services | us-east-1 | 985.08 | 680.86 | -30.9 % | ❌ diverges | close |  |
| Mid-market analytics warehouse | exoscale | de-fra-1 | 1,471.04 | - | - | ⬜ not simulated | close | exoscale: no price for Warehouse nodes in any region chosen. |
| Mid-market analytics warehouse | google-cloud-platform | europe-west9 | 4,492.98 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for ETL servers, Staging database in any region chosen. |
| Mid-market analytics warehouse | google-cloud-platform | us-east1 | 3,522.83 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for ETL servers, Staging database in any region chosen. |
| Mid-market analytics warehouse | microsoft-azure | eastus | 2,811.79 | - | - | ⬜ not simulated | close | microsoft-azure: no price for ETL servers, Staging database in any region chosen. |
| Mid-market analytics warehouse | microsoft-azure | francecentral | 2,842.13 | - | - | ⬜ not simulated | close | microsoft-azure: no price for ETL servers, Staging database in any region chosen. |
| Mid-market analytics warehouse | ovh-cloud | gra | 952.02 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Warehouse nodes in any region chosen. |
| Mid-market analytics warehouse | scaleway | fr-par | 641.23 | - | - | ⬜ not simulated | close | scaleway: no price for Warehouse nodes, Staging database in any region chosen. |
| Mid-market disaster recovery site | amazon-web-services | eu-west-3 | 2,129.16 | - | - | ⬜ not simulated | exact | amazon-web-services: no price for Replicated volumes in any region chosen. |
| Mid-market disaster recovery site | amazon-web-services | us-east-1 | 1,907.53 | - | - | ⬜ not simulated | exact | amazon-web-services: no price for Replicated volumes in any region chosen. |
| Mid-market disaster recovery site | exoscale | de-fra-1 | 2,615.25 | - | - | ⬜ not simulated | loose | exoscale: no price for Replicated volumes, Replication VPN in any region chosen. |
| Mid-market disaster recovery site | google-cloud-platform | europe-west9 | 2,390.02 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Standby servers, Database replica, Replicated volumes in any region chosen. |
| Mid-market disaster recovery site | google-cloud-platform | us-east1 | 2,063.81 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Standby servers, Database replica, Replicated volumes in any region chosen. |
| Mid-market disaster recovery site | microsoft-azure | eastus | 1,810.10 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Standby servers, Database replica, Replicated volumes in any region chosen. |
| Mid-market disaster recovery site | microsoft-azure | francecentral | 1,924.22 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Standby servers, Database replica, Replicated volumes in any region chosen. |
| Mid-market disaster recovery site | ovh-cloud | gra | 1,774.99 | - | - | ⬜ not simulated | loose | ovh-cloud: no price for Replicated volumes, Replication VPN in any region chosen. |
| Mid-market disaster recovery site | scaleway | fr-par | 1,862.68 | - | - | ⬜ not simulated | exact | scaleway: no price for Database replica, Replicated volumes in any region chosen. |
| Public sector records archive | amazon-web-services | eu-west-3 | 1,266.91 | 609.50 | -51.9 % | ❌ diverges | close |  |
| Public sector records archive | amazon-web-services | us-east-1 | 1,048.38 | 413.40 | -60.6 % | ❌ diverges | close |  |
| Public sector records archive | exoscale | de-fra-1 | 1,400.00 | - | - | ⬜ not simulated | loose | exoscale: no price for Records archive, Backups in any region chosen. |
| Public sector records archive | google-cloud-platform | europe-west9 | 1,393.49 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Records archive, Backups, Consultation portal in any region chosen. |
| Public sector records archive | google-cloud-platform | us-east1 | 1,009.20 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Records archive, Backups, Consultation portal in any region chosen. |
| Public sector records archive | microsoft-azure | eastus | 743.23 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Consultation portal in any region chosen. |
| Public sector records archive | microsoft-azure | francecentral | 961.76 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Consultation portal in any region chosen. |
| Public sector records archive | ovh-cloud | gra | 635.47 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Records archive, Backups in any region chosen. |
| Public sector records archive | scaleway | fr-par | 787.40 | - | - | ⬜ not simulated | loose | scaleway: no price for Backups in any region chosen. |
| Public sector sovereign hosting | amazon-web-services | eu-west-3 | 4,326.57 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Volumes in any region chosen. |
| Public sector sovereign hosting | amazon-web-services | us-east-1 | 3,942.65 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Volumes in any region chosen. |
| Public sector sovereign hosting | exoscale | de-fra-1 | 4,404.56 | - | - | ⬜ not simulated | loose | exoscale: no price for Load balancers, Volumes, Backups in any region chosen. |
| Public sector sovereign hosting | google-cloud-platform | europe-west9 | 4,545.39 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Application servers, Database primary and standby, Volumes, Backups in any region chosen. |
| Public sector sovereign hosting | google-cloud-platform | us-east1 | 3,936.16 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Application servers, Database primary and standby, Volumes, Backups in any region chosen. |
| Public sector sovereign hosting | microsoft-azure | eastus | 3,346.31 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Application servers, Load balancers, Database primary and standby, Volumes in any region chosen. |
| Public sector sovereign hosting | microsoft-azure | francecentral | 3,700.24 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Application servers, Load balancers, Database primary and standby, Volumes in any region chosen. |
| Public sector sovereign hosting | ovh-cloud | gra | 3,142.61 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Volumes, Backups in any region chosen. |
| Public sector sovereign hosting | scaleway | fr-par | 2,199.27 | - | - | ⬜ not simulated | loose | scaleway: no price for Database primary and standby, Volumes, Backups in any region chosen. |
| SME backup and archive | amazon-web-services | eu-west-3 | 357.37 | 96.87 | -72.9 % | ❌ diverges | close |  |
| SME backup and archive | amazon-web-services | us-east-1 | 323.38 | 73.50 | -77.3 % | ❌ diverges | close |  |
| SME backup and archive | exoscale | de-fra-1 | 147.60 | - | - | ⬜ not simulated | loose | exoscale: no price for Backups, Long-term archive in any region chosen. |
| SME backup and archive | google-cloud-platform | europe-west9 | 364.54 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Backups, Long-term archive in any region chosen. |
| SME backup and archive | google-cloud-platform | us-east1 | 295.94 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Backups, Long-term archive in any region chosen. |
| SME backup and archive | microsoft-azure | eastus | 177.57 | 34.30 | -80.7 % | ❌ diverges | close |  |
| SME backup and archive | microsoft-azure | francecentral | 219.54 | 58.88 | -73.2 % | ❌ diverges | close |  |
| SME backup and archive | ovh-cloud | gra | 114.70 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Backups, Long-term archive in any region chosen. |
| SME backup and archive | scaleway | fr-par | 91.24 | - | - | ⬜ not simulated | loose | scaleway: no price for Backups in any region chosen. |
| SME office IT on Windows | amazon-web-services | eu-west-3 | 500.02 | - | - | ⬜ not simulated | close | amazon-web-services: no price for File shares in any region chosen. |
| SME office IT on Windows | amazon-web-services | us-east-1 | 459.38 | - | - | ⬜ not simulated | close | amazon-web-services: no price for File shares in any region chosen. |
| SME office IT on Windows | exoscale | de-fra-1 | 356.41 | - | - | ⬜ not simulated | loose | exoscale: no price for File shares, Backups, Office VPN in any region chosen. |
| SME office IT on Windows | google-cloud-platform | europe-west9 | 639.70 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for File server, Domain controller, File shares, Backups in any region chosen. |
| SME office IT on Windows | google-cloud-platform | us-east1 | 579.30 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for File server, Domain controller, File shares, Backups in any region chosen. |
| SME office IT on Windows | microsoft-azure | eastus | 333.94 | - | - | ⬜ not simulated | close | microsoft-azure: no price for File server, Domain controller, File shares in any region chosen. |
| SME office IT on Windows | microsoft-azure | francecentral | 374.11 | - | - | ⬜ not simulated | close | microsoft-azure: no price for File server, Domain controller, File shares in any region chosen. |
| SME office IT on Windows | ovh-cloud | gra | 411.35 | - | - | ⬜ not simulated | loose | ovh-cloud: no price for File shares, Backups, Office VPN in any region chosen. |
| SME office IT on Windows | scaleway | fr-par | 607.83 | - | - | ⬜ not simulated | loose | scaleway: no price for File shares, Backups in any region chosen. |
| SME web shop | amazon-web-services | eu-west-3 | 136.26 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Storefront delivery in any region chosen. |
| SME web shop | amazon-web-services | us-east-1 | 124.66 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Storefront delivery in any region chosen. |
| SME web shop | exoscale | de-fra-1 | 200.83 | - | - | ⬜ not simulated | loose | exoscale: no price for Backups in any region chosen. |
| SME web shop | google-cloud-platform | europe-west9 | 177.88 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Shop server, Shop database, Backups in any region chosen. |
| SME web shop | google-cloud-platform | us-east1 | 155.66 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Shop server, Shop database, Backups in any region chosen. |
| SME web shop | microsoft-azure | eastus | 120.72 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Shop server, Shop database in any region chosen. |
| SME web shop | microsoft-azure | francecentral | 133.44 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Shop server, Shop database in any region chosen. |
| SME web shop | ovh-cloud | gra | 94.56 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Storefront delivery, Backups in any region chosen. |
| SME web shop | scaleway | fr-par | 60.51 | - | - | ⬜ not simulated | loose | scaleway: no price for Shop database, Storefront delivery, Backups in any region chosen. |
| Scale-up B2B API platform | amazon-web-services | eu-west-3 | 1,479.97 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Rate-limit cache in any region chosen. |
| Scale-up B2B API platform | amazon-web-services | us-east-1 | 1,225.78 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Rate-limit cache in any region chosen. |
| Scale-up B2B API platform | exoscale | de-fra-1 | 1,991.52 | - | - | ⬜ not simulated | close | exoscale: no price for Load balancers, Rate-limit cache, DNS queries in any region chosen. |
| Scale-up B2B API platform | google-cloud-platform | europe-west9 | 1,632.50 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for API servers, Database primary and standby, Rate-limit cache in any region chosen. |
| Scale-up B2B API platform | google-cloud-platform | us-east1 | 1,410.35 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for API servers, Database primary and standby, Rate-limit cache in any region chosen. |
| Scale-up B2B API platform | microsoft-azure | eastus | 1,340.02 | - | - | ⬜ not simulated | close | microsoft-azure: no price for API servers, Load balancers, Database primary and standby, Rate-limit cache in any region chosen. |
| Scale-up B2B API platform | microsoft-azure | francecentral | 1,506.39 | - | - | ⬜ not simulated | close | microsoft-azure: no price for API servers, Load balancers, Database primary and standby, Rate-limit cache in any region chosen. |
| Scale-up B2B API platform | ovh-cloud | gra | 1,443.16 | - | - | ⬜ not simulated | loose | ovh-cloud: no price for Rate-limit cache, DNS queries in any region chosen. |
| Scale-up B2B API platform | scaleway | fr-par | 851.03 | - | - | ⬜ not simulated | close | scaleway: no price for Database primary and standby, Rate-limit cache, DNS queries in any region chosen. |
| Scale-up SaaS on Kubernetes | amazon-web-services | eu-west-3 | 1,929.05 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Cache, Persistent volumes, Internet egress through the CDN in any region chosen. |
| Scale-up SaaS on Kubernetes | amazon-web-services | us-east-1 | 1,769.38 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Cache, Persistent volumes, Internet egress through the CDN in any region chosen. |
| Scale-up SaaS on Kubernetes | exoscale | de-fra-1 | 2,506.43 | - | - | ⬜ not simulated | close | exoscale: no price for Load balancer, Cache, Persistent volumes in any region chosen. |
| Scale-up SaaS on Kubernetes | google-cloud-platform | europe-west9 | 2,000.75 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Worker nodes, Database primary and standby, Cache, Persistent volumes in any region chosen. |
| Scale-up SaaS on Kubernetes | google-cloud-platform | us-east1 | 1,793.62 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Worker nodes, Database primary and standby, Cache, Persistent volumes in any region chosen. |
| Scale-up SaaS on Kubernetes | microsoft-azure | eastus | 1,770.39 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Worker nodes, Load balancer, Database primary and standby, Cache, Persistent volumes in any region chosen. |
| Scale-up SaaS on Kubernetes | microsoft-azure | francecentral | 1,930.28 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Worker nodes, Load balancer, Database primary and standby, Cache, Persistent volumes in any region chosen. |
| Scale-up SaaS on Kubernetes | ovh-cloud | gra | 1,416.79 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Cache, Persistent volumes, Internet egress through the CDN in any region chosen. |
| Scale-up SaaS on Kubernetes | scaleway | fr-par | 980.33 | - | - | ⬜ not simulated | close | scaleway: no price for Database primary and standby, Cache, Persistent volumes, Internet egress through the CDN in any region chosen. |
| Scale-up data platform | amazon-web-services | eu-west-3 | 5,367.17 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Event brokers in any region chosen. |
| Scale-up data platform | amazon-web-services | us-east-1 | 4,702.48 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Event brokers in any region chosen. |
| Scale-up data platform | exoscale | de-fra-1 | 7,495.16 | - | - | ⬜ not simulated | close | exoscale: no price for Event brokers, Warehouse in any region chosen. |
| Scale-up data platform | google-cloud-platform | europe-west9 | 6,667.29 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Event brokers, Processing nodes, Metadata store in any region chosen. |
| Scale-up data platform | google-cloud-platform | us-east1 | 5,485.32 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Event brokers, Processing nodes, Metadata store in any region chosen. |
| Scale-up data platform | microsoft-azure | eastus | 4,986.52 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Event brokers, Processing nodes, Metadata store in any region chosen. |
| Scale-up data platform | microsoft-azure | francecentral | 5,357.20 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Event brokers, Processing nodes, Metadata store in any region chosen. |
| Scale-up data platform | ovh-cloud | gra | 3,782.28 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Warehouse in any region chosen. |
| Scale-up data platform | scaleway | fr-par | 3,551.21 | - | - | ⬜ not simulated | close | scaleway: no price for Event brokers, Warehouse, Metadata store in any region chosen. |
| Scale-up media streaming | amazon-web-services | eu-west-3 | 9,622.20 | - | - | ⬜ not simulated | exact | amazon-web-services: no price for Streaming egress in any region chosen. |
| Scale-up media streaming | amazon-web-services | us-east-1 | 8,898.03 | - | - | ⬜ not simulated | exact | amazon-web-services: no price for Streaming egress in any region chosen. |
| Scale-up media streaming | exoscale | de-fra-1 | 9,337.21 | - | - | ⬜ not simulated | exact | exoscale: no price for Origin load balancer in any region chosen. |
| Scale-up media streaming | google-cloud-platform | europe-west9 | 8,196.21 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Transcoding servers in any region chosen. |
| Scale-up media streaming | google-cloud-platform | us-east1 | 7,881.24 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Transcoding servers in any region chosen. |
| Scale-up media streaming | microsoft-azure | eastus | 8,193.68 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Transcoding servers, Origin load balancer in any region chosen. |
| Scale-up media streaming | microsoft-azure | francecentral | 8,327.36 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Transcoding servers, Origin load balancer in any region chosen. |
| Scale-up media streaming | ovh-cloud | gra | 2,321.31 | - | - | ⬜ not simulated | exact | ovh-cloud: no price for Streaming egress in any region chosen. |
| Scale-up media streaming | scaleway | fr-par | 2,553.34 | - | - | ⬜ not simulated | exact | scaleway: no price for Streaming egress in any region chosen. |
| Small web application | amazon-web-services | eu-west-3 | 76.62 | 59.38 | -22.5 % | 🟡 near | exact |  |
| Small web application | amazon-web-services | us-east-1 | 67.79 | 52.80 | -22.1 % | 🟡 near | exact |  |
| Small web application | exoscale | de-fra-1 | 104.61 | - | - | ⬜ not simulated | exact | exoscale: no price for Load balancer in any region chosen. |
| Small web application | google-cloud-platform | europe-west9 | 80.39 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Web servers in any region chosen. |
| Small web application | google-cloud-platform | us-east1 | 69.17 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Web servers in any region chosen. |
| Small web application | microsoft-azure | eastus | 69.39 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Web servers, Load balancer in any region chosen. |
| Small web application | microsoft-azure | francecentral | 75.07 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Web servers, Load balancer in any region chosen. |
| Small web application | ovh-cloud | gra | 40.37 | 32.15 | -20.4 % | 🟡 near | exact | the provider's global prices |
| Small web application | scaleway | fr-par | 52.47 | 56.19 | +7.1 % | ✅ agrees | exact |  |
| Startup AI inference API | amazon-web-services | eu-west-3 | 700.44 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Inference server in any region chosen. |
| Startup AI inference API | amazon-web-services | us-east-1 | 399.21 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Inference server in any region chosen. |
| Startup AI inference API | exoscale | de-fra-1 | 912.18 | - | - | ⬜ not simulated | close | exoscale: no price for Load balancer in any region chosen. |
| Startup AI inference API | google-cloud-platform | europe-west9 | 74,994.55 | - | - | ⬜ not simulated | loose | google-cloud-platform: no price for Inference server, API gateway server in any region chosen. |
| Startup AI inference API | google-cloud-platform | us-east1 | 653.65 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for Inference server, API gateway server in any region chosen. |
| Startup AI inference API | microsoft-azure | eastus | 540.09 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Inference server, API gateway server, Load balancer in any region chosen. |
| Startup AI inference API | microsoft-azure | francecentral | 696.24 | - | - | ⬜ not simulated | close | microsoft-azure: no price for Inference server, API gateway server, Load balancer in any region chosen. |
| Startup AI inference API | ovh-cloud | gra | 586.91 | 574.79 | -2.1 % | ✅ agrees | close | the provider's global prices |
| Startup AI inference API | scaleway | fr-par | 673.24 | 672.55 | -0.1 % | ✅ agrees | close |  |
| Startup MVP SaaS | amazon-web-services | eu-west-3 | 81.21 | 80.10 | -1.4 % | ✅ agrees | exact |  |
| Startup MVP SaaS | amazon-web-services | us-east-1 | 73.13 | 72.03 | -1.5 % | ✅ agrees | exact |  |
| Startup MVP SaaS | exoscale | de-fra-1 | 147.83 | 147.31 | -0.4 % | ✅ agrees | exact | the provider's global prices |
| Startup MVP SaaS | google-cloud-platform | europe-west9 | 123.11 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Application server, Database in any region chosen. |
| Startup MVP SaaS | google-cloud-platform | us-east1 | 106.20 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Application server, Database in any region chosen. |
| Startup MVP SaaS | microsoft-azure | eastus | 75.21 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Application server, Database in any region chosen. |
| Startup MVP SaaS | microsoft-azure | francecentral | 83.89 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Application server, Database in any region chosen. |
| Startup MVP SaaS | ovh-cloud | gra | 76.54 | 59.74 | -22.0 % | 🟡 near | exact | the provider's global prices |
| Startup MVP SaaS | scaleway | fr-par | 47.58 | - | - | ⬜ not simulated | exact | scaleway: no price for Database in any region chosen. |
| Startup e-commerce launch | amazon-web-services | eu-west-3 | 324.40 | - | - | ⬜ not simulated | exact | amazon-web-services: no price for Storefront delivery in any region chosen. |
| Startup e-commerce launch | amazon-web-services | us-east-1 | 298.05 | - | - | ⬜ not simulated | exact | amazon-web-services: no price for Storefront delivery in any region chosen. |
| Startup e-commerce launch | exoscale | de-fra-1 | 474.33 | - | - | ⬜ not simulated | exact | exoscale: no price for Load balancer in any region chosen. |
| Startup e-commerce launch | google-cloud-platform | europe-west9 | 336.30 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Shop servers, Catalogue database in any region chosen. |
| Startup e-commerce launch | google-cloud-platform | us-east1 | 301.19 | - | - | ⬜ not simulated | exact | google-cloud-platform: no price for Shop servers, Catalogue database in any region chosen. |
| Startup e-commerce launch | microsoft-azure | eastus | 302.20 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Shop servers, Load balancer, Catalogue database in any region chosen. |
| Startup e-commerce launch | microsoft-azure | francecentral | 325.40 | - | - | ⬜ not simulated | exact | microsoft-azure: no price for Shop servers, Load balancer, Catalogue database in any region chosen. |
| Startup e-commerce launch | ovh-cloud | gra | 235.90 | - | - | ⬜ not simulated | exact | ovh-cloud: no price for Storefront delivery in any region chosen. |
| Startup e-commerce launch | scaleway | fr-par | 149.49 | - | - | ⬜ not simulated | exact | scaleway: no price for Catalogue database, Storefront delivery in any region chosen. |
| Startup mobile backend | amazon-web-services | eu-west-3 | 260.61 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Session cache, Media delivery in any region chosen. |
| Startup mobile backend | amazon-web-services | us-east-1 | 237.78 | - | - | ⬜ not simulated | close | amazon-web-services: no price for Session cache, Media delivery in any region chosen. |
| Startup mobile backend | exoscale | de-fra-1 | 425.95 | - | - | ⬜ not simulated | close | exoscale: no price for Session cache in any region chosen. |
| Startup mobile backend | google-cloud-platform | europe-west9 | 301.80 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for API servers, Database, Session cache in any region chosen. |
| Startup mobile backend | google-cloud-platform | us-east1 | 265.64 | - | - | ⬜ not simulated | close | google-cloud-platform: no price for API servers, Database, Session cache in any region chosen. |
| Startup mobile backend | microsoft-azure | eastus | 259.45 | - | - | ⬜ not simulated | close | microsoft-azure: no price for API servers, Database, Session cache in any region chosen. |
| Startup mobile backend | microsoft-azure | francecentral | 293.44 | - | - | ⬜ not simulated | close | microsoft-azure: no price for API servers, Database, Session cache in any region chosen. |
| Startup mobile backend | ovh-cloud | gra | 249.14 | - | - | ⬜ not simulated | close | ovh-cloud: no price for Session cache, Media delivery in any region chosen. |
| Startup mobile backend | scaleway | fr-par | 140.61 | - | - | ⬜ not simulated | close | scaleway: no price for Database, Session cache, Media delivery in any region chosen. |
<!-- pricing:credibility-checks:end -->

## Sources

Every price was read on 2026-11-27. EU price lists in euros, excluding VAT, are converted at the ECB reference rate
of that day (1.0957 USD per EUR).

### Official price lists (the recomputed references)

| # | Source | Publisher | URL | Used for | Why credible |
|---|---|---|---|---|---|
| A1 | AWS Price List bulk API, per-region offer files (EC2, RDS, ElastiCache, S3, S3 Glacier Deep Archive, ELB, EKS, VPC, EFS, AWS Backup, MSK, Redshift) | Amazon Web Services | `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<Offer>/current/<region>/index.csv` | every AWS item | AWS's own machine-readable price list, the source of its pricing pages and calculator |
| A2 | AWS Price List bulk API, global offers (CloudFront, Route 53) | Amazon Web Services | `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonCloudFront/current/index.csv`, `.../AmazonRoute53/current/index.csv` | CDN egress tiers, DNS query tiers | as A1 |
| Z1 | Azure Retail Prices API | Microsoft | `https://prices.azure.com/api/retail/prices` | every Azure item (VMs, managed databases, Redis, load balancer, AKS, VPN Gateway, Blob, disks, Files, Backup, Synapse, SQL Managed Instance, HDInsight, DNS, Front Door) | Microsoft's public price API, the data behind azure.microsoft.com/pricing |
| Z2 | Azure Managed Redis overview | Microsoft Learn | https://learn.microsoft.com/en-us/azure/redis/overview | the memory of the Managed Redis SKUs | official documentation |
| G1 | Google Cloud public SKU search (the data of cloud.google.com/skus) | Google | `https://cloud.google.com/__/json/searchskus` | every Google Cloud item | Google's public SKU catalogue, the same data as the Cloud Billing Catalog API |
| G2 | Compute Engine machine families, GPU regions and zones, Cloud SQL, Filestore, Managed Kafka, BigQuery documentation | Google Cloud | https://cloud.google.com/compute/docs/general-purpose-machines, https://cloud.google.com/compute/docs/gpus/gpu-regions-zones | machine shapes, GPU availability per zone, units | official documentation |
| S1 | Scaleway public product catalog API | Scaleway | https://api.scaleway.com/product-catalog/v2alpha1/public-catalog/products | instances, GPU, block, object and Glacier storage, Kapsule, load balancer, VPN | the provider's public catalogue API |
| S2 | Scaleway pricing pages (storage, network, managed databases) | Scaleway | https://www.scaleway.com/en/pricing/storage/, https://www.scaleway.com/en/pricing/network/, https://www.scaleway.com/en/pricing/managed-databases/ | managed databases, CDN, DNS | official price pages |
| O1 | OVHcloud public order catalog, Public Cloud | OVHcloud | https://eu.api.ovh.com/1.0/order/catalog/public/cloud?ovhSubsidiary=FR | instances, GPU, storage, MKS, load balancer, managed databases | the provider's public ordering API |
| O2 | OVHcloud Public Cloud prices, CDN, DNS zone | OVHcloud | https://www.ovhcloud.com/fr/public-cloud/prices/, https://www.ovhcloud.com/fr/network/cdn/, https://www.ovhcloud.com/fr/domains/dns-zone/ | Windows licences, database plans, CDN, DNS | official price pages |
| E1 | Exoscale pricing and its price API | Exoscale | https://www.exoscale.com/pricing/, `https://portal.exoscale.com/api/pricing/<product>` | every Exoscale item | official price page and the JSON it is built from |
| F1 | Euro foreign exchange reference rate, USD | European Central Bank | https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A | EUR → USD | the official reference rate |
| V1 | Vantage Instances datasets (Azure VM specifications only) | Vantage | https://instances.vantage.sh/azure/instances.json | the vCPU, memory and GPU of each Azure VM size (the Retail Prices API gives no specifications; every Azure price comes from Z1) | open-source dataset built from the providers' APIs |

### Published estimates (item-level cross-checks, not graded)

| # | Source | Publisher | URL | Used for | Credibility |
|---|---|---|---|---|---|
| P1 | Vantage Instances datasets (EC2, Azure, GCE, RDS, ElastiCache, Redshift) | Vantage | https://instances.vantage.sh/ | 144 VM, GPU and managed-service items | a second reading of the same list prices: its machine picks agree to the cent with the recomputation (e.g. Compute fleet) |
| P2 | How AWS Pricing Works, EC2 cost breakdown example | AWS whitepaper | https://docs.aws.amazon.com/whitepapers/latest/how-aws-pricing-works/amazon-ec2-cost-breakdown.html | a dynamic website (Scale-up B2B API platform, loose) | official, old prices |
| P3 | Amazon Redshift pricing, provisioned example | AWS | https://aws.amazon.com/redshift/pricing/ | the warehouse of Enterprise data lake | official price-page example |
| P4 | Elastic Load Balancing pricing, ALB example | AWS | https://aws.amazon.com/elasticloadbalancing/pricing/ | the load balancer of Small web application | official price-page example |
| P5 | Amazon EKS pricing, example 2 | AWS | https://aws.amazon.com/eks/pricing/ | the control plane of Kubernetes cluster | official price-page example |
| P6 | J. Tharwani, A. A. Purkayastha, *Cost-Performance Evaluation of General Compute Instances: AWS, Azure, GCP and OCI* (arXiv:2412.03037, 2024) | arXiv | https://arxiv.org/abs/2412.03037 | 4 vCPU / 16 GiB worker nodes | academic, prices of November 2024, no region |
| P7 | Redcentric Sovereign Cloud price card, UK G-Cloud 15 | UK Crown Commercial Service | https://assets.applytosupply.digitalmarketplace.service.gov.uk/g-cloud-15/documents/93589/735246037490794-pricing-document-2026-01-21-1815.pdf | public-sector VMs (GBP) | a public-procurement price list; Redcentric is not followed by the explorer, so these 2 entries are not imported |
| P8 | Thinkport managed-Kubernetes comparison, reported by EUROPEAN CLOUD | EUROPEAN CLOUD | https://european.cloud/?p=2581 | Scale-up SaaS on Kubernetes (Scaleway, STACKIT, OVHcloud, AWS) | a secondary report of a consultancy comparison |
| P9 | *Our cloud spend in 2022* | 37signals | https://dev.37signals.com/our-cloud-spend-in-2022/ | an order of magnitude for Enterprise global web platform | a real published bill, configuration unknown, discounts likely |

### What the references exclude, and their known gaps

- Excluded from every total: taxes, free tiers and credits, support, discounts and commitments, and every traffic,
  request or operation charge the use case does not name (load-balancer capacity units, storage requests, CDN base
  fees, DNS zone fees, database-attached storage, backup protected-instance fees).
- **Managed Kubernetes** is priced at the paid tier ($0.10/h at EKS, AKS Standard, GKE): a simulator taking the
  cheapest price may pick a free tier (AKS Free, Scaleway Kapsule).
- **Units that differ between providers** make the references *close* only: data warehouse (Redshift node, Synapse
  DW100c, BigQuery 50 slots), Kafka (MSK broker, HDInsight node, Google DCUs), Redis, SQL Server, backup, GPU.
- **GPU**: in Google's Paris region only A3 High (8 × H100) is offered on demand, so the two GPU use cases there are
  *loose*; the cheapest 8 vCPU / 32 GiB GPU machine at AWS us-east-1 and Azure eastus carries a fractional GPU.
- **Items an EU provider does not offer** make its total incomplete (*loose*): managed backup (Scaleway, Exoscale),
  SQL Server (Scaleway, OVHcloud, Exoscale), site-to-site VPN (OVHcloud, Exoscale), per-query DNS (OVHcloud), NFS
  (Exoscale), an 8 vCPU / 32 GiB Kafka broker in Scaleway fr-par.
- The cheapest machines of the EU providers are often shared-vCPU (Scaleway DEV1/BASIC2, OVHcloud Discovery), and the
  cheapest hyperscaler machines burstable or ARM: both the references and the simulator allow them.
- Not covered: the second regions of the EU providers, STACKIT, Infomaniak, IONOS, Hetzner, Oracle, IBM, and every
  reserved, savings-plan, commitment or spot price.
