# Reproduce GREENS ISCAS claims from frozen evidence

This workflow checks the reported ISCAS results from retained campaign files. The numerical check uses Python’s standard library.

## Sparse checkout

Use Python 3.10–3.12. The checkout below fetches the reproduction script, reference tables, and the two campaigns used by the check.

```bash
git clone --depth 1 --filter=blob:none --sparse --config core.longpaths=true https://github.com/wellitsabhinav/Error-Code-Correction.git GREENS
cd GREENS
git sparse-checkout set scripts experiments/iscas campaigns/iscas_sustainability_extension/green_v3_2_matched_openram_orfs_validation campaigns/iscas_sustainability_extension/green_v3_3_activity_complete_e5
python scripts/reproduce_iscas.py --check
```

This materializes about 130 MB of tracked files. Git uses the repository attributes for campaign line endings and enables long paths for this clone. Use the full checkout to follow links to other campaigns or run the full repository checks.

## Generate tables and the figure

The figure requires the plotting dependencies. Run from the root.

```bash
python -m venv .venv
# Bash/WSL: source .venv/bin/activate
# PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python scripts/reproduce_iscas.py
```

Equivalent analysis target: `make reproduce-iscas`. To intentionally refresh reviewer derivations after a documented analysis change:

```bash
python scripts/reproduce_iscas.py --output experiments/iscas/generated
```

Frozen campaigns are read-only inputs to this entry point. Its default output is ignored `tmp/reproduce-iscas/`; `experiments/iscas/generated/` intentionally tracks small reviewer derivations. `--check` uses a temporary directory and compares CSV/JSON bytes; SVG styling is excluded from byte comparison because plotting-library versions may differ.

## Export separate archives

A maintainer can export the artifact from an ISCAS sparse checkout or a full checkout. The exporter uses tracked files from the current revision, copies the materialized campaign bytes, and runs the numerical check on the two extracted archives before saving the export.

```bash
python scripts/export_iscas_artifact.py --output tmp/iscas-artifact
```

| File | Contents |
|---|---|
| `greens-iscas-reproducer.zip` | Python reproducer, reference tables, license, and environment requirements |
| `greens-iscas-evidence.zip` | The two complete ISCAS campaign directories, including files from failed and partial runs |
| `SHA256SUMS` | SHA-256 digests of both ZIP files |

Extract both ZIPs into the same empty directory. Then run the check from that directory. The archives record their GREENS source revision and use repository-relative paths.

```bash
python -m zipfile -e tmp/iscas-artifact/greens-iscas-reproducer.zip tmp/iscas-review
python -m zipfile -e tmp/iscas-artifact/greens-iscas-evidence.zip tmp/iscas-review
cd tmp/iscas-review
python scripts/reproduce_iscas.py --check
```

## Expected outputs

| File | Meaning |
|---|---|
| `headline_results.json` | Seeds [13,17,19,23], 4 pairs, 20 cells, 40 records, Hsiao lower 4, BCH feasible 0/5; lifecycle winner null |
| `cohort_admission.csv` | Ten executed runs; explicit setup/hold and operation-completeness reasons |
| `primary_operation_pairs.csv` | 20 matched deltas, units, semantic record IDs, repository-relative source paths |
| `operation_summary.csv` | Five operation summaries over four primary seeds |
| `bch_setup_feasibility.csv` | Five 10 ns BCH setup observations; negative results retained |
| `workload_read_write_slice.csv` | Per-seed weighted energy at clean-read fractions 0–1; other operation weights zero |
| `campaign_conditions.json` | Human-readable scientific population and tool conditions |
| `integrity/` | Automatic input-integrity checks and exact external tool pins |
| `operation_and_workload.svg` | Operation deltas and the two-operation workload slice |

Both commands print `status: PASS` only after checking the v3.3 seal, raw collector/manifest agreement, parent identity, BCH report hashes, energy normalization, matched operation controls, and expected headline counts. Missing or changed evidence yields a nonzero exit and a reason. The 1,697 seal entries are verified evidence files, not independent experiments.

## Interpret the outputs

Negative Hsiao-minus-Extended-Hamming energy favors Hsiao within the ECC-logic boundary. Three of four clean-read cells and one idle cell are negative. Write, correction, and detection cells are positive in this primary cohort. Weighted slices describe operation mixes; they do not infer physical fault rates, memory access distributions, or whole-system energy.

The 46/23 historical aggregate includes six read records from seed 11. Its Hsiao hold failure and incomplete idle/write activity exclude that pair from primary decisions. The historical setup-only `timing_feasible` flag is preserved.

## Additional inexpensive checks

Run these from a full checkout with the repository dependencies installed.

```bash
python scripts/check_artifact.py
python -m pytest -q tests/python/test_iscas_reproduction.py
```

The full software/native contract is in [CONTRIBUTING.md](../../CONTRIBUTING.md). [Physical regeneration](regeneration.md) needs a new campaign identity and pinned environment. Do not run frozen `build_campaign.py` as a reviewer shortcut: it writes inside the campaign.

For a hash mismatch, confirm clone attributes and the authorized restoration helper. If bytes still disagree, stop and report the mismatch; never change the declared hash to force a pass. [Environment](../../docs/reproduction/environment.md) · [Troubleshooting](../../docs/TROUBLESHOOTING.md)
