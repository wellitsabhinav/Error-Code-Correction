# Phase II+ execution status

**GREENS-PHASE2-PLUS-R1 · CONDITIONAL**

| Gate | Status | Evidence |
|---|---|---|
| A00 | Completed | 189 baseline hashes verified. The 13 Phase II tests pass with one host symlink skip. |
| A01 | Completed search | Two original DATE archives unavailable. Historical manifests preserved. |
| A02 | Completed | New matched seed-17 routes, setup/hold and 100 MHz estimates. |
| A03 | Completed | Existing ISCAS check passed on a bounded snapshot of 1,697 sealed files. |
| B01 | Historical attempts retained | The first workflow lost fixture paths. The retry retained four passing upstream cases and a local parser-import failure. |
| B01-EXT and B01-COMB | Completed synthetic qualification | 4/4 Icarus upstream gold cases pass. Five combined ns arcs pass. Dynamic checks and ps conversion failed. |
| B02-ZERO | Completed | 1,000 clean pairs per design and matched A/B power with >99.95% B direct pins. |
| B03, B04 delay causality | Blocked | Per-instance routed timing models and complete delay/check qualification remain open. |
| B05-ZERO | Completed | 26/26 admitted workload points on the new routes. |
| C01–C07 | Completed | 1,575 historical standalone and 420 SRAM conditional scenario cells. |
| C09 and D00–D04 | Completed analysis | New pair nominal carbon, comparative baselines, and scenario-minimax decisions. |
| D05–D06 | Deferred | A qualified independent hardware optimization opportunity has not been established. |

Deadline **2026-11-29 20:00:31 IST**, based on the original
**2026-11-28 20:00:31 IST** initialization. At the 08:35 IST verification
on 2026-11-29, approximately **11 hours 25 minutes** remained. The checked
workers had completed. The live state reports exact remaining time,
coordinator phase, and current checkout and upstream commits.

| Storage | Initialization | Final sample |
|---|---:|---:|
| C: free | 26.07 GiB | 25.92 GiB |
| G: free | 77.58 GiB | 76.97 GiB |
| Campaign files on G: | 0 bytes | 653,941,850 bytes (623.6 MiB) |

The final campaign-file sample is the largest observed retained footprint.
Instantaneous temporary/container-overlay peak remains unmeasured.
Filesystem free space includes other host activity. The campaign registry
keeps per-attempt samples and the verified artifact receipts.

The last verified pushed implementation milestone before packaging was on
`research/phase2-delay-characterization`. Fresh local and tracking refs are
available through `--status`. [Implementation milestone](https://github.com/wellitsabhinav/Error-Code-Correction/commit/9b76dc9777ee79b33c50a326cfdbaf27c28848f0)

## Validation

- Native `make` passed.
- Focused Phase II and Phase II+ tests passed with **43 passed, 1 skipped**.
  The skip is the existing Windows symlink privilege case.
- The Phase II validator passed with **189 baseline hashes unchanged**.
- Root `make test` stopped at the omitted calibration provenance.
  Root pytest encountered **31 collection errors** in the sparse checkout.
  The root artifact and documentation checks encountered missing
  references and generated inputs.
- Root `reproduce_iscas.py --check` encountered a missing campaign import.
  The same command passed from the selective sealed snapshot and
  verified 1,697 files.
- All five publication PDFs were rendered and visually reviewed.
- Package validation checked 31 derived files and 10 vector figures.

## Remaining scientific gate

Full routed SDF model coverage and dynamic timing remain unqualified.
Method C discrepancies, causal glitch evidence, and a calibrated
whole-SRAM lifecycle winner remain unavailable. The current results
support conditional decisions. Publication novelty remains unestablished.

```powershell
python research/phase2_plus/run_campaign.py --status
python research/phase2_plus/run_campaign.py --resume
python research/phase2_plus/scenarios.py --output tmp/phase2_plus_carbon
```

The resume command verifies completed output hashes and runs eligible
pending work within the original deadline. Production delayed activity
requires the evidence and approval in the [restricted protocol](reports/B02_RESTRICTED_PROTOCOL.md).
