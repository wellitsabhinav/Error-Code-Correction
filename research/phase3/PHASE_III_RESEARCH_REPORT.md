# GREENS Phase III

## Joint optimization of SECDED matrix, logic graph and implementation

[Campaign contract](../../campaigns/phase3_joint_optimization_r1/contract.json) ·
[Evidence tables](../../campaigns/phase3_joint_optimization_r1/results/) ·
[Prior-art comparisons](PRIOR_ART.md)

## Controlled replication

The new campaign verified and reused the Phase II+ seed-17 routes.
Icarus 13 exactly reproduced both published Method B estimates to
the reported precision. New 100 MHz layouts at seeds 13 and 23 have
distinct normalized instance placements for each architecture. ORFS
logs show where the configured controls reached global placement,
global routing and detailed routing.

| Clock | Seed | Combinational pJ/pair | Pipelined pJ/pair | Route, setup and hold |
|---|---:|---:|---:|---|
| 100 MHz | 13 | 53.344 | 78.939 | Both pass |
| 100 MHz | 17 reused | 52.620 | 79.733 | Both pass |
| 100 MHz | 23 | 52.144 | 79.844 | Both pass |
| 200 MHz | 17 | 53.056 | 80.168 | Both pass |
| 250 MHz | 17 | 52.706 | 81.758 | Both pass |

The 4 ns target came from the prior 10 ns extracted slack. The
comparison implements both layouts again under the new constraint.
Combinational leads at all five settings. The cause of the
historical ranking reversal remains unresolved.
The legacy standalone comparison permits one- and three-interval
latency. Each new optimization comparison matches latency directly.
[Paired results](../../campaigns/phase3_joint_optimization_r1/results/baseline_comparison.csv)

### Single-factor diagnostics

| Seed-17, 100 MHz treatment | Combinational pJ/pair | Pipelined pJ/pair |
|---|---:|---:|
| Automatic outline at 40% core utilization | 52.401 | 76.931 |
| Fixed common 260 × 260 µm die | 53.745 | 78.700 |
| CTS sink-clustering size 16 | 52.620 | 79.733 |
| Global placement seed 13 with routing seeds held at 17 | 53.341 | 78.929 |

All four pairs pass the route, setup and hold gates. The CTS
treatment produces the same modeled energy as the nominal run.
The synthesis-only `-nofsm` diagnostic preserves nominal mapped
cell counts and areas. Changing the ABC area strategy increases
mapped area from 13,345.3 to 16,072.9 µm² for combinational and
from 19,103.3 to 22,112.5 µm² for pipeline. Those two synthesis
treatments supply mapping evidence. The routed diagnostics preserve
the combinational energy lead.
[Mapped diagnostics](../../campaigns/phase3_joint_optimization_r1/results/synthesis_results.csv) ·
[Routed diagnostics](../../campaigns/phase3_joint_optimization_r1/results/baseline_comparison.csv)

## Equal-budget optimization

The initial space contains 32 matrices and 192 distinct
matrix/graph/locator combinations. Four strategies received five
logical mapping evaluations and one route each. Shared outcomes were
cached across methods. The four matrix and graph anchors used the
same synthesis and physical controls. There were 19 distinct
initial mappings and seven distinct seed-17 routes.

| Strategy | Initial finalist | Routed cell area (µm²) | Method B (pJ/pair) | Setup / hold WNS (ns) |
|---|---|---:|---:|---:|
| S1 code first | p3-be1ea2d3e7add507edcf | 16,864.9 | 52.513 | 5.783 / 0.435 |
| S2 switching first | p3-11197ce8538e1aa59e17 | 16,642.2 | 52.479 | 5.497 / 0.436 |
| J1 joint | p3-0ea083ccf3ea96a28c1e | 16,699.8 | 52.640 | 5.582 / 0.440 |
| Equal-budget random | p3-9cce6d8aa7f363f5543a | 16,874.9 | 52.536 | 5.772 / 0.439 |

J1 emits 292 parity and syndrome XORs versus 408 in S1. S2 consumes
0.31% less estimated energy than J1 and occupies 0.35% less routed
cell area. The J1 finalist was among the initial three choices and
neither mapped-feedback proposal became the finalist. The graph
frontier did not establish a physical advantage. Exact graph regret
uses the enumerated 192-item population. Routed regret is measured
against the admitted finite union of promoted designs and controls.
One random seed supplies one strategy run.
[Search history](../../campaigns/phase3_joint_optimization_r1/results/optimization_history.csv) ·
[Budget comparison](../../campaigns/phase3_joint_optimization_r1/results/joint_vs_sequential.csv)

