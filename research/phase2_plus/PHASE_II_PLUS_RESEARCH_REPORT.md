# GREENS Phase II+ research report

**Decision — CONDITIONAL.** We rebuilt both SECDED codecs, checked that
both routes meet setup and hold at 100 MHz, and compared two post-route
power estimates using matched activity. The rebuilt combinational codec
used **52.620 pJ** per completed encoder/decoder pair in the zero-delay
estimate, versus **79.733 pJ** for the pipeline. The historical pair had
the opposite ordering. For a designer, this means a choice needs power
and timing from the actual implementation and the intended workload.

The SRAM study adds a separate decision boundary. Clean reads favor
Hsiao in three of four admitted seed pairs, but idle power can reverse
that preference. Manufacturing and deployment scenarios quantify
where preferences change. A routed delay-aware comparison, calibrated
SKY130 manufacturing inventory, complete SRAM macro energy, and a
genuinely new publication contribution remain unestablished.

## 1. Executive scientific summary

| Finding | Result | Evidence |
|---|---|---|
| Reconstructed physical pair | Combinational leads both energy estimators on seed 17 | NEW_PHYSICAL_TOOL_ESTIMATE |
| Activity import | 1,000 clean transactions per design, zero unknown bit-time in the window, >99.95% direct VCD pins | QUALIFIED_ZERO_DELAY_SIMULATION |
| Delay capability | Five combined synthetic arcs qualified in ns. The ps and dynamic check controls failed. | SYNTHETIC_QUALIFICATION_RESULT |
| Historical carbon payback | Mean 3.24 years at 1% utilization with a US-average grid and the reference allocated-area proxy | CONDITIONAL_CARBON_SCENARIO |
| SRAM | The clean-read and idle balance can determine the fixed-die ECC-logic preference | HISTORICAL_VALIDATED_ESTIMATE and CONDITIONAL_CARBON_SCENARIO |

## 2. Research questions

H1 asks how much propagated activity deviates from a qualified delayed
estimate. A/B informs that question and leaves A/C open. H2 asks which
physical mechanisms explain energy changes. Charge and report-group
observations narrow the possibilities. H3 asks whether data and fault
conditions can change the preferred design. H4–H6 ask when lifecycle
burdens change the selection, whether that holds under uncertainty, and
how robust selection compares with simpler baselines.
[Preregistered hypotheses and thresholds](../../campaigns/phase2_plus_r1/contract.json)

## 3. Prior work and novelty

ACT and GreenChip already combine embodied and operational effects in
design exploration. ECO-CHIP studies yields and package choices. Retiming
and glitch-aware logic optimization are established methods. GREENS already
documents GREEN Score, ESII, NESII, and the lifecycle boundary. This study
adds specific evidence on matched ECC implementations, direct timing
admission, and operation-dependent decisions. It has yet to establish a
new capability that survives independent physical validation.
[Prior-art matrix](paper/related_work_matrix.md)

## 4. Existing validated evidence

All 189 Phase II baseline files passed the read-only validator. Historical
DATE energy was **145.768881 vs 111.629196 pJ** per simultaneous pair,
with a mean paired pipeline reduction of **23.419005%**. Cell area was
**18,649.64 vs 25,587.54 µm²**. These are estimates from the five original
matched implementations and their original workload. The functional
unit counts independent encode and decode requests issued together.
[Phase II checkpoint](reports/A00_CHECKPOINT.md) ·
[Phase II research report](../phase2/PHASE_II_RESEARCH_REPORT.md)

The unchanged ISCAS checker verified **1,697** sealed files. It
reproduced **four admitted seed pairs**, **20 operation cells**, and
**40 energy records**. Seed 11's Hsiao hold slack is **−0.0137477 ns**
with one violation. Both seed-11 implementations lack the five
qualified operations. BCH met the setup requirement in **0/5** seeds.
The ISCAS energy boundary includes ECC and wrapper logic, with incomplete
macro-internal power. [ISCAS evidence](../../experiments/iscas/README.md) ·
[Operation records](processed/operation_conditioned_energy.csv)

## 5. Experimental methods

The fixed 24-hour campaign predeclared materiality, resource limits, the
matched seed and clock, and failure semantics. The exact RTL, clock
constraints and TT Liberty are held together within the reconstructed
pair. A and B read the same layout, PVT, stimulus, completed count and
10.040 µs window. Six reset cycles precede the window. Four drain cycles
enter its duration. A common service, throughput, and maximum latency
govern each architecture selection. [Methods](paper/methodology.md)

