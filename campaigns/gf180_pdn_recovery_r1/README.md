# GF180 power-grid recovery

The stock GF180 nominal setup left zero resistance on the Via1 through Via4 cut layers. PDNSim found connected metal on VDD and then stopped with `PSM-0021` when it assembled the resistance map. The pinned 5LM/1TM 9K technology LEF assigns **4.5 Ω** to the named single-cut via definitions on all four layers. The opt-in Tcl loads the stock wire settings and applies that value to the cut layers. The pinned ORFS build reads the override through `LAYER_PARASITICS_FILE`. [Recovery contract](contract.json) · [RC overlay](gf180_nominal_rc.tcl) · [OpenROAD layer RC](https://openroad.readthedocs.io/en/latest/main/openroad/est/README.html#set-layer-rc)

Both stock controls and both repaired runs start from the two byte-identified filled checkpoints at GF180MCU 9-track, TT, 5.0 V, 25 °C, seed 17 and 10 ns. The repaired runs complete the original ORFS `6_report` stage with VDD and VSS enabled. The paired controls check the routed DEF, mapped netlist, constraints and SPEF contents apart from its date. This binds the grid correction to the original signal geometry and extraction. The original cross-platform campaign retains its rejected GF180 result. [Previous study](../open_node_ecc_workload_ppas_r1/README.md) · [Stage and workload results](results.json)

The 12 windows qualify for this repaired identity. Each codec ran four active workloads and two clocked-idle states. Both layouts have zero detailed-route markers and positive setup and hold slack. All 12 replayed power totals match the earlier signal-power diagnostics to the reported precision. The largest modeled local supply loss uses the minimum of `VDD − VSS` over matched instance terminals and all six windows.

| Codec | Setup / hold WNS, ns | Largest local supply loss, mV | Encode / clean-decode energy, pJ | Five-year balanced operational carbon, kg CO₂e |
| --- | ---: | ---: | ---: | ---: |
| Extended Hamming | 0.291 / 0.656 | 0.685 | 648.43 / 768.11 | 0.78434 |
| Hsiao | 0.065 / 0.659 | 0.647 | 667.64 / 780.53 | 0.80985 |

In the reference scenario Hsiao would need **25.51 g CO₂e** less attributable embodied carbon to tie Extended Hamming. Both qualify for the reference Pareto set because Hsiao has smaller standard-cell area and Extended Hamming has lower active energy and clocked-idle power. [Power, timing and per-instance grid records](results.json) · [Carbon and Pareto comparisons](deployment_results.json)

## How the physical effects enter

**Transistors and storage.** The SKY130 and GF180 six-transistor SRAM schematics use the pinned BSIM4 4.5 models in ngspice on WSL. Predictive ASAP7 uses BSIM-CMG 107 SRAM devices with explicit fin counts. The compact models supply nonlinear terminal currents and charges. The ASAP7 cards enable gate-channel tunneling and gate-induced drain leakage. The studied planar decks set gate-tunneling switches to zero. The controlled SRAM trials vary voltage, temperature, fin count, capacitance and wordline bias. Integrating the triangular current pulse gives the applied charge, and timestep-refined endpoint trials bracket a storage-state flip. Effects such as process mismatch, ageing and real particle-induced charge collection would require evidence at those boundaries. [Storage equations and device conditions](../open_node_ecc_workload_ppas_r1/METHOD.md#storage-experiments) · [BSIM4](https://bsim.berkeley.edu/models/bsim4/) · [ASAP7](https://asap.asu.edu/)

**Routed ECC and supply.** OpenRCX extracts signal resistance and capacitance into SPEF. OpenSTA uses the routed netlist, constraints, SPEF, corner Liberty and checked VCD activity to estimate internal, switching and leakage power. Setup and hold use the same corner Liberty and extracted signal parasitics. PDNSim uses the window's average power to solve the static power-grid conductance equations at the declared supply voltages. The replay checks connected VDD and VSS and exports local terminal voltages. Its idealized bump sources define the on-die boundary. Dynamic droop, package losses and foundry signoff remain unmeasured. The isolated device simulations supply no field fault incidence or Liberty leakage allocations. [PDNSim documentation](https://openroad.readthedocs.io/en/latest/main/openroad/psm/README.html)

## How sustainability is modeled

Each active window gives energy per completed protection request, `E[j] = P[j] · Δt[j] / N[j]`. A detected uncorrectable word completes a protection request through its status response. For lifetime `T` seconds, utilization `u`, active service rate `r`, workload fractions `w[j]`, and clocked-idle power `P_idle`, the electricity and use-phase carbon are

```text
E_use [J]     = T · (u · r · Σⱼ w[j] E[j] + (1 − u) · P_idle)
C_op [kgCO2e] = (E_use / 3,600,000) · g
```

`g` is grid intensity in kg CO₂e/kWh. The reference case uses five Julian years, 25% active time at 100 MHz, a balanced encode/clean-decode mix, zero-state clocked idle, and the eGRID2023 U.S. factor of 0.349667 kg CO₂e/kWh. The table evaluates four workload mixes and 24 combinations of grid, utilization and idle state for each. [Conditional deployment results](deployment_results.json) · [EPA eGRID](https://www.epa.gov/egrid/summary-data)

The repository's manufacturing models can allocate a matching wafer inventory over good dies or apply the ACT model with area, fabrication electricity, process and material emissions, and yield. This experiment has no matching fabrication inventory or full memory-macro energy. It reports allowable embodied carbon under each cap and the embodied difference that would tie the two codecs' total carbon. Actual manufacturing and whole-memory lifecycle totals remain unavailable. [Lifecycle implementation](../../research/phase2_plus/lifecycle.py) · [ACT](https://doi.org/10.1145/3470496.3527408)

## Reproduce

Use the detached evidence bundle with Python 3.11 or later. It contains both stock controls, prior rejected tool invocations, the corrected final reports, verified waveforms and the paired power-grid results. The recorded SHA-256 binds the bundle. [Archive checksum](evidence.sha256)

```powershell
python campaigns/gf180_pdn_recovery_r1/verify_recovery.py check tmp/gf180-pdn-recovery-evidence.zip
```

The measurement runner accepts the original sealed layout archive and the old raw directory containing `6_1_fill.odb` and `6_1_fill.sdc`. It verifies both checkpoints and creates a new output directory. The bundle retains those same checkpoints for reviewer inspection. [Measurement runner](run_recovery.py) · [Verifier](verify_recovery.py)
