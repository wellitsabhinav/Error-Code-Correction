# Reviewer traceability

This matrix summarizes technical review themes from the established research
work. The supporting artifacts are public evidence. Status is about the
scope of the concern.

| Review theme | Status | Traceable evidence and remaining gap |
|---|---|---|
| 1 • Methodology explanation | PARTIALLY_RESOLVED | [Methods](../paper/methodology.md) define service, estimator, allocation, and feasibility. Independent review of the restricted timing protocol remains open. |
| 1 • Concrete novelty | OPEN | [Prior work](../paper/related_work_matrix.md) covers ACT, GreenChip, circuit-level glitch reduction, and earlier GREENS. Ranking sensitivity is observed and requires independent validation. |
| 1 • Separation of method and implementation | RESOLVED | Frozen estimates, reconstruction, synthetic simulation, and conditional scenarios have distinct identities. [Evidence registry](../processed/README.md) |
| 2 • Existing-tool case study | OPEN | Both parameter and physical rankings change under particular conditions. A new physically validated design capability remains unestablished. |
| 2 • Estimator reference and baselines | PARTIALLY_RESOLVED | The same-netlist A/B comparison and ACT/area/energy baselines are available. Method C is blocked. [Estimator rows](../processed/estimator_comparison.csv) · [Rankings](../processed/ranking_reversal.csv) |
| 2 • Glitch characterization | BLOCKED | Actual delay-aware ECC coverage is unavailable. The combined synthetic test establishes a limited capability. [Protocol](B02_RESTRICTED_PROTOCOL.md) |
| 2 • Error-conditioned workload | PARTIALLY_RESOLVED | Isolated and mixed zero-delay stress traces and independent frozen SRAM operations contribute observations. Delay-aware error-conditioned data and field rates remain unavailable. [Workload rows](../processed/reconstructed_workload_energy.csv) |
| 2 • SRAM relevance and BCH failure | PARTIALLY_RESOLVED | Full sealed SRAM integrated cohort reproduces. BCH meets setup in 0/5 tested seeds. Whole-macro energy and absolute lifecycle burden remain unavailable. [ISCAS cohort](../../../experiments/iscas/README.md) |
| 2 • Technology limits | OPEN | One physical technology and generic wafer proxies. [Technology mapping](../sustainability/technology_mapping.csv) |
| 3 • Reconstructable transformations | PARTIALLY_RESOLVED | Actual source and constraints reused with new output hashes. The earlier physical archive was unavailable. [Reconstruction contract](../physical/contract.json) · [Inventory](A01_RECOVERY.md) |
| 3 • Actual circuit and explanation | PARTIALLY_RESOLVED | [Connected routed gates](../figures/05_routed_xor_cells.pdf) and [OpenSTA power groups](../processed/mechanism_evidence.csv) describe the observed implementation. Full causal treatment is open. |
| 3 • Reproducibility and terminology | PARTIALLY_RESOLVED | A repeatable campaign, fixed deadline, and status tables are present. Whole-repository validation remains limited by sparse checkout omissions. [Reproduction](../README.md) |
| 4 • Pipeline and Hsiao structure | RESOLVED | The historical study retained the exact register stages, decoder echo behavior, and flat versus hierarchical Hsiao logic. [Phase II architecture audit](../../phase2/repository_audit.md) · [Register diagram](../../phase2/figures/01_pipeline_registers.pdf) |
| 4 • Operation denominator | RESOLVED | The standalone codec pair and E5 memory-side unit are explicitly different experiment interfaces. [Data dictionary](../sustainability/data_dictionary.md) |
| 4 • Physical cause of energy change | BLOCKED | Group accounting and matched ground-capacitance activity are available, with unsupported delay-induced causality. [Mechanism rows](../processed/mechanism_evidence.csv) |
| 4 • Practical selection and figures | PARTIALLY_RESOLVED | [Break-even](../figures/02_historical_carbon.pdf) and [SRAM decision regions](../figures/03_sram_workload_regions.pdf) expose deployable decision assumptions. Generalization and ranking against independent implementations remain open. |
