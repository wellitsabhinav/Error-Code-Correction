# Phase III result tables

Empty CSV values denote unavailable measurements or fields outside the
row's scope. JSON arrays and objects inside CSV cells preserve ordered
positions, activity counts and hashes. The manifest identifies each
published table and each raw producer receipt relative to the campaign
raw root.

| Evidence | Tables |
|---|---|
| Exact code, wire layout and RTL identity | [Candidate registry](candidate_registry.csv), [matrix properties](matrix_properties.csv), [formal qualification](formal_qualification.csv) |
| Screening and implementation | [Graph features](graph_features.csv), [mapped synthesis](synthesis_results.csv), [route and STA](physical_results.csv) |
| Activity-qualified estimates | [Active energy](energy_results.csv), [idle power](idle_power_results.csv), [workloads and mixture residuals](workload_results.csv) |
| Search and controls | [Optimization history](optimization_history.csv), [baselines](baseline_comparison.csv), [equal budgets](joint_vs_sequential.csv), [ablations](ablation_results.csv) |
| Independent and conditional results | [Held-out pairs](held_out_validation.csv), [lifecycle scenarios](lifecycle_carbon.csv), [routed frontier](pareto_frontier.csv), [research decision](research_decision.json) |

Method A uses primary activity propagation. Method B uses zero-delay
routed internal activity. Method C retains an unavailable row. The
concurrent codec unit is one completed encode/decode pair. The
exclusive codec unit is one completed read or write. SRAM22 uses the
same operation denominator within its own physical macro cohort.

The initial optimization history reports logical budgets. A physical
mapping or route reused by two strategies remains one producer
identity. The paired table uses a positive percentage for an
improvement over its named reference. Comparative active energy also
requires matching logical workload hashes.

The result directory validates without raw artifacts. The raw
verification option additionally checks the preserved producer
receipts and their files.

    python research/phase3/validate_package.py
    python research/phase3/validate_package.py --verify-raw