## 6. Physical implementation results

The bounded search found the historical manifests and no original DATE
run bundle. Reconstruction used the matching RTL and TT Liberty in a
different pinned ORFS image. Synthesis and final ODB, netlist, SPEF, SDC,
SDF and timing reports are preserved. [Recovery inventory](reports/A01_RECOVERY.md)

| Seed 17 at 100 MHz | Combinational | Pipelined |
|---|---:|---:|
| Standard-cell area, µm² | 16,500.8 | 23,462.5 |
| Die outline, µm² | 46,339.0 | 64,325.6 |
| Setup WNS, ns | +5.601302 | +7.211703 |
| Hold WNS, ns | +0.434899 | +0.324740 |
| Detailed-route DRC markers | 0 | 0 |
| Detailed-route wirelength, µm | 42,940 | 48,203 |
| Latency / initiation interval, cycles | 1 / 1 | 3 / 1 |

The detailed router supplies the marker count. Full signoff DRC and LVS
remain outside the run. The first automatic summary selected unrelated
slack text. The published table reads the final named max/min reports
and the producer logs remain preserved. [Physical table](processed/physical_characterization.csv)

## 7. Simulator qualification

Icarus 13.0 compiled in the cached public container. All four upstream
interconnect gold tests passed. The assembled SKY130 BUF/XOR fixture
reproduced IOPATH hazards of **900, 1,800, and 2,700 ps** at min/typ/max.
The flagged wire-delay case produced two **1,800 ps** hazards. Combined
asymmetric cell and wire delays produced **1,100 ps** and **1,200 ps**
hazards and correct sequential capture. Short-pulse and wrong-hierarchy
controls exposed the expected differences. Equivalent ps SDF missed
the capture, and timing-check violations left the notifier at zero.
[Capability table](processed/simulator_capabilities.csv)

The two routed SDFs contain 3,149/3,715 wire arcs and 3,183/3,657 IOPATH
arcs. Both also contain setup, hold and width checks. Exact per-instance
coverage on all routed cell timing models remains unavailable.
[Construct inventory](processed/sdf_annotation_coverage.csv) ·
[Restricted protocol](reports/B02_RESTRICTED_PROTOCOL.md)

## 8. Energy-estimator comparison

| Matched clean trace | Combinational | Pipelined |
|---|---:|---:|
| A, primary-input propagation, pJ/pair | 53.825179 | 80.775512 |
| B, internal zero-delay VCD, pJ/pair | 52.620127 | 79.733065 |
| A relative to B | +2.290% | +1.307% |
| B direct VCD pins | 4,856 / 4,858 | 5,824 / 5,826 |
| C, delay-aware internal VCD | Unavailable | Unavailable |

A−B exceeds 1% on both designs and 2% on the combinational design.
Neither reaches the 5% engineering threshold. The A/C and B/C deviations
remain unavailable. [Estimator rows](processed/estimator_comparison.csv) ·
[Estimator and area figure](figures/01_estimator_area.pdf)

## 9. Physical mechanism investigation

In B, pipelined sequential and clock groups add **1.545 mW** and
**1.125 mW**. The combinational group adds **0.0303 mW**. Clock and
sequential groups account for about **98.9%** of the **2.700 mW**
modeled difference. This is a decomposition of the tool report.

The ground-only SPEF proxy is **3.545 vs 4.898 pJ/pair**, with full
matching on 1,677 and 2,057 ground-capacitance nets. It counts rising
and falling events and excludes coupling and pin-capacitance terms.
The result does not isolate causes or resolve physical glitch effects.
[Mechanism rows](processed/mechanism_evidence.csv) · [Routed XOR example](figures/05_routed_xor_cells.pdf)

## 10. Workload effects

The same two routed netlists were exercised with eight payload
patterns, targeted error injections, and an actual mixed trace. The
scoreboards check completions, valid timing, output flags, and data.
All **26** 1,000-pair runs passed functional and activity admission.
Across clean payloads, combinational energy ranged from **28.648 to
71.704 pJ/pair**, and pipeline energy from **51.312 to 101.035 pJ/pair**.
The combinational estimate stayed lower in every tested condition.
The mixed workload contained 700 clean operations and 100 each with
data-bit, check-bit, or double-bit errors. Its simulation-based
estimates exceeded the linear prediction by **0.736%** and **0.467%**
for combinational and pipeline. This tests one workload mixture and
one physical seed.

