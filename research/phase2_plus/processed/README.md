# Evidence tables

Each experiment result retains its service, physical and workload identity,
unit and admission state. Unavailable values are empty in CSV and null in
JSON. The external checkpoint binds the raw files to attempt and artifact
SHA-256 references. The deterministic publication command verifies those
references before deriving these tables.

| Evidence class | Use in this package |
|---|---|
| HISTORICAL_VALIDATED_ESTIMATE | Frozen DATE and original ISCAS tool estimates |
| NEW_PHYSICAL_TOOL_ESTIMATE | Reconstructed route, timing, power and scoped proxies |
| QUALIFIED_ZERO_DELAY_SIMULATION | Scoreboard and activity observations on the reconstructed netlists |
| QUALIFIED_DELAY_AWARE_SIMULATION | Unavailable for routed ECC |
| SYNTHETIC_QUALIFICATION_RESULT | Controlled Icarus arcs, hazards, and capture |
| FUNCTIONAL_TEST_RESULT | Testbench and software-reference boundary checks |
| FORMAL_PROOF_RESULT | Historical references only |
| INDUSTRY_REPORTED_DATA | Public wafer category and context disclosures |
| ACADEMIC_MODEL_ESTIMATE | ACT model and the analytical example |
| CONDITIONAL_CARBON_SCENARIO | Scenario totals and equal-service choices |
| HYPOTHETICAL_SENSITIVITY | Explicit layout, idle and time-varying grid changes |
| UNAVAILABLE | Blocked production and missing measurements |

`lifecycle_carbon.csv`, `architecture_selection.csv` and associated component
tables retain the US-average representative slices for inspection. The
complete 1,995-cell input grid and raw-derived results are available through
`scenarios.py` and the campaign's carbon gate. `carbon_input_manifest.json`
hashes the complete generated data and the frozen operands used for it.
`ranking_reversal.csv` and `carbon_regret.csv` summarize the full grids.
`processed/operation_conditioned_energy.csv` is the frozen SRAM derived
population. `reconstructed_workload_energy.csv` is the new standalone pair.
