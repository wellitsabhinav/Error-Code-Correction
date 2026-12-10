# Carbon-constrained PPAS feasibility for memory ECC

**Methodology GO. Engineering GO within the modeled ECC-logic boundaries. Publication NO-GO.** A carbon cap can distinguish timing-clean alternatives and quantify the deployment change needed to meet the cap. In the 138 matched cohort and accounting-model comparisons at the reference settings, nominal lifecycle, worst-case lifecycle, minimum active energy and the reduced ACT-style control selected the same designs. Utilization changes the lifecycle minimum in some SRAM and exclusive-codec cohorts. The result supports a permanent GREENS characterization methodology and a bounded engineering decision aid. [Research decision](RESEARCH_DECISION.json) · [Metric specification](PPAS_METRIC_SPECIFICATION.md)

## Evidence retained

The matrix contains 118 design and workload rows from 33 physical identities. It yields 46 matched seed and workload cohorts and six characterization-only workload rows from the admitted Phase III SRAM22 route. Seven diagnostic rows have unavailable carbon results. They preserve the incomplete ISCAS seed-11 pair and the Phase III SRAM22 control that fails hold. Every matched comparison uses the same population for conventional PPA feasibility, Pareto, active energy, cell area, ACT-style selection, and both carbon feasibility policies. [Metric matrix](PPAS_RESULTS.csv)

| Evidence | Matched cohorts | Scope |
|---|---:|---|
| DATE historical estimates | 5 | Simultaneous clean codec pairs at full activity. The pipeline uses less active energy in each historical pair and has higher standard-cell area. |
| Phase II+ reconstructed | 1 | The reconstructed seed-17 combinational design uses 52.62 pJ/pair versus 79.73 pJ/pair for the pipeline. These routes have distinct physical identities from DATE. |
| ISCAS SRAM22 | 16 | Four seeds and four productive operation classes. Two stored codes preserve the SECDED service with matched SRAM capacity. Idle power comes from the same route's fifth E5 observation. |
| Phase III retiming | 11 | Three placement seeds of the same-code, echo-retaining pair with its own matched workload windows. |
| Phase III exclusive | 13 | D0, D1 and E on matched single-operation workloads at seed 17. |

DATE and Phase II+ have unavailable idle observations. Their carbon results therefore apply to continuously active deployment. ISCAS operation classes use separate E5 ECC-logic traces and exclude macro energy. Standard-cell area, routed timing and useful count come from the named physical identity and activity window. All clock frequencies are targets. [Phase II+ evidence](../phase2_plus/PHASE_II_PLUS_RESEARCH_REPORT.md) · [ISCAS evidence](../../experiments/iscas/README.md) · [Phase III evidence](../phase3/PHASE_III_RESEARCH_REPORT.md)

## SRAM22 deployment decision

In the ISCAS seed-13 clean-read cohort, SECDED and Hsiao both pass PPA. Hsiao uses **12.501 pJ/access** versus **12.714 pJ/access** for SECDED. SECDED uses less clocked-idle power (**335.506 µW** versus **337.360 µW**) and less standard-cell area (**13,721.9 µm²** versus **13,867.0 µm²**). With a common fixed die, the nominal lifecycle ordering changes at **8.01%** active utilization. SECDED leads below that point and Hsiao leads above it. Allocated-area and marginal-die accounting put the tie near **10.00%**. The active and idle evidence is the same in all three calculations. [Scenario matrix](CARBON_FEASIBILITY_MATRIX.csv) · [Crossover records](CARBON_BUDGET_BOUNDARIES.csv)

![Seed-13 clean-read lifecycle crossover and carbon budget thresholds](sram22_feasibility.svg)

At five years and 25% active utilization in the same fixed-die case, the exact carbon thresholds give the following budget sequence. The table shows rounded endpoints in grams CO₂e. The CSV records exact entry points and includes each lower endpoint in its interval.

| Carbon budget (g CO₂e) | Nominal feasible | Robust feasible |
|---|---|---|
| Below 179.546 | None | None |
| 179.546 to 179.606 | Hsiao | None |
| 179.606 to 194.554 | Hsiao and SECDED | None |
| 194.554 to 194.664 | Hsiao and SECDED | Hsiao |
| 194.664 and above | Hsiao and SECDED | Hsiao and SECDED |