Adjacent weight-three injections have a diagnostic software reference
and lie outside the SECDED guarantee. [Workload rows](processed/reconstructed_workload_energy.csv) ·
[Mixed comparison](processed/mixed_workload_validation.json) · [Figure](figures/04_reconstructed_workloads.pdf)

## 11. Industrial sustainability data

TSMC reports **345, 431, and 412 kg CO₂e/wafer** for its average
eight-inch category in 2020, 2023, and 2025. The 2025 report gives
**860 kg CO₂e/wafer** for its aggregate N16–N90 category. These
cradle-to-wafer-gate observations retain the reported categories. The
2024 report describes a raw-material inventory update. Water,
renewable electricity, corporate scopes and targets remain separate.
[TSMC 2025 climate chapter, p. 98](https://esg.tsmc.com.tw/en-US/file/public/e-APractitionerofGreenPower_1.pdf) ·
[TSMC 2024 report, p. 116](https://esg.tsmc.com/file/public/2024-TSMC-Sustainability-Report-e.pdf)

imec documents a public, bottom-up fab model from N28 onward. A
compatible legacy inventory remains unavailable. eGRID2023 Rev. 2
supplies average generation rates for upstate New York, the United
States, and MRO East. [imec virtual fab](https://www.imec-int.com/en/press/imec-grants-public-access-virtual-fab-quantifying-environmental-impact-ic-manufacturing) ·
[EPA eGRID](https://www.epa.gov/egrid/summary-data) · [Source registry](sustainability/sources.csv)

## 12. Embodied-carbon model

The wafer model divides the wafer burden by the estimated good die
count. The continuous approximation accounts for geometry, wafer
edge, scribe lanes and yield once. Equal outlines have equal allocated
manufacturing in the fixed-die scenario. Area-proportional attribution
and actual outline growth are distinct models. The reduced ACT Eq. 4/5
test gives **0.4625 kg CO₂e** with explicit hypothetical inputs and an
independent hand calculation. [Model implementation](lifecycle.py) · [ACT](https://doi.org/10.1145/3470496.3527408)

## 13. Operational-carbon model

Apply each interval's deployment grid intensity to the useful operation
energy and disjoint idle energy. Active windows already include their
own clock and leakage. DATE's primary analysis assumes equal zero
incremental idle burden. SRAM uses the measured historical idle logic
power. The changing grid sensitivity is a hypothetical use of observed
factors. [Scenario assumptions](sustainability/scenario_assumptions.yaml)

## 14. Lifecycle-carbon trade-offs

The historical pipeline wins **525/525** fixed-die cells and
**482/525** in each of the two area-cost cases. At one year and 1%
utilization with the US-average grid, mean pipeline-minus-combinational
carbon is **−104.6 mg** for a fixed die, **+234.1 mg** under proportional
allocation, and **+234.0 mg** with marginal growth. This scope combines
the stated wafer proxy with codec operations. The same nominal point
using the new pair's B data and area favors combinational in all three
cases under equal incremental idle. [Scenario summary](processed/scenario_summary.json) ·
[Reconstructed inputs](processed/reconstructed_carbon.csv)

The reconstructed pipeline adds **83.1 mg CO₂e** in the fixed-die
case and about **423.0 mg** with area allocation at that point.
Those values condition on the new B energy, the wafer-category proxy,
and the modeled integration geometry.

## 15. Carbon break-even

With the reference allocation and US-average grid, mean historical
pipeline break-even requires **1.0224 × 10¹⁴ codec pairs**. At 1%
utilization this is **3.24 years**, with a **3.11–3.43 year** range across
five matched seeds. Shared manufacturing and deployment controls
preserve paired correlations. The piecewise engine retains multiple
crossings, ties, and no in-lifetime crossing. [Scenario sample](processed/carbon_break_even.csv) ·
[Break-even figure](figures/02_historical_carbon.pdf)

## 16. Robust architecture selection

The historical DATE minimax choice is the pipeline, the same static
choice as minimum active energy. Allocated-area lifecycle rankings
differ from minimum active energy in **43/525** cells, and from the
reduced ACT area model in **12/525**. The ACT comparison changes the
die geometry approximation. The static pipeline's worst allocated-case
regret is **311.3 mg CO₂e**.

The SRAM grid favors Hsiao in **141/420** cells and Extended Hamming in
**279/420**. For seeds 13 and 23, clean-read preference switches at
**8.00%** and **12.17%** utilization because of idle logic power.
Minimax and minimum-area both choose Extended Hamming, with **595.1 mg**
worst regret versus **999.3 mg** for Hsiao. Fixed manufacturing allows
workload-aware operational selection to reproduce the scenario decisions.
Compatible reliability operands for GREEN Score remain unavailable.
[Rank reversals](processed/ranking_reversal.csv) · [Regret](processed/carbon_regret.csv) ·
[SRAM regions](figures/03_sram_workload_regions.pdf)

Minimizing the worst scoped lifecycle total selects the historical
pipeline in all three DATE grids and Extended Hamming in the SRAM
grid. The enumerated scenarios supply no probabilities for an expected
carbon optimum. [Worst-case totals](processed/worst_case_lifecycle.csv)

## 17. Optimization

Hardware optimization remains deferred. The existing reconstructed pair
provides an observed choice on energy and area. Alternative pipeline
cuts require qualified delayed activity and independent evidence before
a redesign would support an improvement claim. [Optimization status](processed/optimization_candidates.csv)

## 18. Generalization

The reconstruction covers one placement seed and one physical process.
The SRAM evidence uses a separate wrapper and denominator. It illustrates
a different decision boundary. Independent optimized candidates and a
second physical technology remain unavailable. [Held-out status](processed/held_out_validation.csv)

## 19. Negative findings

Historical archives were unavailable after the bounded search. Timing
checks and ps annotation failed qualification. Full routed delay
coverage is open. No SRAM case reaches a 5% scoped lifecycle difference
on the enumerated grid. No physical glitch suppression or calibrated
whole-SRAM lifecycle winner is supported.

## 20. Statistical uncertainty

Physical seeds and independent workloads are the sampling units.
Operations and transitions are observations within a run. The five
historical pairs supply descriptive statistics. Single-seed physical
results carry no population confidence interval. Scenario counts
describe the grid and carry no probability statement. Joint layouts,
wafer year, grid and hypothetical idle variation expose uncertainty.
[Descriptive summary](processed/scenario_summary.json) · [Sensitivity](processed/uncertainty_analysis.csv)

## 21. Industrial relevance

When both designs fit an existing outline, use the measured operation
shares and idle power to compare deployment burdens. Actual outline
growth introduces a manufacturing payback question. Characterize
timing, useful service, active power, idle residency, and yield on the
intended design before transferring a preference.

## 22. Reviewer traceability

The [reviewer matrix](reports/REVIEWER_TRACEABILITY.md) maps the actual
circuit, estimator controls, clarified workload boundaries, SRAM
results, and disclosure of unresolved physical effects to the technical
review themes.

## 23. Reproduction

```powershell
python research/phase2_plus/run_campaign.py --status
python research/phase2/scripts/validate_phase2.py
python -m pytest -q -rs research/phase2_plus/tests research/phase2/tests
python research/phase2_plus/scenarios.py --output tmp/phase2_plus_carbon
python research/phase2_plus/publish_results.py
python research/phase2_plus/make_figures.py
python research/phase2_plus/validate_package.py
```

Publication tables verify external artifact hashes. A03 reproduces
ISCAS via the selectively materialized input snapshot. Root build,
pytest, documentation and artifact outcomes are summarized in
[status](STATUS.md). [Campaign registry](processed/campaign_registry.json)

## 24. Scientific limitations

The power values are tool estimates. Timing slack establishes the
specified analysis boundary. No silicon result, full signoff, calibrated
SKY130 product footprint, complete macro energy, or real-world field
failure rate is available. Transport, packaging, replacement and end
of life lie outside the evaluated boundary. Corporate targets do not
supply future product-wafer values.

## 25. Research decision

**CONDITIONAL.** GO-A remains blocked on an admitted routed delay-aware
reference and independent replication. GO-B is provisional because the
carbon results are conditional and the robust static choices coincide
with simple baselines in these populations. GO-C lacks an admitted
candidate and held-out validation. **The current evidence does not
support a genuinely new publication contribution.** The substantive
next empirical question is whether the observed workload-conditioned
selection boundaries hold across independently controlled physical
implementations and estimators.
