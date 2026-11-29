# GREENS SRAM22 memory-state reuse

**NO-GO at the feasibility gate.** The existing SRAM22 wrappers already decode from the macro read outputs and have zero soft decoder register bits to remove. The Phase III standalone saving depended on its required raw-codeword echo. Reusing the live macro output with a delayed syndrome also breaks transaction alignment on consecutive reads. The gate ended with zero new physical jobs. SCCOI is permanently closed within its Phase IV-N1 code, mapping, service and workload scope. [Contract](contract.json) · [Feasibility receipt](manifest.json) · [Phase IV-N1 decision](../../research/phase4_n1/RESULTS.md)

## Register dependency audit

`p3-2332bd7829a6d326f096` and its exact comparator `p3-be1ea2d3e7add507edcf` share the same parity, syndrome and correction RTL and ordered code `code-03cfced384d476868a1d`. Their inherited all-output equivalence checks the original standalone interface at zero cycle offset, including reset, valid and the raw echo. In both, an operand captured at edge E produces the corresponding valid response after E+1. The standalone registers update on every nonreset edge, including invalid cycles. Synchronous active-low reset clears them. [Retimed RTL](../phase3_joint_optimization_r1/rtl/p3-2332bd7829a6d326f096.v) · [Exact comparator identity](../phase3_joint_optimization_r1/results/candidate_registry.csv) · [Equivalence receipt index](../phase3_joint_optimization_r1/results/formal_qualification.csv)

| Register group or boundary state | Lifetime, consumers and transaction identity | Replaceability and timing |
|---|---|---|
| Phase III `enc_q` (64), `enc_codeword_o` (72) | Captured write payload drives parity for one cycle. The next edge captures the encoded result for the standalone write-side consumer. | Distinct pipeline stages. SRAM22 already samples the combinationally encoded word at the write edge. |
| Phase III `rx_q` (72) | Captured received word feeds syndrome and echo and, in the comparator, correction during the first cycle. | The macro output already supplies the first read operand in SRAM22. Capturing it again adds a stage to the memory response. |
| Phase III `dec_codeword_echo_o` (72) | Holds the prior `rx_q` in the response cycle for the external echo. The retimed correction also consumes its 64 raw payload bits. | Only the echo uses the upper eight bits at this stage. An echo-free comparator prunes all 72 bits. Retimed correction still needs the 64 raw bits aligned with its syndrome. |
| Phase III `syndrome_out` (8) | The retimed design captures the prior `rx_q` syndrome at E+1. Correction and status use it with that transaction's raw payload. | A live macro output can advance independently at that edge. Recomputing syndrome from the same live word restores the conventional combinational decoder. |
| Phase III `dec_data_o` (64) and decoder status (3) | The comparator registers corrected payload plus detected, corrected and uncorrectable flags at E+1. The retimed design computes these outputs from the response-stage registers. | Raw and corrected payload differ on a data-bit fault. Moving correction after capture moves its delay into the downstream output path. |
| Phase III `valid_q`, `enc_valid_o`, `dec_valid_o` (1 each) | Input valid is advanced by one edge into both output valids. Both output registers have identical inputs and reset behavior. | Ordinary register merging shares the two output valids. `valid_q` carries the preceding stage's separate transaction. |
| SRAM22 request and stored array | The macro samples `ce`, `we`, address and encoded write word at the active edge. The two arrays retain 256 systematic 72-bit codewords. `rstb=0` suppresses access. | Request wires go directly into the synchronous macro boundary. The array holds the required storage capacity. |
| SRAM22 `dout` (64 + 8) | The model updates both portions on `rstb && ce && !we` at the rising edge. The most recent read word feeds syndrome and correction until another read. Idle, writes and reset hold the output. | The hard macro timing boundary already supplies this state to the combinational decoder. Independent consecutive reads overwrite it at the next edge. |
| SRAM22 payload, flags and request association | `payload_out`, `correction_applied` and `detected_uncorrectable` settle from that read word in its response cycle. The request edge identifies the response. | These three ports constitute the full response. The consumer receives combinational data and flags timed to the request schedule. |

