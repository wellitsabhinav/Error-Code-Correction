# Carbon study evidence labels

Use the existing [refoundation `EvidenceLabel` values](../../campaigns/iscas_sustainability_extension/green_refoundation_node_aware_carbon/carbon/model/semiconductor_carbon.py) and the [Studio record and admission states](../../web/ppas/README.md#add-a-design-cohort). The order below is for derived quantities in this study. The refoundation enum supplies the names. Scope and qualification still come from the producer. [Repository evidence model](../evidence-model.md)

## Order within an eligible boundary

Read from weakest to strongest. Labels at the same level retain their individual use restrictions. When peers contribute to one result, record their source labels and limits in the derivation and use the label that covers the narrowest supported result. If the shared boundary cannot be established, the result is blocked.

| Level | Label | Supported interpretation |
| --- | --- | --- |
| Unqualified | `NOT_QUALIFIED` | Unavailable or outside the admitted evidence for the requested quantity. |
| Assumption | `SCENARIO_ONLY` | A declared hypothetical input or scenario result. |
| Bound or sensitivity | `BOUND_ONLY`, `PARAMETRIC_UNCERTAIN`, `PARAMETRIC_EXTRAPOLATION` | A scoped bound, an uncertain parameter, or a model outside its calibrated domain. Keep the documented interval and method. |
| Translated | `TECHNOLOGY_TRANSLATED_SCENARIO` | A technology translation with its mapping assumptions and original input scope. |
| Calibrated | `MODEL_CALIBRATED_TO_<POINT>`, `IMEC_CALIBRATED_ADVANCED_NODE`, `SOURCE_CALIBRATED` | A result tied to a named measured point or documented source calibration. Keep the operating range, process and inventory scope. |
| Cross-checked | `CROSS_MODEL_VALIDATED` | Agreement with an independent matched calculation over the tested boundary. |
| Directly observed within scope | `MEASURED_COMPUTE_TIME`, `MEASURED_<PDK>_GEOMETRY_ONLY`, `MEASURED_SKY130_PHYSICAL` | Elapsed compute time, geometry bound to the named PDK and views, or a physical result within the frozen SKY130 artifact's declared boundary. Identify simulator or post-route tool estimates explicitly. Silicon measurements require their own measurement provenance. |

The additive labels are `SCENARIO_ONLY`, `MEASURED_COMPUTE_TIME`, `MEASURED_<PDK>_GEOMETRY_ONLY`, and `MODEL_CALIBRATED_TO_<POINT>`. Substitute a declared PDK identifier or a stable calibration reference for the placeholder and include the matching source and condition. A geometry receipt qualifies dimensions within its scope. Array power and manufacturing inputs require their own evidence. Advanced-node calibration retains its original restrictions when used to validate model structure. [SKY130 translation](../../campaigns/iscas_sustainability_extension/green_refoundation_node_aware_carbon/carbon/validation/SKY130_TRANSLATION_STATUS.md)

## Quantity and admission fields

New study records carry `value`, `unit`, `low`, `high`, `evidence_label`, `source_ids`, `derivation`, and `status` for each emitted quantity. Use the same unit for a value and its bounds. An unavailable value or endpoint is `null`. A partial sum names every absent stage and carries the weakest label of its included operands. A complete total requires every stage in scope. A source conflict leaves the affected operand unavailable pending resolution.

Check identity, functional unit, boundary, source eligibility and admission before deriving a value. Propagate the weakest participating label and retain all source IDs and restrictions in the derivation. Numerical agreement, normalization and robustness analysis preserve the input evidence level. Sensitivity envelopes describe a declared range of scenarios. Statistical intervals require a stated probability model or sampling basis.

Studio imports are source-declared. `qualifiedSource` and `activityQualified` record source admission and activity qualification. Route completion, setup slack and hold slack have separate gates. Those fields and the inventory's human-verification flag answer separate questions from evidence strength. Existing Studio data and exports retain their field meanings. [Inventory verification](INVENTORY_README.md)
