# GREENS PPAS Studio

Choose a stack and matched evidence population. Compare stored bits, routed area, signed setup and hold slack, operation energy, and use-phase CO₂e. Use **Carbon budget** to record fabrication and downstream assumptions per design, and **ECC coverage** to inspect variants and their protection obligations. [Research protocol and schedule](../../docs/ppas-study.md)

From the repository root, run:

```console
python -m http.server 8787 --bind 127.0.0.1 --directory web/ppas
```

Open [the local studio](http://127.0.0.1:8787/) in a current browser. The application is static. Imported records and edited assumptions stay in the browser session. Export a scenario to preserve its cohort, inputs and results, then import that JSON to resume. A blank inventory value means unavailable. Enter zero only for a documented zero within the declared scope.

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
| `routePassed`, `routeMarkers`, `setupNs`, `holdNs`, `holdViolations` | Completed route, final reported route markers, signed setup and hold WNS in ns, hold violation count |
| `qualifiedSource`, `activityQualified` | Source cohort admitted the candidate, and matched operation/idle activity passed its declared checks |
| `areaUm2` | Standard-cell area in µm² within the declared evidence boundary |
| `energyJ` | Joules per completed write/encode, clean read/decode, corrected one-bit event and declared two-bit event |
| `idleW` | Watts at measured zero-data and patterned-data clocked idle anchors |
| `source`, `sha256`, `identity` | Evidence path or URL, byte digest, and RTL, macro, flow, activity and report identities |

Carbon stages use kg CO₂e per processed wafer through sort and g CO₂e per functional unit after allocation. Enter a provenance reference describing the fab, process, year, source and coverage. The studio uses the candidate's gross dies, yield and attributable SRAM share to allocate each wafer stage. Enter the cap and individual stage targets in g CO₂e per unit. The application computes a whole-SRAM lifecycle scenario when all stages and matched whole-SRAM use are available. The bundled evidence supplies registered codec or ECC-logic use scenarios and conditional carbon allowances. [Formulas and data boundaries](../../docs/ppas-study.md#carbon-model-and-targets)