J1 searches the matrix, parity circuit and locator jointly in the
concurrent one-interval service. The physical follow-up applies a
second common utilization setting to each strategy's finalist.
Operand isolation, exclusive sharing, pipeline cuts and retiming
have paired experiments under their own declared service contracts.
The optimization decision covers this bounded evaluation schedule.

The strongest generated prior-art control B5 uses ordinary repeated-XOR
sharing. It leads the initial routed set on all three development
traces. The frozen validation pair compares the S2 finalist with
B5. Uniform seed-13 energy is 52.116 versus 51.566 pJ/pair. Seed-23
energy is 52.202 versus 52.690 pJ/pair. Across the independent
placements and unseen traces, the S2 effect ranges from a 1.07%
increase to a 2.50% reduction. The study therefore finds placement
sensitivity at sub-threshold effect sizes in this pair.
[Held-out comparisons](../../campaigns/phase3_joint_optimization_r1/results/held_out_validation.csv)

The second common floorplan treatment sets core utilization to 40%
for one additional route per strategy. J1 obtains 52.355 pJ/pair.
S1 leads that comparison at 51.551, with S2 at 51.825 and random at
51.631 pJ/pair. Both energy-only and nominal-carbon promotion on the
supplemental five-item shortlist choose the same J1 design and reuse
its existing route. They have the same physical evaluation cost and
return the same feasible solution.
[Budgeted physical controls](../../campaigns/phase3_joint_optimization_r1/results/baseline_comparison.csv)

New matched routes of the existing flat and hierarchical Hsiao
implementations yield 52.320 and 52.907 pJ/pair at 100 MHz,
respectively. Row balancing improves uniform energy by 0.95%
within the base generator. Workload-conditioned assignment slightly
raises uniform energy and lowers it on the correlated and low-HD
traces. Greedy common-subexpression sharing reduces uniform energy
by 1.05% relative to the same row-balanced direct control. These
effects are smaller than the retiming benefit.
[Ablations](../../campaigns/phase3_joint_optimization_r1/results/ablation_results.csv)

## Same-code output retiming

The separate retiming experiment changes only the decoder output cut
of the row-balanced Hsiao control. The receiver registers the eight
syndrome bits and the existing 72-bit raw echo. The locator and
correction logic read those registered operands. At the declared
synchronous interface the change preserves the encoded format,
transaction ordering, valid latency, raw echo and initiation
interval. The correction logic now contributes to clock-to-output
timing.

| Seed-17 result at 100 MHz | Same-code control | Retimed Hsiao |
|---|---:|---:|
| Routed sequential cells | 349 | 290 |
| Routed standard-cell area (µm²) | 16,864.9 | 14,712.9 |
| Setup WNS (ns) | 5.78348 | 5.41136 |
| Hold WNS (ns) | 0.434799 | 0.441616 |
| Uniform Method B (pJ/pair) | 52.513 | 45.547 |
| Correlated Method B (pJ/pair) | 52.036 | 45.119 |
| Low-HD Method B (pJ/pair) | 33.307 | 27.414 |
| Clocked idle Method B (mW) | 2.846 | 2.278 |

The retimed layout reduces area by 12.8%, uniform modeled pair energy
by 13.3%, and quiescent clocked idle power by 20.0%. Both routes meet
setup and hold and have zero detailed-route markers. Direct Method B
annotation exceeds 99.95%. The seed-17 candidate also beats the
51.961 pJ/pair repeated-XOR baseline. This experiment isolates the
register placement effect from the initial J1 search. [Paired results](../../campaigns/phase3_joint_optimization_r1/results/ablation_results.csv) ·
[Generated RTL](../../campaigns/phase3_joint_optimization_r1/rtl/p3-2332bd7829a6d326f096.v)

