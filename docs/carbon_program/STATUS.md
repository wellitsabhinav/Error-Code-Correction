# Whole-SRAM carbon study status

The study asks when lifecycle carbon changes the SRAM protection choice at equal useful capacity, protection service, latency and throughput. [Study protocol](../ppas-study.md)

The orientation baseline is `b5896a2`. The earlier codec and ECC-logic study recorded methodology `GO` and publication `NO_GO`. At the reference deployments, minimum active energy, nominal and worst-case lifecycle, and the ACT-style comparator selected the same designs in 138 matched cohort and accounting-model comparisons. Minimum area differed from nominal lifecycle in 54 comparisons. These results cover the earlier evidence boundaries. [Prior decision](../../research/ppas/RESEARCH_DECISION.json) · [Research report](../../research/ppas/PPAS_RESEARCH_REPORT.md)

## Tickets

| Ticket | State | Branch | PR | Open `TODO_SOURCE` IDs | Dependency and next action |
| --- | --- | --- | --- | --- | --- |
| N00 | WAITING APPROVAL | `carbon/N00-orientation` | Pending | — | Review the engine map, inventory schema and N09 handoff before starting the next ticket. |
| N01 | TODO | — | — | — | Draft the whole-SRAM contract after N00 approval. Use verified N09a A1 and A5 in the candidate list when ready. Seek approval of candidates, organizations, macro-energy sources and budget. |
| N02 | TODO | — | — | — | After N00 approval, check the [engine overlaps](ENGINE_MAP.md) and build inventory v1. May run alongside N01. Stop on a parity disagreement. |
| N03 | TODO | — | — | — | After N01 approval, verify and dry-run the smallest SKY130 organization. Obtain approval of runtime before the full run and separate approval for a second stack. |
| N04 | TODO | — | — | — | Extend the workbench physics and preserve existing exports. Coordinate physical order and pattern-specific service with N09. |
| N05 | TODO | — | — | — | Use the N01 contract, N02 inventory, N03 evidence and applicable workbench projections. Apply the pre-registered decision rule and seek approval before freezing results. |
| N06 | TODO | — | — | — | Review the N02 source rows with a human and record unavailable or restricted inputs. |
| N07 | TODO | — | — | — | Freeze the approved analysis inputs and verified source rows. Produce the claim map and reviewer replay. |
| N08 | TODO | — | — | — | Optional. If N03 is on track by 15 February 2027, assess statistical model availability and seek approval of the voltage experiment. |
| N09a | TODO | — | — | — | Start A1 polar-HD registration and A5 interleaved SECDED architectures after N00 approval. Feed verified A1/A5 candidates into N01. Verify A2–A4 for a dated amendment or projected analysis. The separate physical campaign needs contract and dry-run approvals. |
| N09b | TODO | — | — | — | Add OLS, parity with replay, and row/column product codes under their own service contracts. Use projected N05 results if qualified physical records are unavailable. |
| N09c | TODO | — | — | — | Document symbol codes, soft-information decoders and variable-strength scrubbing as catalogue intake. |

Inventory row IDs are assigned in N02. The dash denotes no assigned row IDs. Assess operand availability from the evidence and inventory. [Inventory plan](INVENTORY_README.md) · [Evidence labels](LABELS.md)

## Evidence available for planning

- The registered-codec campaigns retain matched operation and idle energy, extracted timing, and failed or incomplete designs. Device-model charge brackets and terminal currents keep their schematic boundaries. The GF180 power-grid recovery attaches to its own checkpoints, activity and flow. [Family study](../../campaigns/ecc_family_stack_r1/README.md) · [Operation workload study](../../campaigns/open_node_ecc_workload_ppas_r1/README.md) · [Leakage study](../../campaigns/open_node_ecc_leakage_r1/README.md) · [GF180 recovery](../../campaigns/gf180_pdn_recovery_r1/README.md)
- Matched SRAM22 macro views supply geometry and timing. The published integration energy boundary covers ECC and wrapper logic, with macro-internal energy incomplete. The fresh OpenRAM attempt retains its timed-out and uncharacterized status. Apply route, setup and hold independently. [SRAM22](../physical_validation/sram22.md) · [OpenRAM](../physical_validation/openram.md) · [ORFS](../physical_validation/orfs.md) · [Reviewer artifact](../../experiments/iscas/README.md)
- The refoundation source registry and calibration provide provenance, model equations and restricted validation inputs. SKY130 manufacturing carbon remains `BOUND_ONLY` or `PARAMETRIC_EXTRAPOLATION` under the frozen translation. [Refoundation](../../campaigns/iscas_sustainability_extension/green_refoundation_node_aware_carbon/README.md) · [SKY130 translation](../../campaigns/iscas_sustainability_extension/green_refoundation_node_aware_carbon/carbon/validation/SKY130_TRANSLATION_STATUS.md)
- The identity guides separate the code, decoder implementation and deployment architecture. For N09, retain rejected and partial records, bind any reused proof to its exact source, and require an explicit dominance proof for a cross-stratum comparison. [Adding an ECC](../adding-an-ecc.md) · [Identity concepts](../CONCEPTS_AND_IDENTITIES.md) · [ECC catalogue](../ECC_CATALOGUE.md)

## N00 validation

| Check | Result |
| --- | --- |
| `make` | Passed. |
| `make test` | Native checks passed. Python reported 514 passes and two historical working-tree scope failures with the uncommitted N00 docs. |
| `python -m pytest -q` | 753 passed. The same two historical scope checks failed with the uncommitted N00 docs. |
| `python scripts/check_artifact.py` | Passed. |
| `python scripts/check_documentation.py` | Passed. |
| `python scripts/reproduce_iscas.py --check` | Passed. |
| `python web/ppas/build_evidence.py --check` | Passed. |
| `node --test web/ppas/model.test.mjs` | Passed, 10 tests. |
| Focused workbench, feasibility and lifecycle tests | Passed, 35 tests. |
| `python scripts/check_carbon_inventory.py` | Starts at N02. |
| `git diff --check` and frozen-path diff | Passed in the working tree. The branch diff is checked before publication. |

The two historical guards inspect uncommitted paths during their original artifact review. Their clean-commit replay follows the orientation commit. The [engine map](ENGINE_MAP.md) records candidate comparisons for N02 parity tests.