Hsiao's margin at the first nominal entry is zero. Its worst-case margin is **−15.008 g CO₂e**, driven by the 2023 wafer proxy and high-grid scenario. At that same cap, changing utilization alone cannot make the five-year deployment robust, even at zero useful activity. Holding the other inputs fixed, the separate robust ceilings are **0.249 years** of deployment, **0.03168 kg CO₂e/kWh** for the operational grid, or **163.753 g CO₂e** for manufacturing. At the first robust entry, a conventional SECDED deployment would require at most **24.58%** utilization or **4.965 years** at 25% utilization under the same scenario envelope. The bounds change one variable at a time. Reducing duty or lifetime also reduces the number of accesses delivered. [Robust feasibility records](ROBUST_FEASIBILITY.csv)

## When carbon changes a decision

- **The budget can bind even when the ranking stays the same.** In all 138 matched cohort and accounting-model comparisons, the first robust entry exceeds the first nominal entry. Both PPA and carbon are required for admission. The interval from the first nominal to the first robust entry permits a nominal design and leaves the robust set empty. At the declared reference deployments, the minimum-area choice differs from the lifecycle minimum in 54 comparisons. The minimum-energy, reduced ACT and nominal/robust lifecycle choices agree throughout. [Policy and budget records](CARBON_BUDGET_BOUNDARIES.csv)
- **Idle and area can change the preferred architecture.** Across the three manufacturing models, 48 nominal pairwise duty crossovers lie inside the utilization domain. Twenty-four change the lifecycle minimum across the entire cohort, including 15 SRAM model-specific events and nine exclusive-codec model-specific events. In the Phase III exclusive uniform workload, D1 has lower clocked idle (2.785 mW versus 2.804 mW), while D0 has lower active energy (52.305 versus 53.630 pJ/operation) and smaller area. Under nominal allocated-area accounting D1 leads below **11.22%** utilization and D0 leads above it. This is an existing D0/D1 operating trade-off under the declared workload. [Crossover and policy records](CARBON_BUDGET_BOUNDARIES.csv)
- **Dominance makes carbon redundant for relative selection.** An implementation weakly dominates all peers on the relevant carbon operands in 82 of 138 comparisons. Nonnegative deployment weights preserve that ordering. The Phase III retimed implementation has lower active energy, clocked idle and area in its validated echo-retaining cohort. Its seed-17 uniform allocated-area result is **44.285 g CO₂e**, versus **53.581 g CO₂e** for its exact control at the nominal deployment. It supports the Phase III synchronous raw-echo interface decision. [Retiming evidence](../phase3/PHASE_III_RESEARCH_REPORT.md#same-code-output-retiming) · [Prior memory-state-reuse decision](../../campaigns/memory_state_reuse_r1/README.md)

## Scope and publication decision

The modeled manufacturing values depend on the conditional 200 mm wafer proxies and the fixed, allocated or marginal accounting assumptions. The robust envelope keeps the physical routes, geometry and activity fixed and varies nine combinations of wafer proxy and grid intensity. Alternate die geometries are sensitivity cases. The envelopes have no claimed probability of coverage. Calibrated SKY130 manufacturing, complete SRAM macro energy, time-varying deployment, replacement, end-of-life and delay-aware energy remain outside these calculations. Fine differences in threshold values reflect the numerical inputs and their qualification, with no silicon precision claim. [Scenario definitions](PPAS_METRIC_SPECIFICATION.md#carbon-scenarios)

The study establishes a reproducible methodology and identifies conditional carbon feasibility boundaries. The independent energy ledger checked the analytical limits and every reported interior crossover. The budget check evaluates the complete feasible-set partition, and the focused tests cover cases with falling or zero slopes, missing idle, and ties. Existing PPAS, PPACE, ACT and carbon-constrained robust design already supply the core concepts. Exact lifecycle optimization with identical inputs and objectives yields the same carbon ordering. Publication is **NO-GO** as a differentiated method. [Prior art](PRIOR_ART.md) · [Numerical receipt](RESEARCH_DECISION.json)

Joint code–architecture optimization, sustainability-aware codeword isolation and SRAM memory-state reuse remain closed within their published scopes. The sole experimental change here is the derivation and documentation of PPAS feasibility from committed evidence. [Joint optimization decision](../../campaigns/phase3_joint_optimization_r1/results/research_decision.json) · [Isolation decision](../phase4_n1/RESULTS.md) · [Memory-state-reuse decision](../../campaigns/memory_state_reuse_r1/README.md)