Clock and sequential groups account for 94.2% of the modeled active
power difference. Routed wirelength falls from 44,381 to 38,339 µm
and the extracted SPEF net-capacitance sum falls from 6.861 to
5.892 pF. The automatic die outline also changes. Method A predicts
54.424 and 47.235 pJ/pair for the same two routed identities.
These measurements support a lower register and clock cost in the
retimed layout. Delay-induced activity remains unresolved.
[Physical metrics](../../campaigns/phase3_joint_optimization_r1/results/physical_results.csv) ·
[Activity metrics](../../campaigns/phase3_joint_optimization_r1/results/energy_results.csv)

Both held-out placements satisfy the same 100 MHz route, setup and
hold gates. The normalized placement hashes distinguish the two
seeds for each architecture. The comparator and retimed circuit had
identical payload sequences, masks and observation windows within
each workload pair.

| Physical seed | Control / retimed cell area (µm²) | Control / retimed uniform energy (pJ/pair) | Uniform reduction | Unseen trace reductions |
|---|---:|---:|---:|---:|
| 13 | 16,811.1 / 14,761.7 | 51.939 / 46.067 | 11.30% | 11.33–14.52% |
| 23 | 16,857.4 / 14,829.2 | 52.433 / 46.714 | 10.91% | 10.93–14.03% |

The three held-out sequences vary payload correlation and inject
synthetic data-bit, check-bit and double-error stress. The concurrent
port contract completes an encoder and a decoder for each pair.
Read/write ratios are evaluated in the separate exclusive cohort.
The paired estimates have two held-out physical samples. Transaction
counts describe simulation windows. [Held-out records](../../campaigns/phase3_joint_optimization_r1/results/held_out_validation.csv)

## Operation-aware architecture and pipeline controls

The exclusive read/write comparison holds the code, request rate
and one-cycle response constant. It changes operand gating and
whether parity generation is shared. The figures below use the
ECC-only exclusive codec operation as the denominator.

| Architecture | Cell area (µm²) | Clean read (pJ/op) | Clean write (pJ/op) | Interleaved mixed (pJ/op) | Clocked idle (mW) |
|---|---:|---:|---:|---:|---:|
| D0 unisolated | 16,607.2 | 51.980 | 51.980 | 64.826 | 2.804 |
| D1 isolated | 17,132.7 | 43.939 | 37.485 | 59.793 | 2.785 |
| E shared | 17,643.2 | 50.552 | 41.407 | 67.015 | 2.854 |

D1 reduces interleaved mixed energy by 7.76% and adds 3.16% area.
Its low-HD alternating read/write trace is an adverse case at
52.490 versus 33.102 pJ/op. The shared parity mux raises the
interleaved energy by 12.08% relative to D1. Data- and check-bit
correction, double-error detection, bursts, asymmetric operation
mixes and idle windows have their own measured rows. The injected
fault frequencies are synthetic stress conditions.
[Operation and idle estimates](../../campaigns/phase3_joint_optimization_r1/figures/operation_and_idle.svg)

Interleaved and blocked traces use the same operations, payloads and
masks. Interleaving raises the measured batch energy by 10.40% for
D0, 22.63% for D1 and 22.57% for E. The isolated-operation mixture
underpredicts interleaved energy by 9.41–18.55%. A single
per-transition coefficient fitted to those two development sequences
reduces absolute error in eight of nine held-out cases. The
unisolated burst error instead grows from 1.94% to 5.04%. The
coefficient summarizes ordering effects in these traces. The
active class terms exclude an estimated steady idle contribution
from their four drain cycles, and the mixture restores its own
disjoint idle and drain cycles.
[Workload and mixture rows](../../campaigns/phase3_joint_optimization_r1/results/workload_results.csv)

The two three-cycle pipeline alternatives both meet 100 MHz. The
syndrome cut gives 73.367 pJ/pair and 23,520.1 µm². The input
cut gives 74.100 pJ/pair and 23,139.7 µm². That comparison keeps
latency and initiation interval fixed. The separate 32-bit
SECDED(39,32) control passes the matrix, RTL and route gates and
gives 27.344 pJ/pair at 100 MHz.
[Architecture controls](../../campaigns/phase3_joint_optimization_r1/results/physical_results.csv)

## SRAM22 macro integration

The two-macro SRAM22 composition retains 256 words of 64 useful
bits in the original canonical Hsiao format. Independently
checking all encoder basis vectors establishes stored-word
compatibility. Both wrapper variants replay all 72 single-bit
and 2,556 double-bit cases with the original macro models. The
first generated adaptation hit an Icarus SystemVerilog identifier
conflict. The corrected adaptation changes that identifier and has
a separate receipt. Staging reproduced the exact recorded hash for
each historical source or view, including the required CRLF bytes
for the affected inputs.

