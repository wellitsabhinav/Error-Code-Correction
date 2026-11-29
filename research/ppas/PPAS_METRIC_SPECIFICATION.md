# GREENS PPAS metric specification

Power, Performance, Area and Sustainability characterize each physically identified ECC implementation. The functional unit and protection contract travel with every row. A design clears PPAS feasibility when it passes conventional physical and service gates and its scoped lifecycle carbon is within the stated budget. The Pareto comparison keeps objectives in their original units. [Study contract](contract.json) · [Evidence manifest](evidence_manifest.json)

## Evidence and functional units

| Cohort | Useful operation | Admission and comparison boundary |
|---|---|---|
| Historical DATE | One simultaneous encode/decode pair | Matched historical extended-Hamming routes and Method A trace estimates, one cohort per seed. A deployment may accept up to three cycles of latency. The original power record supplies the window and completed-pair denominator. |
| Phase II+ reconstruction | One simultaneous encode/decode pair | Seed-17 reconstructed extended-Hamming pair, Method B on the same 1,000-pair clean workload. The same three-cycle service ceiling admits actual one- and three-cycle designs. |
| ISCAS SRAM22 | One SRAM read or write | 256 useful 64-bit words, two SRAM22 macros, single-error correction and double-error detection. Compare the two stored formats as design alternatives. Each seed and operation class is its own cohort. The zero-delay E5 activity covers ECC and wrapper logic. A timing-clean pair and five qualified operation classes, including idle, are required. |
| Phase III retiming | One simultaneous encode/decode pair | Exact same-code retiming pair at each of seeds 13, 17 and 23. One-cycle response, initiation interval one, registered raw echo, and matched Method B workload. |
| Phase III exclusive | One read-side or write-side codec operation | Seed-17 D0, D1 and E, same ordered code and one-cycle exclusive interface with raw echo. Every matched workload retains its own operation count, active trace and window. |
| Phase III SRAM22 | One SRAM access | Separate canonical-code macro wrapper identity. Its write-isolated route supports characterization. The historical control fails hold, leaving the admitted route without a matched peer. |

For all six, the physical technology is SKY130HD at TT, 1.8 V and 25 °C. `ppa_gate` checks completed route and zero router markers, nonnegative signed setup and hold WNS, zero setup and hold violation counts, and nonnegative TNS wherever reported. The clock target is 10 ns at II = 1. The legacy pair cohorts use the inherited three-cycle ceiling and 35,000 µm² standard-cell cap. The remaining cohorts require one cycle and retain their matched downstream constraints. Residual DRVs and signoff coverage retain the source campaign's limitations. Physical admission and the matched activity gate have separate fields. [DATE and reconstruction](../phase2_plus/PHASE_II_PLUS_RESEARCH_REPORT.md) · [ISCAS gates](../../experiments/iscas/README.md) · [Phase III controls](../phase3/PHASE_III_RESEARCH_REPORT.md)

The common candidate population feeds PPA feasibility, Pareto, minimum active energy, minimum area, nominal and robust PPAS, and the reduced ACT-style selection. PPA dominance uses active energy, standard-cell area, latency, useful rate and clocked-idle watts when the modeled deployment uses idle. Timing slacks are constraints. Different seed placements, workloads, interfaces, fault classes and power methods have distinct cohorts. [Budget and policy records](CARBON_BUDGET_BOUNDARIES.csv)

## Metrics and units

