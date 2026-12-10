# Workload, charge storage and deployment carbon across open technology nodes

How do two SECDED implementations with the same protection service compare once the workload, physical timing and operating conditions are specified? GREENS follows that question through eight routed codec layouts, a separate schematic SRAM study, and conditional carbon limits. [Workload contract](contract.json) · [Storage contract](device_contract.json) · [Definitions and derivations](METHOD.md)

## Routed codec results

Extended Hamming and Hsiao each protect 64 payload bits in 72 stored bits, correct any single-bit error and detect every double-bit error. Each implementation has its own codeword layout. The registered interface accepts one request per 10 ns cycle and returns a response one cycle later. See the method for the matrix proof, gate-level check coverage and weight-three aliases. [Service and workload records](workload_results.json)

The eight selected layouts had zero detailed-route markers. All 60 corner-windows met the activity, setup and hold criteria at 10 ns. The 48 new routed waveforms cover encode, clean decode, one-bit correction, two-bit detection and two clocked-idle states. Pin annotation was at least 99.956%. Each active window completed 256 requests. The ASAP7 slow replay reused TT extracted interconnect at 0.63 V and 100 °C. GF180 reached signal timing and power reporting after its [parent power-grid failure](../open_node_ecc_leakage_r1/README.md#failure-records-and-reproduction). Its results remain diagnostic.

| Platform and library condition | Encode energy, pJ | Clean decode, pJ | Balanced operation carbon, g CO₂e |
| --- | ---: | ---: | ---: |
| ASAP7 TT, 0.70 V, 25 °C | 1.038 / 1.019 | 1.192 / 1.175 | 1.273 / 1.252 |
| ASAP7 SS, 0.63 V, 100 °C, TT RC | 0.850 / 0.835 | 0.968 / 0.954 | 1.061 / 1.044 |
| SKY130HD TT, 1.80 V, 25 °C | 34.55 / 34.12 | 37.98 / 37.51 | 46.64 / 45.83 |
| IHP SG13G2 typical, 1.20 V, 25 °C | 36.97 / 37.02 | 40.11 / 40.05 | 50.59 / 50.55 |
| GF180MCU TT, 5.00 V, 25 °C, diagnostic | 648.43 / 667.64 | 768.11 / 780.53 | 784.34 / 809.85 |

Pairs are Extended Hamming / Hsiao. The balanced carbon scenario uses 50% encode and 50% clean decode, five Julian years, 25% active time at 100 MHz, zero-state clocked idle, and 0.349667 kg CO₂e/kWh. Carbon covers electricity for the registered codec and its clocked harness. The deployment table also covers correction and detection workloads, independently varied duty, grid and idle inputs, and matched Pareto sets. Priority comparisons use the exact platform and corner of each row. [Per-window power and timing](workload_results.json) · [Deployment scenarios](deployment_results.json)

For IHP SG13G2 the active energy ties at **55.3% encode requests** in an encode/clean-decode mix. Above that share Extended Hamming uses less active energy. For ASAP7 TT in the balanced scenario, Hsiao can carry **21.0 mg CO₂e** more attributable embodied carbon before its lifetime total ties Extended Hamming. Under an illustrative **10 g CO₂e** cap, Hsiao has a maximum embodied allocation of **8.75 g** in the reference scenario and **6.94 g** across all 24 grid, duty and idle scenarios. Actual embodied and full-lifecycle carbon stay unavailable in the results. [Comparison and allowance tables](deployment_results.json)

## Additional clocks on the same layouts

The 4, 7.5 and 12.5 ns sweep changes the clock period in the SDC while preserving the I/O timing, output load, route and SPEF. At 4 ns on SKY130HD, Hsiao passed setup and hold with **+0.335 ns** setup slack. Extended Hamming passed hold and missed setup by **0.399 ns**. Both ASAP7 codecs passed at 4 ns at TT and SS with fixed TT interconnect, as did both IHP codecs at their nominal corner. GF180 missed setup at 4 and 7.5 ns and remains diagnostic. The energy and carbon table uses the 10 ns workload alone. [Timing sweep results](timing_results.json)

## Device and charge-storage results

The schematic covers a six-transistor SRAM cell with explicit devices, rail voltages and pulse conditions. SKY130 and GF180 use the pinned BSIM4 4.5 cards and ngspice 42 inside Ubuntu WSL. ASAP7 uses the pinned BSIM-CMG 107 SRAM flavors and XyceNF 7.10. The planar cards set gate tunneling switches to zero. The ASAP7 cards enable gate-channel tunneling and GIDL. They leave gate-to-body tunneling and self-heating disabled. Xyce retained the ASAP7 nMOS `EOTACC` range warning. [Pinned deck and solver inputs](device_contract.json) · [BSIM4](https://bsim.berkeley.edu/models/bsim4/) · [ASU ASAP7 predictive kit](https://asap.asu.edu/) · [Published ASAP7 SRAM study](https://ieeexplore.ieee.org/document/8050316)

At ASAP7 TT and 0.70 V, the 50 ps triangular current pulse crossed between **0.680 and 0.684 fC** in hold and **0.336 and 0.338 fC** with the wordline asserted and bitlines clamped. Adding 0.5 fF to each storage node shifted the hold bracket to **1.008–1.016 fC**. The joint SS, 0.63 V and 100 °C case shifted it to **0.398–0.402 fC**. These endpoints were checked at maximum steps of 2 and 1 ps. One-fin pull-down sizing raised the read low-node displacement. The 50 ps hold bracket was timestep-sensitive for that sizing.

At nominal ASAP7 bias, switching off the model's gate-channel branch lowered the simulated rail-plus-bitline hold power by about 6%. Switching off GIDL lowered it by about 75%. Both interventions stayed in the same measured 50 ps bracket at this resolution. These are circuit-model sensitivities. The study keeps the separate isolated-device currents and post-route Liberty power at their own boundaries. [Transient, bias and leakage results](device_results.json) · [Parent isolated-device sweeps](../open_node_ecc_leakage_r1/README.md#asap7-finfet-effects)

At 50 ps in hold, the SKY130 1.8 V schematic bracketed **6.81–6.88 fC** and the GF180 5 V schematic bracketed **80.5–81.0 fC**. The GF180 pulse runs timed out on the Windows-mounted filesystem. A separately identified WSL native-filesystem retry recovered the brackets using the same circuit and solver inputs. SKY130's 200 ps read bracket remained timestep-sensitive. The planar and FinFET schematics use different geometries and voltages. Their charge values describe the declared circuit cases. [Planar and FinFET results](device_results.json) · [GF180 retry](gf180_storage_retry_results.json)

![Post-route operation energy differences and verified schematic hold brackets](study.svg)

## Memory and lifecycle evidence

| Platform | Macro views found in the audit | Remaining operand for a whole-memory comparison |
| --- | --- | --- |
| SKY130HD | SRAM22 256×64 and 256×8 in the historical matched experiment | Qualified macro internal energy under the declared read and write windows |
| IHP SG13G2 | 256×64 and 1024×8 with LEF, GDS, Verilog and typical Liberty containing internal-power groups | A declared matching organization, paired routes and operation-level macro qualification |
| ASAP7 | FakeRAM 256×64 and 512×8 abstract, Liberty and behavioral views in the pinned image | An admitted extracted macro pair with the common service boundary |
| GF180MCU | No compatible pair admitted from the pinned platform inventory | Matching data and check-bit macros and a resolved power-grid setup |

The detached evidence includes the pinned image inventory. The IHP example shows why a macro's views alone cannot supply an energy operand. The 6T study establishes pulse response for particular schematics. Field fault incidence, whole-memory energy, foundry signoff and attributable manufacturing carbon remain unavailable. [Historical SRAM22 evidence boundary](../../experiments/iscas/README.md) · [ASAP7 FakeRAM documentation](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/blob/master/flow/designs/asap7/riscv32i-mock-sram/README.md) · [IHP Open PDK](https://github.com/IHP-GmbH/IHP-Open-PDK)

## Reproduce the tables

Use Python 3.11 or later with the detached `greens-open-node-ppas-evidence.zip` dataset. Its recorded SHA-256 is in [evidence.sha256](evidence.sha256). The checker verifies bytes and reruns the derivations. The dataset contains the sealed parent, workload traces, tool reports, device netlists, measurements, and diagnostic attempts.

```powershell
python campaigns/open_node_ecc_workload_ppas_r1/reproduce_study.py check tmp/greens-open-node-ppas-evidence.zip
```

Measurement regeneration uses the pinned OpenROAD image already installed in WSL, an Icarus Verilog compiler and runtime, the archived parent dataset and the stock compact models. In the Ubuntu 24.04 WSL distribution, run the package setup from the repository root. It extracts the verified packages into the selected workspace directory.

```bash
bash campaigns/open_node_ecc_workload_ppas_r1/setup_ngspice.sh tmp/open_node_bsim4_bootstrap_check
```

The [workload runner](measure_workload.py), [clock sweep](timing_sensitivity.py), and [device runner](measure_cells.py) write new evidence directories. The device runner accepts the bundle's unpacked `devices/models` directory for both `--pdk` and `--cards`, the extracted runtime for `--ngspice`, and the pinned Windows executable for `--xyce`. It can run within WSL with Windows interop enabled. [Xyce executable distribution](https://xyce.sandia.gov/downloads/executables/)