The original-wrapper route has setup slack of +0.298583 ns and
hold slack of −0.00340028 ns. Its power comparison is ineligible.
The write-isolated wrapper has setup and hold slack of +0.503170
and +0.044245 ns. Both routes have zero detailed-route markers.
Maximum-slew violations remain at 75 and 76 for the two layouts.
The isolated case therefore supports this campaign's route and
setup/hold gate and retains explicit DRV limitations.
[SRAM22 timing and admission](../../campaigns/phase3_joint_optimization_r1/results/physical_results.csv)

The admitted wrapper's ECC logic groups give 19.088 pJ per clean
read, 10.995 pJ per clean write, 17.380 pJ per uniform mixed
operation and 0.324 mW clocked idle power. The burst case counts
225 completed accesses across 1,000 cycles and gives 28.129
pJ/access. The scoreboard checks actual reads and writes to the
initialized macros. Direct Method B annotation is 99.94% with
zero unknown bit time. A clean-operation and idle mixture
underpredicts the three unbursty mixed windows by 9.03–18.45% and
the burst window by 2.08%. Physical fault injection is tied off by the
qualified wrapper top. Fault-conditioned evidence for this macro
integration comes from the RTL/model tests. Whole-SRAM energy,
a paired 100 MHz macro energy advantage and full signoff remain
unavailable.
[Counted SRAM22 estimates](../../campaigns/phase3_joint_optimization_r1/results/energy_results.csv)

## Conditional lifecycle result

At nominal deployment, the same-code retiming comparison moves
allocated-area lifecycle carbon from 53.58 to 44.29 g CO₂e, a 17.35%
reduction under the Phase II+ wafer-category and grid assumptions.
The two predeclared manufacturing sensitivities give allocated
reductions of 19.09% and 14.28%. Fixed-parent and marginal-die
scenarios retain the same preference and their relative reductions
range from 1.32% to 4.14%. The shared parent-die manufacturing
burden is included in those denominators. Energy-only selection,
the reduced ACT model and lifecycle scoring favor the retimed
candidate in the principal measured set. These results establish
a conditional benefit of the new hardware under the tested
deployment scenarios. [Separate operational and manufacturing terms](../../campaigns/phase3_joint_optimization_r1/results/lifecycle_carbon.csv)

## Experimental boundary

The tested protection service is SECDED(72,64) over clean words, every
single codeword bit and every distinct double-bit pair. The primary
cohort accepts independent encoder and decoder operands every cycle.
Valid results arrive one rising-edge interval after capture. The raw
decoder echo stays one interval deep. The pipeline control cohort has
a three-interval valid result and the same initiation interval. The
exclusive codec accepts one read or write per cycle. The SRAM22 study
keeps the two fixed macros, word capacity, controls and stored Hsiao
code layout of the qualified parent interface.

Candidate construction starts from systematic `H = [P | I]`. It
includes shortened Extended Hamming, minimum-weight Hsiao, a
row-balanced Hsiao matrix with 27 ones in each of eight rows, other
valid odd-weight subsets, and a workload-conditioned column
assignment. The encoder uses the systematic generator in the specified
external wire order. The same-code basis control applies an invertible
linear transform to the decoder syndrome. Adopting an incompatible
code requires re-encoding existing words.

The architecture variants use balanced parity XOR trees, repeated-pair
sharing, transition-aware DAG construction, and a factored syndrome
locator. The transition feature counts estimated binary events in
the zero-delay graph and weights each event by one plus the graph
fanout. It provides a screening signal. The exclusive study has
unisolated, operand-isolated, and shared-computation versions. The
SRAM22 adaptation isolates the write operand outside enabled writes.
Read syndrome verification remains active.

## Qualification

An independent GF(2) model verifies full rank, the nullspace relation
and distinct nonzero columns. It checks the syndrome for all 72
single-error masks and all 2,556 double-error masks. Linearity makes
the syndrome independent of the encoded payload for each of those
masks. Yosys elaboration exports the generated parity and syndrome
XOR coefficients for independent comparison against the matrix.
SAT checks the locator for arbitrary syndromes and raw payloads. The
sequential miter checks ordering, valid bubbles, initial and in-stream
reset, latency and rate over the complete feed-forward register
horizon. A separate miter proves all-output equivalence at zero
cycle offset between the exact routed retiming RTL and the same-code
control, including arbitrary received words and reset/valid sequences.
The guaranteed error universe remains weights zero through two.
[Formal receipts](../../campaigns/phase3_joint_optimization_r1/results/formal_qualification.csv)