Both Phase III SRAM22 wrappers and the matched v3.2 Hsiao top use a 256×64 data macro and a 256×8 check macro. The protected source in Attempts06 through 09 shares Git blob `0d0fecbd9c63ed5462698c50972c725f7e601f35`. The Phase III SRAM variants use canonical Hsiao `code-ad28aa6442ba72e8bb36`. Eight of 64 encoder basis vectors differ from the standalone row-balanced code, so a literal standalone codec substitution changes stored words. [Phase III SRAM22 staging](../../research/phase3/sram_integration.py) · [Matched v3.2 tops](../iscas_sustainability_extension/green_v3_2_matched_openram_orfs_validation/validation/rtl/matched_memory_tops.sv)

## Feasibility checks

| Sequential bits after generic Yosys optimization | Conventional | Phase III retimed |
|---|---:|---:|
| Original standalone outputs | 349 | 290 |
| Standalone with only the raw echo disconnected | 277 | 282 |

The echo-retaining comparator stores both the raw word and the corrected result. Retiming replaces the 64 corrected-data and three status bits with eight syndrome bits because the required echo already provides the aligned payload. Disconnecting the echo lets ordinary bit-level cleanup remove 72 bits from the comparator and eight from the retimed codec. That changes a 59-bit advantage into a five-bit cost at the projected standalone boundary. Blackboxing both macros during the same generic check gives **zero** soft sequential bits in each of the two Phase III SRAM22 wrappers. The maximum identified removal from the actual conventional memory integration is **zero**. [Feasibility receipt](manifest.json)

The frozen Icarus simulator replayed two consecutive reads through the original macro models and the canonical SRAM22 correction logic. The first read had a single-bit fault and syndrome `0x07`, and decoded to `0`. The next clean read decoded to `2` with syndrome `0x00`. Pairing that read's live raw payload with the previous syndrome returned `3` and asserted correction. The trace also checked output retention during idle, write and reset, then read back data written before reset. Holding the older raw word would require another capture or a stalled read. The witness exercises transaction alignment and a specific legal fault case. [Directed testbench](macro_liveness_tb.sv)

The audited SRAM22 TT/1.8 V/25 °C Liberty views time `dout` from the rising `clk` edge. For example, at 2 ps clock slew and 7 fF load, the tabulated rising clock-to-output values are 3.390 ns for the data macro and 3.224 ns for the check macro. The original E0 SDC uses 10 ns, 0.50 ns output delay, 0.10 ns clock uncertainty and 0.02 pF output load. The admitted historical route's limiting setup path runs from the data macro to `detected_uncorrectable`. The next read launches a new raw word, so any transient overlap between the old word and a newly registered syndrome cannot supply a full response interval. Inserting the next-edge register shifts the response interval. Stalling the next read reduces throughput. [Hashed Liberty and STA inputs](manifest.json) · [SRAM scoreboard](../../research/phase3/activity/sram_scoreboard.sv)

## Historical physical evidence

The original seed-17 standalone pair quantifies the echo-retaining effect at 100 MHz with 1.0 ns output delay and 0.05 pF output load. Values are routed tool results and qualified zero-delay Method B estimates.

| Standalone metric | Conventional | Retimed |
|---|---:|---:|
| Routed sequential cells | 349 | 290 |
| Standard-cell area (µm²) | 16,864.9 | 14,712.9 |
| Setup / hold WNS (ns) | +5.7835 / +0.4348 | +5.4114 / +0.4416 |
| Uniform energy (pJ per completed encoder/decoder pair) | 52.513 | 45.547 |
| Uniform clock power (mW) | 1.456 | 1.123 |
| Uniform sequential internal power (mW) | 1.766 | 1.463 |
| Clocked idle power (mW) | 2.846 | 2.278 |

Each uniform window counted 1,000 pairs. Clock and total sequential group power together fell by 0.654 mW, 94.2% of the modeled active reduction. The memory integration has zero removable soft register bits, so this audit identifies no corresponding sequential or clock saving there. A physical memory-side delta remains unavailable. [Phase III physical records](../phase3_joint_optimization_r1/results/physical_results.csv) · [Method B records](../phase3_joint_optimization_r1/results/energy_results.csv)

