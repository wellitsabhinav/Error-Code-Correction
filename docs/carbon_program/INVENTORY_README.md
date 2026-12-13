# Carbon inventory v1

N02 will create `data/carbon_inventory/v1/` and the read-only `scripts/check_carbon_inventory.py` validator. The inventory binds a source to each exogenous value proposed for the study. Quantities computed from existing evidence record the input paths, byte hashes and derivation.

## Files

| File | Records |
| --- | --- |
| `sources.csv` | One entry per stable `source_id`. Record its title or data identity, edition or revision, publisher or producer, stable URL or repository path, source byte hash when using a repository file, and the source's use restrictions. Preserve identifiers and limits for inherited records. |
| `rows.csv` | One observation or unresolved operand per stable `row_id`. Use the fields below. Preserve conflicting observations as separate rows. |
| `index.json` | Inventory version, SHA-256 of the exact bytes of both CSV files, and row counts by status. The validator checks the bindings. |

| Row field | Meaning |
| --- | --- |
| `row_id`, `source_id` | Stable observation identifier and the matching source entry. A pending operand without an identified source may leave `source_id` blank. |
| `locator` | Page, table, figure, or exact repository record or field. Include enough detail to find the denominator, operating conditions and footnotes. |
| `value_as_printed`, `unit` | Reported value or range with the source precision and unit. Preserve approximation qualifiers. Record any conversion in the derivation. |
| `boundary`, `year`, `geography` | System and accounting scope, reporting year, and geography. Keep the declared process, operating point, exclusions and functional denominator in scope. Record values as unavailable if the source omits them. |
| `evidence_label`, `use_restriction` | Source evidence class and allowable uses. Preserve any stricter restrictions on inherited data. |
| `status`, `note` | Use `AVAILABLE` for a transcription with a locator, `TODO_SOURCE` for a missing operand, or `UNRESOLVED` for an ambiguity or conflict. Explain the gap, source context or resolution needed. Cross-reference conflicting row IDs. |
| `verified_by_human` | Boolean review flag, written as `false` by the agent. Only a human sets it to `true`. Availability and source eligibility are separate from review. |

Blank CSV values correspond to `null`. A pending operand leaves the value blank and names the source or measurement needed. Zero is a documented value with the same locator, unit and boundary requirements as any other value. For conflicts, keep each reported value and leave the study's selected operand `null` while the conflict is unresolved. A source note may contain at most one quoted sentence per row.

## Review and use

1. Transcribe the printed value, unit, year and geography with the exact locator. Record fab, technology, characterization method, and exclusions where applicable. Price exclusive stages so an overlapping source is counted once.
2. Carry the original IDs and use restrictions from the frozen source registry and imec calibration into v1. Confirm the reported scopes before proposing any use. The refoundation source retrieval status remains separate from the new human review flag. Advanced-node calibration is for its documented boundary. SKY130 fab use is limited to its translated bounds or scenarios. [Source registry](../../campaigns/iscas_sustainability_extension/green_refoundation_node_aware_carbon/carbon/sources/SOURCE_REGISTRY.csv) · [Current calibration](../../campaigns/iscas_sustainability_extension/green_refoundation_node_aware_carbon/carbon/calibration/IMEC_CURRENT_CALIBRATION.csv) · [Historical calibration](../../campaigns/iscas_sustainability_extension/green_refoundation_node_aware_carbon/carbon/calibration/IMEC_HISTORICAL_CALIBRATION.csv) · [SKY130 translation](../../campaigns/iscas_sustainability_extension/green_refoundation_node_aware_carbon/carbon/validation/SKY130_TRANSLATION_STATUS.md)
3. Give the reviewer the proposed IDs, exact locators and short excerpts. The reviewer checks the value, unit, context, uncertainty and any conflict before setting `verified_by_human`.
4. Check IDs, required fields, statuses, flags, byte hashes and counts with `python scripts/check_carbon_inventory.py` after N02. Record all contributing source IDs and unit conversions in each new derived quantity. Freeze only matched, resolved, human-verified inventory rows on a claim path. [Evidence labels](LABELS.md)

Pending inventory work covers scanner energy and unresolved dose assignments, wafer steps and yield by stack, attribution, bitcell sensitivity, deployment grids, packaging, logistics, replacement and end of life. Physical operands such as macro energy, array current and fault exposure require their declared macro and experiment identities. The legacy calibration files serve compatibility. Study claims require qualified sources or a derivation from bound repository evidence. Synthetic test coefficients belong in fixtures named `SYNTHETIC_*` that defaults cannot reach.