## Tools, power and lifecycle

New physical results use the pinned ORFS image
`sha256:8eff077230b86729f6248b34eeab370e486fa4052d34c60d9067e3e4aa720987`
and SKY130HD TT at 1.8 V and 25 °C. The final route, tool DRC markers,
setup WNS/TNS and hold WNS/TNS have separate gates. Detailed-route
markers provide a router check. Foundry DRC and LVS signoff remain
outside this experiment. Physical timing comes from post-route STA.

Method A propagates primary-port activity in OpenSTA. Method B uses
Icarus 13 zero-delay simulation of the matched final netlist; the
scoreboard counts completed useful transactions and checks values,
flags, ordering and raw echo. The codec observation window excludes six
reset cycles and includes four drain cycles. The SRAM22 window begins
after initializing all 256 addresses and verifying a first read.
The admission checks
compare primary-input signatures, direct annotation before and after
the power calculation, and unknown bit time. The zero-delay results
estimate ECC logic energy under the stated stimulus and physical
identity. The SDF audit conserves delay values and mappings during
unit conversion. The normalized ps synthetic control fails its
edge check and the functional library provides zero specify blocks.
Method C and full delay-aware energy remain unavailable.

Lifecycle applies the original Phase II+ manufacturing and deployment
equations to new admitted energy and area with a separate clocked-idle
operand. The useful rate comes from counted operations over the active
batch window. External idle intervals are disjoint from that window.
The nominal case and two predeclared sensitivity profiles exercise
fixed, allocated and marginal die boundaries with different lifetimes,
utilization, grids and wafer-category proxies. Scenario choices use
EPA eGRID and the recorded TSMC category data with the stated
manufacturing geometry and yield assumptions. The reduced ACT
comparison applies a different area model to the same conditional
operands. [Phase II+ sources](../phase2_plus/sustainability/sources.csv) ·
[EPA eGRID](https://www.epa.gov/egrid/summary-data) ·
[ACT](https://github.com/facebookresearch/ACT)

The manufacturing inventory retains the Phase II+ category and source
identities. The TSMC wafer-category proxy is conditional on the
deployment model. A calibrated SKY130 process inventory remains
unavailable in this comparison. The public imec work informs the
manufacturing-model context. [TSMC reference](https://esg.tsmc.com.tw/en-US/file/public/e-APractitionerofGreenPower_1.pdf) ·
[imec methodology](https://www.imec-int.com/en/expertise/cmos-advanced/sustainable-semiconductor-technologies-and-systems-ssts)

## Research decision and reviewer boundaries

| Decision gate | Outcome |
|---|---|
| GO-1 Hardware | Pass. The retimed layout reduces seed-17 energy by 12.34% against the strongest admitted conventional energy control and area by 10.84% against the smallest admitted conventional area control. |
| GO-2 Joint advantage | No material improvement. S2 leads J1 in the initial budget and S1 leads J1 under the common 40% utilization treatment. |
| GO-3 Carbon-aware selection | No material change in choice. Energy, reduced ACT and conditional lifecycle select the same principal layout. Nominal-carbon promotion reproduces the energy-only shortlist result. |
| GO-4 Independent validation | Pass for the retimed SECDED(72,64) circuit across both held-out physical seeds and the unseen trace pairs. The 32-bit control establishes a separate generator and route result. |

The hardware passes in its declared scope. The tested joint method
receives a publication no-go. The useful result is the paired
physical evidence for same-code register retiming and the qualified
limits of the search. Register movement, XOR sharing and
workload-conditioned matrix selection have established prior art.
[Decision JSON](../../campaigns/phase3_joint_optimization_r1/results/research_decision.json) ·
[Prior art](PRIOR_ART.md)

The prior reviewer themes on a concrete architecture transformation,
useful-operation denominators, formal correctness and physical
replication now have direct experimental evidence. Full routed SDF
annotation, delay-induced glitch claims, foundry signoff, additional
PVT or node generalization, calibrated whole-memory energy and
publication-level novelty remain open. The primary evidence reports
post-route tool estimates in one technology and corner.
[Prior technical reviewer matrix](../phase2_plus/reports/REVIEWER_TRACEABILITY.md)

## Execution and verification

The campaign began at **09:00 IST on November 29, 2026** and kept its
original deadline at **09:00 IST on November 30, 2026**. It ran 46
new physical jobs, with 45 admitted routes and one retained hold
failure. Physical job wall times total 2 h 40 min. There were 26
separate mapping jobs totaling 5 min 50 s. These include 19 initial
search and matrix-control jobs, three supplemental mappings and
four synthesis-factor diagnostics. Integrated route jobs also
execute mapping in their respective flow. Thirty-one distinct
generated RTL identities passed qualification.

Raw artifacts are under `G:/GREEN-ECC-PHY/experiments/phase3`
or `/mnt/g/GREEN-ECC-PHY/experiments/phase3`. Sampled retained
storage peaked at 5.81 GiB (6,233,635,373 bytes) against the 8 GiB
ceiling. The raw volume had 71.14 GiB free at that sample. The worker
bounded its active scratch growth and used a 1 GiB container
temporary mount. An instantaneous temporary peak was unmeasured.
The [manifest](../../campaigns/phase3_joint_optimization_r1/results/manifest.json)
identifies the original deadline and the raw receipts.
The [decision JSON](../../campaigns/phase3_joint_optimization_r1/results/research_decision.json)
contains the peak storage sample.

The focused Phase III suite passed 12 tests with one native Icarus
helper-path skip. The combined campaign suites passed 44 tests and
skipped one Windows symlink case. The Icarus 13 WSL smoke passed.
The final evidence check verified 353 raw receipts against their
recorded hashes and validated all 48 routed records, including the
two reused identities.
The Phase II audit confirmed 189 frozen hashes. The official ISCAS
check confirmed 1,697 sealed entries using the existing selective
snapshot. Native `make` passed. Root `make test`, root pytest,
artifact, documentation and in-place ISCAS checks remain limited
by omitted calibration, evidence and documentation paths in the
sparse checkout.

| Git milestone | Commit |
|---|---|
| Verified Phase II+ parent | [f84a708](https://github.com/wellitsabhinav/Error-Code-Correction/commit/f84a708cfc77ba93065f8cad7291f6f5750ade19) |
| Phase III contract | [46e6af8](https://github.com/wellitsabhinav/Error-Code-Correction/commit/46e6af8651b48615272c871f8c4043179a851ece) |
| Generator and proof harness | [6b98056](https://github.com/wellitsabhinav/Error-Code-Correction/commit/6b980566ff1dab5bfb9760c1a6f8ae3bb3cc356c) |
| Initial routed dataset | [3c01859](https://github.com/wellitsabhinav/Error-Code-Correction/commit/3c01859f3fbabfb3b544221d5a72c723bc4ae0ca) |
| Held-out retiming milestone | [4d3cbe7](https://github.com/wellitsabhinav/Error-Code-Correction/commit/4d3cbe7712f30bafe16899afdd4bc966a2dbda5d) |

## Reproduction

Run from the repository root. Preserve the existing raw-root campaign
receipt when resuming. The campaign uses the original deadline and retains
each completed receipt and each failed or interrupted run.

```powershell
python research/phase3/physical.py preflight
python research/phase3/physical.py status
python research/phase3/physical.py replicate
python research/phase3/campaign.py design --wait-for-physical
python research/phase3/power.py baseline --detail
python research/phase3/power.py generated --watch --group optimization --detail
python research/phase3/continue_campaign.py physical
python research/phase3/continue_campaign.py activity
python research/phase3/sram_power.py
python research/phase3/retiming_equivalence.py
python research/phase3/layout_audit.py
python research/phase3/sdf_probe.py
python research/phase3/publish.py
python research/phase3/make_figures.py
python research/phase3/validate_package.py --verify-raw
python -m pytest -q research/phase3/tests/design_cases.py
```

The two continuation commands can run in separate shells. The physical
command holds the single physical-worker lock while each route executes.
The activity command uses completed physical receipts. Use the matching
individual commands in `retiming_study.py`, `sram_integration.py`, and
`extended_physical.py` to replay a particular gate.