The historical SRAM22 original wrapper had +0.299 ns setup and −0.0034 ns hold WNS and is ineligible for a paired energy comparison. The write-isolated wrapper had +0.503 ns setup and +0.044 ns hold WNS, zero detailed-route markers and 76 residual slew violations. Its uniform window counted 500 reads and 500 writes in 10 µs. Its standard-cell area was 15,422.3 µm², its two macros occupied 260,332 µm², and its modeled ECC-logic energy and clocked idle power were 17.380 pJ per useful operation and 0.324 mW. The archived clock group was 0.250 mW and the soft sequential internal-power group was 0 mW. The archived routed sequential-cell count is unavailable. These figures belong to that wrapper and exclude macro energy. [Phase III SRAM22 report](../../research/phase3/PHASE_III_RESEARCH_REPORT.md#sram22-macro-integration)

## Sustainability metrics

The comparison matrix in the receipt keeps useful-operation energy, clocked idle, sequential-cell count, allocated area, manufacturing carbon, operational carbon and scoped lifecycle carbon unavailable for the proposed comparison. The following is the replayed historical uniform SRAM22 workload at the admitted write-isolated identity. It uses its own energy, idle, area and counted active rate in the existing lifecycle implementation. [Metric receipt](manifest.json) · [Lifecycle implementation](../../research/phase3/carbon_eval.py) · [Historical rows](../phase3_joint_optimization_r1/results/lifecycle_carbon.csv)

| Reference profile | Effective allocated ECC area (mm²) | Operational (g CO₂e) | Manufacturing (g CO₂e), fixed / allocated / marginal | Scoped lifecycle (g CO₂e), fixed / allocated / marginal |
|---|---:|---:|---:|---:|
| Nominal, 5 years and 25% utilization | 0.04406 | 10.381 | 170.880 / 0.753 / 171.633 | 181.262 / 11.134 / 182.014 |
| Low use and clean grid, 1 year and 1% | 0.02373 | 0.326 | 25.555 / 0.303 / 25.851 | 25.881 / 0.629 / 26.177 |
| Higher use and carbon-intensive grid, 10 years and 75% | 0.06169 | 77.340 | 2,548.540 / 1.572 / 2,550.233 | 2,625.880 / 78.912 / 2,627.573 |

Fixed charges the whole parent die. Allocated apportions that burden by effective ECC area. Marginal evaluates the whole enlarged die, so its increment is the marginal total minus the fixed parent. These are conditional TSMC 200 mm category proxies with scenario-specific die, yield and grid assumptions. Imec provides manufacturing-method context. A calibrated SKY130 inventory and matched whole-memory energy remain unavailable. The gate yields no evidence of simultaneous operational and manufacturing reductions. [Source registry](../../research/phase2_plus/sustainability/sources.csv) · [TSMC product footprint](https://esg.tsmc.com.tw/en-US/file/public/e-APractitionerofGreenPower_1.pdf) · [imec virtual fab](https://www.imec-int.com/en/press/imec-grants-public-access-virtual-fab-quantifying-environmental-impact-ic-manufacturing)

## Prior art and publication recommendation

Leiserson and Saxe established minimum-register synchronous retiming. AMD UltraScale documents a 64-bit built-in ECC datapath with optional pipeline state. Altera Stratix 10 documents a predecoder ECC pipeline that trades an extra cycle for frequency. The GREENS wrapper already takes the direct macro-output path. **Publication NO-GO for SRAM22 memory-state reuse as a distinct contribution.** Retain the audit as a bounded negative result and preserve the Phase III result for its echo-retaining interface. [Leiserson and Saxe](https://dspace.mit.edu/entities/publication/f3476d6e-5651-41e5-a2fd-61d9695562e7) · [AMD UG573](https://docs.amd.com/r/en-US/ug573-ultrascale-memory-resources/Overview) · [Altera embedded memory guide](https://www.intel.com/programmable/technical-pdfs/683423.pdf)

## Reproduction

From the repository root, verify the receipt or replay the generic Yosys counts, macro-model witness and historical lifecycle rows. The replay uses the frozen Phase III archive and its Icarus dependency in AutonomousEDA on Windows. It writes temporary files under `tmp/`.

```text
python campaigns/memory_state_reuse_r1/validate_package.py
python campaigns/memory_state_reuse_r1/validate_package.py --replay G:/GREEN-ECC-PHY/experiments/phase3
```