| Axis | CSV fields | Interpretation |
|---|---|---|
| Power | `active_energy_j_per_useful_operation`, `active_internal_w`, `active_switching_w`, `active_leakage_w`, `active_total_w`, `clocked_idle_w` | Mean active power per archived window. Energy equals total power × window ÷ completed useful operations. Idle is a separate clocked observation for the same physical identity. |
| Performance | `clock_period_ns`, `clock_frequency_mhz`, `latency_cycles`, `initiation_interval`, `useful_throughput_per_s`, `scheduled_throughput_per_s`, `setup_wns_ns`, `setup_tns_ns`, `hold_wns_ns`, `hold_tns_ns` | Clock frequency is the constrained target. Useful rate comes from `completed_useful_operations/window_s`. Scheduled throughput is a ceiling at the target clock and initiation interval. STA fields are signed post-route tool values. |
| Area | `stdcell_area_um2`, `core_area_um2`, `die_area_um2`, `die_outline_um`, `sequential_cells`, `macro_area_um2` | Die outline is `[x_min,y_min,x_max,y_max]` in µm when the source binds coordinates. Area and cell counts come from the named report. |
| Sustainability | `embodied_kg`, `operational_kg`, `lifecycle_kg`, `carbon_kg_per_billion_useful_operations`, `carbon_margin_kg`, `worst_case_carbon_margin_kg` | kg CO₂e under the declared scenario and boundary. The intensity normalizes the full scoped cost by the modeled useful count. Its functional unit matches the evidence row. |
| Uncertainty | `manufacturing_min_kg`, `manufacturing_max_kg`, `manufacturing_range_kg` and corresponding operational and lifecycle fields | Separate envelopes for each operand across the admitted joint scenario set. The ranges are maximum minus minimum. |

Empty numeric fields encode unavailable or inapplicable values. Some legacy timing reports lack a TNS component. Most source tables lack a routed die outline. An absent sequential-cell class leaves the count blank. Measured zeros are retained. Physical route and activity evidence classes, exact identities, source record keys and available SHA-256 values appear in the metric matrix. The ISCAS seal and the preserved base data remain authoritative. [Metric matrix](PPAS_RESULTS.csv) · [Source qualification](../../docs/evidence-model.md)

## Carbon scenarios

| Source class | Treatment |
|---|---|
| Observed manufacturing reports | Preserve the TSMC source category, inventory boundary, vintage and uncertainty labels. Corporate Scope 1 and 2 totals describe corporate operations. |
| Mature-node wafer-category proxies | The three registered 200 mm category values are 345, 431 and 412 kg CO₂e/wafer for 2020, 2023 and 2025. They are conditional manufacturing inputs for a design physically implemented in SKY130HD. The separate N16–N90 aggregate remains context. |
| Official future targets | TSMC's 2030 corporate targets retain their reported baselines and scopes. They remain context. |
| Published forecasts | Fraunhofer IZM's 2030 manufacturing forecast covers aggregate global emissions. A matching SKY130 manufacturing forecast is unavailable. |
| Explicit hypothetical sensitivity | The existing dense-layout and larger-low-yield geometries exercise die size, usable area, yield and allocation assumptions. Each is evaluated with the nominal wafer and grid. |

The reference case uses an existing five-year deployment and 25% active batch utilization where clocked idle is measured. DATE and reconstructed Phase II+ are evaluated at full activity because idle power is unavailable. The 200 mm proxy, grid intensity and base geometry are defined in the verified source registry and Phase II+ assumptions. Robust results cross all three proxies with the three registered eGRID intensities at fixed duty, lifetime, accounting boundary and nominal geometry. The two alternate geometries are separately labeled sensitivities. Scenario ranges carry no probabilities or calibrated SKY130 prediction. Imec's virtual fab illustrates the finer process, equipment and inventory granularity needed for a manufacturing estimate. [Source registry](../phase2_plus/sustainability/sources.csv) · [Existing assumptions](../phase2_plus/sustainability/scenario_assumptions.yaml) · [TSMC product report](https://esg.tsmc.com.tw/en-US/file/public/e-APractitionerofGreenPower_1.pdf) · [imec methodology](https://www.imec-int.com/en/articles/how-can-we-reduce-environmental-impact-chip-manufacturing) · [Fraunhofer forecast, slide 12](https://www.izm.fraunhofer.de/content/dam/izm/de/documents/News-Events/Events/2025/epd-keynotes/12_Stobbe_Energy%20and%20Carbon_Footprint_HPC.pdf#page=12)

