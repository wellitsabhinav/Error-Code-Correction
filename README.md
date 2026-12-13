# GREENS

[![Fast validation](https://github.com/wellitsabhinav/Error-Code-Correction/actions/workflows/fast-ci.yml/badge.svg)](https://github.com/wellitsabhinav/Error-Code-Correction/actions/workflows/fast-ci.yml)
[![Artifact reproduction](https://github.com/wellitsabhinav/Error-Code-Correction/actions/workflows/artifact-reproduction.yml/badge.svg)](https://github.com/wellitsabhinav/Error-Code-Correction/actions/workflows/artifact-reproduction.yml)

GREENS studies how hardware implementation affects the timing and energy of SRAM error correction. Abhinav Choudhary developed GREENS at IIIT-Delhi’s VICAS Lab under Dr. Anuj Grover’s guidance. [Researcher ORCID](https://orcid.org/0009-0001-4892-5438)

## ISCAS reproducibility artifact

**“Evidence-Qualified Reliability–Energy Decision Boundaries for SRAM Protection”** by Abhinav Choudhary and Anuj Grover.

The primary Extended-Hamming and Hsiao SECDED comparison uses one SRAM22 organization at **SKY130HD, TT, 25 °C, 1.8 V, and a 10 ns clock period**. The energy figures are post-route tool estimates for the ECC logic in that configuration. [Experiment conditions and limits](experiments/iscas/README.md)

Four matched seed pairs met routing, setup, hold, and operation-coverage requirements. Hsiao used less energy in **4 of 20** matched seed–operation comparisons. The evaluated BCH(78,64,t=2) implementation met the 10 ns setup constraint in **0 of 5** seeds. The artifact records the reasons for exclusion and links to the underlying reports. [Claim-to-evidence index](experiments/iscas/claims.md)

| Reviewer task | Start here |
|---|---|
| Read the methods, results, and exclusions | [Artifact overview](experiments/iscas/README.md) · [Tables and figure](experiments/iscas/generated/) |
| Check the numbers | [Sparse checkout and reproduction](experiments/iscas/reproduction.md) |
| Package the reproducer and data separately | [Archive export](experiments/iscas/reproduction.md#export-separate-archives) |
| Inspect the matched hardware | [Architecture audit](campaigns/iscas_sustainability_extension/green_v3_2_matched_openram_orfs_validation/ARCHITECTURE_AUDIT.md) · [RTL](campaigns/iscas_sustainability_extension/green_v3_2_matched_openram_orfs_validation/validation/rtl/matched_memory_tops.sv) · [Physical flow configurations](campaigns/iscas_sustainability_extension/green_v3_2_matched_openram_orfs_validation/orfs/) |

From an existing checkout, run `python scripts/reproduce_iscas.py --check`. The check needs Python 3.10–3.12 and the two campaign directories listed in the reproduction guide. [Physical regeneration instructions](experiments/iscas/regeneration.md)

## Cross-platform ECC study

GREENS extends the registered SECDED comparison to ASAP7, SKY130HD, IHP SG13G2 and GF180MCU. The study includes routed timing, operation-specific energy, transistor-level SRAM charge response and conditional deployment carbon. Both GF180 codecs have a separate power-grid recovery with checked workload results. [Cross-platform study](campaigns/open_node_ecc_workload_ppas_r1/README.md) · [GF180 power-grid recovery](campaigns/gf180_pdn_recovery_r1/README.md)

The matched 64-bit study adds shortened BCH and a polar-derived hard-decision decoder alongside Hsiao. It links formal fault coverage, metal-density fill, extracted timing and power, paired SRAM-cell injections, and conditional carbon for the four kits. [Cross-stack ECC study and results](campaigns/ecc_family_stack_r1/README.md)

## Repository map

- Compare routed SRAM protection designs and model lifecycle carbon targets. [PPAS Studio](web/ppas/README.md) · [Study protocol](docs/ppas-study.md)
- Architecture, methods, results, and contributor workflow. [Documentation](docs/README.md)
- Codec and wrapper implementations. [ASIC sources and benches](asic/docs/README_asic.md)
- Original measurements, manifests, and failed or partial runs. [Campaign records](campaigns/) · [ISCAS evidence index](experiments/iscas/evidence/README.md)

<details>
<summary>Other studies and software tools</summary>

[Other hardware studies](docs/results.md#identity-preserving-hardware-study) · [Carbon models](docs/sustainability-model.md) · [Advisory ML](docs/methodology/ml_advisory.md) · [Code generation](codeforge/) · [Polar codes](polar.py) · [Web UI](web/) · [Wizard](ecc_wizard.py)

<!-- BEGIN GENERATED:CURRENT_STATUS -->
**Current regenerated evidence:** 15 mathematical code specifications, 17 encoder/decoder implementations, 17 deployment architectures in the registry, and 15 selectable implementations.

The exact-functional and analytical study has 192 scenarios; 192 have a feasible winner and 0 have none. The evidence gate records 15 passing and 2 rejected implementations. Physical objectives remain null, so no physical winner, physical PPA comparison, or measured adaptive break-even is computable.

Source: [`framework_summary.json`](green_ecc_physical_simulation/multi_ecc_evaluation/framework_summary.json) and [`software_study_summary.json`](green_ecc_physical_simulation/multi_ecc_evaluation/software_study_summary.json).
<!-- END GENERATED:CURRENT_STATUS -->

</details>

## Contributing, citation, and license

Build, validation, and evidence rules. [Contributor guide](CONTRIBUTING.md) · [Repository instructions](AGENTS.md)

Cite GREENS and the evidence used in your analysis. [Citation metadata](CITATION.cff) · [Research outputs](docs/papers.md)

GREENS is MIT licensed. Third-party PDK and macro materials carry their upstream terms. [License](LICENSE)
