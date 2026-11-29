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
| 200 MHz | 17 | 53.056 | 80.17 | Both pass |
| 250 MHz | 17 | 52.71 | 81.76 | Both pass |

The 4 ns target came from the prior 10 ns extracted slack. The
comparison implements both layouts again under the new constraint.
Combinational leads at all five settings. The cause of the
historical ranking reversal remains unresolved.
The legacy standalone comparison permits one- and three-interval
latency. Each new optimization comparison matches latency directly.
[Paired results](../../campaigns/phase3_joint_optimization_r1/results/baseline_comparison.csv)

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
horizon. Unmatched and aliased errors outside weight two lie outside
the SECDED service. [Formal receipts](../../campaigns/phase3_joint_optimization_r1/results/formal_qualification.csv)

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
flags, ordering and raw echo. The observation window excludes six
reset cycles and includes four drain cycles. The admission checks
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

## Reproduction

Run from the repository root. Preserve the existing raw-root campaign
receipt when resuming. The campaign uses the original deadline and retains
each completed receipt and each failed or interrupted run.

```powershell
python research/phase3/physical.py status
python research/phase3/physical.py replicate
python research/phase3/campaign.py design --wait-for-physical
python research/phase3/power.py baseline --detail
python research/phase3/power.py generated --group optimization --detail
python research/phase3/sdf_probe.py
python research/phase3/campaign.py qualify-controls
python research/phase3/campaign.py route-controls --wait-for-physical
python research/phase3/retiming_study.py route --wait
python research/phase3/retiming_study.py power --wait
python research/phase3/retiming_study.py held-out-route --wait
python research/phase3/power.py generated --group architecture-control --detail
python research/phase3/extended_physical.py holdout
python research/phase3/extended_physical.py holdout-power
python research/phase3/extended_physical.py hsiao
python research/phase3/extended_physical.py hsiao-power
python research/phase3/extended_physical.py diagnose
python research/phase3/sram_integration.py
python research/phase3/sram_integration.py --route
python research/phase3/supplemental_search.py --route
python research/phase3/power.py generated --group supplemental-promotion --detail
python research/phase3/publish.py
python research/phase3/make_figures.py
python research/phase3/validate_package.py --verify-raw
python -m pytest -q research/phase3/tests/design_cases.py
```