Fixed-die accounting charges a common parent die. Allocated-area accounting charges its share at $A_{\rm eff}=A_{\rm stdcell}/\eta$, converted to mm². Marginal-die accounting charges the enlarged die and additionally reports the increment over the fixed parent. The SRAM macros remain the same in each matched SRAM comparison. The scoped operating term covers the named ECC boundary. [Lifecycle implementation](../phase2_plus/lifecycle.py)

## Carbon feasibility arithmetic

Let $E$ be joules per useful operation, $r$ the observed active-batch useful rate, $P_i$ clocked-idle watts, $u \in [0,1]$ the fraction of deployment time assigned to the active batch, $T$ deployment seconds, and $g$ kg CO₂e/kWh. The active window already includes the archived drain cycles and any internal idle slots. External idle occupies only the remaining deployment time.

$$
N = urT, \qquad C_{\rm op} = \frac{Tg}{3.6\times10^6}\left(urE+(1-u)P_i\right), \qquad
C_{\rm lifecycle} = C_{\rm embodied}+C_{\rm op}.
$$

For budget $B$, $M_C=B-C_{\rm lifecycle}$ and $M_{C,\rm worst}=\min_s(B-C_{{\rm lifecycle},s})=B-\max_s C_{{\rm lifecycle},s}$. Nominal and robust use closed feasibility at zero margin. The nominal allocated-area result appears in the main matrix. Its reference budget is the first nominal entry for that cohort and model. This derived reporting anchor represents a threshold. The budget table enumerates every interval on $B\geq0$ from all nominal and worst-case entry events, including tied entries and the unbounded final interval. The budget moves every margin by the same amount, so varying the budget changes the feasible set while the fixed-deployment carbon ranking stays constant. [Scenario results](CARBON_FEASIBILITY_MATRIX.csv) · [Budget intervals](CARBON_BUDGET_BOUNDARIES.csv)

At fixed other coordinates, the utilization constraint is affine. A positive slope imposes an upper duty bound, a negative slope a lower bound. Robust duty intersects the closed ranges over scenarios and can have an interior feasible band. Maximal lifetime or grid intensity solves $C_{\rm embodied}+kx\leq B$ with $x\geq0$. Zero slope gives either an unbounded limit or infeasibility. The allowable manufacturing burden is $B-\max_s C_{{\rm op},s}$ when nonnegative. In the robust grid ceiling, the trial grid value replaces grid uncertainty while all manufacturing cases remain in scope. Each ceiling moves one variable. With missing idle, full duty can establish a maximum of one when its known cost clears the cap, while the interior stays unavailable. A time-varying intensity or duty schedule requires its own piecewise input and bounds. [Robust ceilings and margins](ROBUST_FEASIBILITY.csv)

Every nominal pairwise duty comparison records the signed cost differences at zero and full utilization when both endpoints are available. Interior ties report the set of lifecycle minima immediately below and above the event, so a suboptimal pair's reversal is visible. Budget rosters obey the same candidate population at every threshold. The reduced ACT comparator uses the same operating term and area boundary with the Phase II+ ACT-style carbon-per-area estimate. [Exact policy records](CARBON_BUDGET_BOUNDARIES.csv) · [ACT reference](https://www.cs.cmu.edu/~18742/papers/Gupta2022.pdf)

## Reproduction

```text
python -m research.ppas.build --check
python -m pytest -q research/ppas/test_feasibility.py
python scripts/reproduce_iscas.py --check
python -m research.ppas.plot --check
```

Run from the repository root with the contract's parent commit available. The build validates source hashes in Git's authorized checkout representation, recomputes the tables and independently checks the energy ledger at the endpoints and inside budget intervals. The focused tests cover positive and negative slopes, an interior robust range, budget ties, zero denominators and missing idle. `--write` refreshes the derived PPAS tables and receipt. The optional SVG can be reproduced with Matplotlib 3.9.2. [Study report](PPAS_RESEARCH_REPORT.md)
