# SRAM protection, physical design and carbon

**Research question.** When do two SRAM protection architectures that meet the same service requirement change order once fabrication and deployment carbon enter the physical design decision? Measure the routed implementation first. Propagate its design choices into an explicit carbon inventory, then quantify the conditions under which the decision changes.

The functional unit for the main experiment is one deployed SRAM instance with fixed usable capacity, payload width, ports, latency, throughput and protection obligations, operated over a declared workload and lifetime. Report both g CO₂e per instance and g CO₂e per million completed protection requests. Track delivered words and detected/rejected requests separately. A standalone codec and an SRAM-integrated ECC-logic slice have their own functional units and energy boundaries. [PPAS Studio](../web/ppas/README.md) · [PPAS metric specification](../research/ppas/PPAS_METRIC_SPECIFICATION.md)

## What makes the study testable

| Question | Comparison and evidence needed |
| --- | --- |
| Where can PPA and use-carbon priorities diverge? | Hold the stack, exact protection service and throughput fixed. Sweep read/write mix, correction and rejection traffic, measured idle states, duty, lifetime and grid. Derive Pareto membership, decision crossovers and carbon regret against a PPA-only baseline. |
| When does adding ECC change fabrication carbon? | Compare routed SRAM organizations at equal useful capacity. Resolve parity storage, integer macro packing, floorplan and routing, bin yield and attribution. Charge a process recipe change only when the manufacturing flow actually changes. |
| When is a claimed lifecycle ordering credible? | Build matched manufacturing and use inventories and retain uncertainty by source. Declare a rank only over the supported parameter region. Report the crossover and information required to decide outside that region. |
| What does the editor add to existing tools? | Reproduce decisions from the same validated inputs, export evidence identities and settings, and return the cap allowance even when calibrated fabrication is unavailable. Benchmark against service-gated PPA, a constant per-area embodied proxy and a process-aware approach where inputs match. [ACT](https://doi.org/10.1145/3470496.3527408) · [ACT3](https://arxiv.org/abs/2606.16889) · [CarbonEDA](https://github.com/Harvard-NanoDesign/CarbonEDA) |

### Existing observations

- In the 10 ns IHP registered-codec cohort, the active energy of Extended Hamming and Hsiao ties at **55.3% encode** with the remaining operations assigned to clean decode. The studio can sweep the same mix with the measured clocked idle anchor. At 90% encode under the reference duty and grid, Extended Hamming has lower active power while Hsiao has lower modeled use CO₂e. [Active and idle measurements](../campaigns/open_node_ecc_workload_ppas_r1/README.md)
- In the unfilled 50 ns GF180 family layout, the verified BCH service corrects two arbitrary bit errors and stores 78 bits per 64 payload bits. Its extracted setup WNS changes from **−19.70 ns at 25 ns** to **+5.30 ns at 50 ns**. The Hsiao and 128-bit polar variants reject doubles under the shared workload contract. Polar's separately proved higher-weight rejection remains visible. [Matched family results and STA replays](../campaigns/ecc_family_stack_r1/README.md)
- The SRAM22 experiment supplies four 10 ns matched seed pairs after the route, setup, hold and activity gates. Hsiao uses less ECC-logic energy in **4 of 20** paired seed–operation cells. Each seed retains its own energy records, including the incomplete seed 11 diagnostic separately. [SRAM22 evidence and exclusions](../experiments/iscas/README.md)
- At ASAP7 TT, the 10 ns registered SECDED pair gives Hsiao **about 21 mg CO₂e** of allowable additional burden under the five-year reference scenario. This value is a differential tie threshold. Quantitative whole-SRAM fabrication and lifecycle results require matched data. [Threshold derivation](../campaigns/open_node_ecc_workload_ppas_r1/README.md)

## Evaluation campaign

Start with actual SRAM integration on SKY130HD and qualify a second open stack with accessible, versioned macro views and operation energy. Treat predictive ASAP7 and codec-only rows as sensitivity and validation of the methodology. For each new physical run, freeze macro layout and capacity, codeword placement, RTL, build scripts and design constraints, tool and library versions, corner, seed, clocks, parasitics, workload, hashes, limits and a separate output directory. Record replacement of missing capacity with added banks, strips or macros explicitly. A change from 72 to 78 or 128 stored bits per word may change no gross die count, or it may make another macro or die size necessary. Measure the realized organization with LEF/DEF/GDS, yield and wafer-map inputs.

Use two protected-service strata at minimum. For W1 correction/W2 detection, compare registered Extended Hamming and Hsiao, then a pipelined SECDED variant where the latency contract admits it. Admit the hard-decision polar variant if capacity, timing and interface match. In the W2 correction stratum, run the shortened t=2 BCH baseline and an implementation variant with the same correction and flag semantics. Add a geometry-specific stratum for SEC-DAEC, SEC-DED-TAEC or interleaved SECDED only after verifying physical adjacency and aliases. Prioritize a stronger BCH or DEC-TED configuration when an application actually needs that service. Keep parity/CRC with replay, product codes, symbol protection and LDPC in the catalogue with their separate service assumptions. [Protection catalogue and evidence intake](../web/ppas/README.md#add-a-design-cohort)

The SRAM workbench projects integer macro tiling for packed codewords, parity sidecars and banked or replicated organizations. Bind each new compiled macro to its own views. Use the local timing and formal runners to retain the supplied constraints, property harness, input hashes and negative outcomes. The per-node physics model exposes the wordline, bitline, logic, leakage and periphery operands so the estimated use contribution can be compared with qualified array power at the same operating point. [Workbench and characterization](../web/ppas/README.md#sram-workbench)

Require obligations on clean, correctable, detected, unsupported and reset/handshake cases. Check exact masks or symbolic proofs and retain counterexamples and incomplete attempts. For new SRAM integrations require clean routed connectivity, independent setup and hold results, and checked power/activity on each admitted operation including idle. Measure per-window power and completion counts at the bound PVT and clock. Report residual route/DRC, LVS and signoff limitations. Record failed and timed-out starts alongside successes. Predeclare at least three paired seeds where runtime permits, and distinguish seed spread from process uncertainty. [New experiment contract](adding-an-experiment.md)

## Carbon model and targets

Use a versioned inventory with units, year, geography, process revision, source and data quality on each factor. Fix the climate characterization convention and declare attribution and exclusions. Compare stages with consistent coverage. [GHG Protocol Product Standard](https://ghgprotocol.org/product-standard)

| Stage | Operand and engineering target |
| --- | --- |
| Wafer substrate and upstream | Supplier or documented process inventory per processed wafer. Set an allocated substrate and upstream target `b_substrate` per SRAM. |
| Front end and middle of line | Sum exclusive deposition, implant, etch, clean, anneal and patterning steps. Record electricity, direct gases after abatement and upstream materials. Set `b_feol` and optionally per-process budgets. |
| Back end of line | Include metal stack, patterning, deposition and CMP once each. Freeze the assumed layer stack. Set `b_beol` and test sensitivity to fill and additional routing layers only when supported by the process recipe. |
| Wafer sort and fab services | Allocate probe, cleanroom and shared utilities once. Record gross dies, electrical or repair-bin yield and wafer sort. Set `b_sort`. |
| Package, final test and distribution | Price the attributable package, assembly, end-test and shipment per accepted functional unit, adjusting failed starts where warranted. Set distinct targets `b_pkg` and `b_ship`. |
| Use | Convert the bound request mix, duty and idle electricity over time and geography. Set `b_use` for the same whole-SRAM scope or label a partial-use target explicitly. |
| Replacement and end of life | Charge expected replacement production, logistics and distinct disposal events. Keep baseline operation and replacement use from counting the same hours twice. Set `b_repl` and `b_eol`. |

For each process step `j`, use `Cj = Ej,elec × gj + Σk mj,k × EFj,k + Cj,other`, in kg CO₂e per processed wafer. `E` is metered or modeled kWh, `g` is the fab-grid factor, and `m` and `EF` describe direct residual gases and materials with their own units and scope. For lithography equipment `E = expected wafer passes × kWh/pass`; mask/layer equivalence, throughput, tracks, rework, consumables and yield require separate inputs. Use `Cfab,SRAM = share × Σj Cj / (gross dies × good-die yield)`. Use an exact wafer map when available. Standard-cell area and codeword bit count inform the packing study and have different units from gross dies or physical allocation share. When a supplier inventory already covers a step, record the disaggregation or omit the overlapping source.

For `J/op`, reconstruct `Ej = Pj × Δtj / Nj`. Use the cohort's observed active request rate `r`, operation fractions `wj`, active duty `u(t)`, clocked idle power `Pidle` and grid `g(t)`:

```text
Euse [J] = integral over time of (u(t) × r × Σj wj(t) Ej + (1 − u(t)) × Pidle(t))
Cuse [kg CO₂e] = integral of the same power × g(t) / 3,600,000
Ctotal = Cfab,SRAM + Cpkg + Cship + Cuse + Crepl + Ceol
stage margin(j) = bj − Cj,allocated
total cap margin = B − Ctotal
remaining allowance after use = B − Cuse
maximum (otherB − otherA) for B to tie A = Cuse,A − Cuse,B
```

The studio uses constant workload, duty and idle power and a linear use-grid trajectory, which makes the mean of the two endpoint factors exact for that model. A time-correlated workload and grid require aligned traces and integration. For partial use data the allowance and tie include **all** remaining terms, including missing use electricity. Report a negative allowance as a scoped budget overrun, and retain an unknown total when an operand is unavailable. A stage under target establishes only that stage's result. All targets must use the same functional unit as their operands.

Evaluate correlated scenarios with common workload, grid and inventory draws for paired designs. Report intervals for the paired difference and the fraction of the declared scenario grid passing a cap. Label deterministic ranges as sensitivity envelopes. Claim a directional result only when its sign holds over the declared region with both designs admitted. For regret, `C(chosen by PPA) − min C(admissible)` requires a fully costed, matching service set. Provide partial-use regret with its explicit scope when lifecycle inputs remain missing.

## Industry inputs

- Use imec's N28–A14 logic-flow study to validate process-level structure and extract compatible benchmarks. Obtain exact per-stack inventory boundaries before connecting it to an SRAM layout. [imec process LCA](https://imec-publications.be/entities/publication/93e35982-76dc-4364-aa6f-b2fb0b90915f)
- Request matched FEOL, BEOL, wafer sort, die bins/yield, package and geography data from a participating fab or a licensable LCI source. Use TSMC or Intel aggregate disclosures to check the scale and boundary of the model. Corporate scopes and equivalent wafer-mask layers carry different denominators from the target die. [TSMC data hub](https://esg.tsmc.com/en-US/ESG-data-hub/latest-sustainability-information?tab=framework-disclosure) · [Intel responsibility report](https://www.intel.de/content/dam/www/central-libraries/us/en/documents/2026-08/csr-2025-26-full-report.pdf)
- Use ASML's reported scanner electricity under the stated throughput/dose to check one component of a compatible process. The studio includes its 2024 NXT:2150 DUV example at **0.55 kWh/wafer pass** and the 2025 NXE:3800E EUV example at **5.5 kWh/wafer pass**. Canon nanoimprint requires a qualified same-function process comparison, including templates, overlay, yield and rework. [ASML 2025 report, p. 174](https://ourbrand.asml.com/m/6ea363f69344ebd4/original/asml-2025-annual-report-based-on-ifrs.pdf#page=174) · [Canon FPA-1200NZ2C](https://global.canon/en/news/2024/20240926.html)
- Use hardware-company product environmental reports to identify deployment, replacement, electricity and attribution assumptions. Obtain application traces or valid aggregate workload counters for SRAM-specific use. The default U.S. factor in the studio is the historical eGRID2023 output rate, which provides a reproducible scenario. [Apple product environmental report](https://www.apple.com/environment/pdf/products/iphone/iPhone_17_PER_Sept2025.pdf) · [EPA eGRID2023 tables, revision 2](https://www.epa.gov/system/files/documents/2025-06/summary_tables_rev2.pdf)

## Research schedule through May 2027

| Finish by | Deliverable and decision gate |
| --- | --- |
| 15 January | Freeze functional units, service strata, candidate variants, tiers, platform targets and power windows. Identify an SRAM macro backend and source availability for each requested stack. |
| 15 February | Finish the first matched macro-integrated layouts and prove their transaction and fault contracts. Retain failed seeds, timing and route attempts. Begin second-stack runs at the predeclared budget. |
| 15 March | Qualify full active/idle SRAM energy with route, setup and hold on the primary cohort. Assess second-stack macro evidence separately. Freeze inventory boundaries and at least one reviewed source-backed scenario or bounded allowance model. |
| 31 March | Reproduce model inputs and tables. Deliver the PPA-versus-PPAS decision map, stage breakdown, break-even surfaces and robust-case checks. Use a finite bound or symbolic term when manufacturing remains unknown. |
| 5 April | Have a submission-ready draft and anonymized artifact snapshot for spring calls that close in early April. Check prior-work overlap, venue scope and artifact policy privately. |
| 14 May | Complete the extended two-stack validation, independent calculation review and designer walkthrough. Freeze the May package for an eligible open call. Roll forward to the next research deadline if the matched-inventory or PD gate is incomplete. |

At paper freeze, check claim-to-evidence mapping, independent reproduction, known exclusions, macro and inventory completeness, and the anonymity policy before associating a manuscript with a venue in public materials. Keep the paper itself outside this repository. The study can make conditional trade-off claims when inventories remain incomplete. A quantified whole-SRAM lifecycle winner requires matched whole-memory energy and a complete inventory.
