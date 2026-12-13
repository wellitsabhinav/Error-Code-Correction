# GREENS PPAS Studio

Choose a stack and matched evidence population. Compare stored bits, routed area, signed setup and hold slack, operation energy, and use-phase CO₂e. Use **Carbon budget** to record fabrication and downstream assumptions per design, and **ECC coverage** to inspect variants and their protection obligations. [Research protocol and schedule](../../docs/ppas-study.md)

From the repository root, run:

```console
python -m http.server 8787 --bind 127.0.0.1 --directory web/ppas
```

Open [the local studio](http://127.0.0.1:8787/) in a current browser. The application is static. Imported records and edited assumptions stay in the browser session. Export a scenario to preserve its cohort, inputs and results, then import that JSON to resume. A blank inventory value means unavailable. Enter zero only for a documented zero within the declared scope.

Recompute an export without a browser. The evaluator reads the cohort and inputs, and emits fresh results and decision groups as JSON.

```console
node web/ppas/evaluate.mjs greens-ppas-scenario.json
```

## Reproduce the evidence

```console
python scripts/reproduce_iscas.py --check
python web/ppas/build_evidence.py --check
node --test web/ppas/model.test.mjs
```

Run `python web/ppas/build_evidence.py` to regenerate the browser projection from the tracked outputs. The projection links to the original candidate records and records file digests, clocks, conditions and identity metadata. Each imported result is source-declared. The structural checks verify units and admissibility fields. Independent validation of the underlying files is part of the designer's evidence package.

## Add a design cohort

Download **Evidence template** from **ECC coverage**. Attach a new cohort to the studio with **Import evidence**. Set `boundary` to `registered-codec`, `sram22-ecc-logic` or `whole-sram`. For `whole-sram`, enter a matched depth and macro organization, and use activity energy and idle power for the entire SRAM boundary. Fix shared technology, PVT, tool, clock, workload, useful capacity, latency and rate at the cohort level. Record the evidence file, its SHA-256 and the exact identities for each candidate. Match `service` only for designs with equivalent required output obligations. Add extra candidate records for additional variants. Keep unavailable measurements as explicit `null`.

| Field | Meaning |
| --- | --- |
| `payloadBits`, `storedBits`, `depthWords` | Useful bits per request, encoded bits per request, usable SRAM words |
| `clockNs`, `requestMHz`, `latencyCycles` | Characterized clock period, active completed requests per microsecond, shared response latency in cycles or `null` |
| `maxLatencyCycles`, candidate `latencyCycles`, `initiationIntervalCycles` | Optional contract for variants with unequal response timing. A variant must meet the response limit and sustain the common measured rate. |
| `routePassed`, `routeMarkers`, `setupNs`, `holdNs`, `holdViolations` | Completed route, final reported route markers, signed setup and hold WNS in ns, hold violation count |
| `qualifiedSource`, `activityQualified` | Source cohort admitted the candidate, and matched operation/idle activity passed its declared checks |
| `areaUm2` | Standard-cell area in µm² within the declared evidence boundary |
| `energyJ` | Joules per completed write/encode, clean read/decode, corrected one-bit event and declared two-bit event |
| `idleW` | Watts at measured zero-data and patterned-data clocked idle anchors |
| `source`, `sha256`, `identity` | Evidence path or URL, byte digest, and RTL, macro, flow, activity and report identities |

Carbon stages use kg CO₂e per processed wafer through sort and g CO₂e per functional unit after allocation. Enter a provenance reference describing the fab, process, year, source and coverage. The studio uses the candidate's gross dies, yield and attributable SRAM share to allocate each wafer stage. Enter the cap and individual stage targets in g CO₂e per unit. The application computes a whole-SRAM lifecycle scenario when all stages and matched whole-SRAM use are available. The bundled evidence supplies registered codec or ECC-logic use scenarios and conditional carbon allowances. [Formulas and data boundaries](../../docs/ppas-study.md#carbon-model-and-targets)

## SRAM workbench

Select a port contract, payload and codeword size, depth, bank count and address mapping. The planner supports packed codewords, parity sidecars, contiguous and interleaved banks, and replicated single-port read arrays with a coherent broadcast write. For each lane it calculates `ceil(lane bits / macro width) × ceil(bank words / macro depth) × banks × replicas`. The summed LEF footprint and unused bit slots describe the proposed macro tiling. Physical placement, simultaneous access, protocol and fault adjacency require their own verification.

The bundled 256×64 and 256×8 single-port SRAM22 views retain their matched SKY130HD LEF, Liberty and derived GDS hashes. A 256×72 sidecar uses one of each, about 0.26033 mm² of macro footprint. A 256×78 sidecar with the same views uses a second 8-bit macro and leaves 512 bits unused. To add a 1R1W, 2RW or alternate compiler macro, provide its own matching views and a JSON spec with `id`, `label`, `stack`, `cell`, `ports`, `depth` and `width`. See the [SRAM22 provenance](../../docs/physical_validation/sram22.md) and [OpenRAM workflow](../../docs/physical_validation/openram.md).

```console
python web/ppas/workbench.py macro --spec macro.json --lef macro.lef --liberty macro_tt.lib --gds macro.gds --out tmp/macro-design-a
python web/ppas/workbench.py timing --top memory_top --netlist routed.v --liberty stdcells.lib --liberty macro_tt.lib --sdc routed.sdc --spef routed.spef --out tmp/timing-design-a
python web/ppas/workbench.py formal --top memory_properties --rtl memory.sv --rtl memory_properties.sv --depth 8 --out tmp/formal-design-a
```

Open each `receipt.json` with **SRAM workbench → Load receipt**. Macro binding checks LEF geometry and Liberty cell names, and records any supplied GDS digest. Port behavior comes from the compiler contract and RTL. The timing runner invokes OpenSTA on the supplied extracted netlist and records clocks, constrained paths, signed setup and hold, the input hashes and log. Use self-contained SDC and source files, and label the run with `--condition`. The formal runner invokes Yosys SAT on explicit harness assertions. Omit `--depth` for combinational SAT and use a positive depth for bounded sequential checks. The assertion harness defines the payload, fault mask, reset and transaction obligations under proof. Failed traces stay in the receipt directory. Source-declared proofs and STA are separate from a matched workload/cohort admission.

The [Hsiao property harness](examples/hsiao_properties.sv) binds the repository's encoder, syndrome and decoder. It states clean response, single-bit correction and double-error rejection obligations over arbitrary payloads in the combinational interface. Use `--param FAULT_SET=0`, `1`, or `2` to budget each weight separately. Receipt status records which proof completed. Registered latency and reset require their own harness.

Use `--tool` for an explicit engine path and `--timeout` for its run budget. On Windows, `--wsl DISTRO --tool /path/to/sta` launches in an installed WSL toolchain. Each invocation needs a new `--out` directory so previous inputs, scripts and negative results remain inspectable.

## Characterize carbon from the selected node

Choose the native compact-model condition for ASAP7, SKY130HD, IHP SG13G2 or GF180MCU. Supply matched extraction or model references plus capacitance, recharge swings, charge counts, active leakage, idle current, peripheral energy and request rate. Each charge event uses `VDD × C × ΔV`. Wordline and full-swing logic set `ΔV = VDD`, and bitlines use the declared partial swing. Active leakage uses `VDD × I_active / request rate` in J/request, and idle uses `VDD × I_idle` in W. Keep the measured or modeled activity and array operands at the selected condition. The single-cell schematic reference has a different boundary from array current. The deployment model applies the workload panel's duty, lifetime and grid.

Use **Process recipe template** to enter exclusive fabrication steps for the same profile and named fab process. Each step declares `electricity` in kWh/wafer, `grid` in kg CO₂e/kWh, and `gases`, `materials` and `other` in kg CO₂e/wafer. The engine allocates the substrate, FEOL, BEOL and sort stages using gross dies, good-die yield and SRAM share. Incomplete recipes show any modeled step contributions and leave the fabrication total unavailable. The design use model and process inventory report separate totals with their stated coverage.

```console
node web/ppas/characterize.mjs greens-node-characterization.json
```

The browser export carries the node profile ID and supplied circuit, deployment and recipe inputs for independent replay. [Native storage conditions](../../campaigns/open_node_ecc_workload_ppas_r1/METHOD.md#storage-experiments) · [IHP and cross-stack device evidence](../../campaigns/ecc_family_stack_r1/README.md#device-physics-and-interleaving)

### Bit interleaving and mux dependence

In the modeled topology, `m` column-mux words share a physical row. With `n` protected bits, the array uses `ceil(words per bank / m)` physical rows and `n × m` columns per bank. Each `d`-way group stripes adjacent physical columns across its `d` codewords, with `d` dividing `m`. The model maps a contiguous interval of columns into an exact per-word weight histogram. Correction, detection and outside-guarantee counts use the declared ECC contract for those masks. Bank address interleaving and physical bit adjacency have separate mappings.

The workbench compares the 1:1 array and selected mux using identical declared node operands. `C_WL = columns × c_WL,column` and `C_BL = rows × c_BL,row + c_BL,fixed`. The precharge policy chooses which columns consume recharge energy. A binary tree uses `log2(m)` stages and `(m − 1) × n` 2:1 mux elements per bank. The displayed delay is `log2(m) × ln(2) × R_stage × C_load`, and area sums bitcell and mux footprints. `VDD × (C_WL × VDD + N_precharged × C_BL × ΔV_BL)` gives one modeled access's WL/BL charging energy. The use calculation prices that component at the declared rate, duty, lifetime and grid. Layout and characterization supply the actual circuit values. Fabrication totals still require the matching physical footprint, yield and process inventory. The characterization export includes the same mux inputs for replay.
