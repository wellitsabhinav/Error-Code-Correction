const registry = 'green_ecc_physical_simulation/registry/implementations/';
const family = 'campaigns/ecc_family_stack_r1/README.md';
const audit = 'campaigns/iscas_sustainability_extension/green_v3_2_matched_openram_orfs_validation/ARCHITECTURE_AUDIT.md';

export const SERVICES = {
  'w1-correct-w2-detect': 'Correct 1 · detect 2',
  'w1-w2-correct': 'Correct 1 and 2',
};

// Sizes are for the named 64-bit examples. A missing size depends on the implementation.
export const CATALOG = [
  ['Extended Hamming SECDED', 'Routed', 72, 'Correct 1 · detect 2', 'Use as the conventional SECDED baseline. Compare encoding and decoding separately.', 'campaigns/open_node_ecc_workload_ppas_r1/README.md'],
  ['Hsiao SECDED', 'Routed', 72, 'Correct 1 · detect 2', 'Odd-weight checks change the XOR network, routing and activity. Treat each RTL and macro integration as its own identity.', family],
  ['Shortened binary BCH t=2', 'Routed', 78, 'Correct 1 and 2', 'Six more stored bits per 64 than SECDED. Characterize syndrome and error-location logic, macro capacity and the tighter clock targets.', family],
  ['Polar BEC (hard decision)', 'Routed', 128, 'Correct 1 · detect 2', 'The named decoder also rejects masks of weights 3 through 6. Full transform and double the stored bits motivate independent array and parity-storage measurements.', family],
  ['Pipelined SECDED', 'Repository RTL', 72, 'Correct 1 · detect 2', 'Measure the register and clock-tree cost and retime the end-to-end interface. Check each intended latency and initiation interval.', registry + 'secded-rtl-pipelined-72-64-v1.json'],
  ['Shortened BCH t=1', 'Reference model', 71, 'Correct 1', 'A minimum-distance-3 decoder has no general guarantee to reject double errors. Use a one-error service cohort.', registry + 'shortened-bch-71-64-t1-v1-reference-decoder.json'],
  ['Shortened BCH t=3', 'Reference model', 85, 'Correct 1 through 3', 'Compare decoder schedules and buffers against the same throughput, flags and storage service.', registry + 'shortened-bch-85-64-t3-v1-reference-decoder.json'],
  ['BCH DEC-TED', 'Research intake', null, 'Correct 1 and 2 · detect 3', 'Prove the W3 rejection obligation and measure each parallel or iterative decoder separately.', null],
  ['SEC-DAEC', 'Repository RTL', 72, 'Selected adjacent masks', 'Declare physical adjacency, arbitrary double-error behavior and alias policy. The historical SRAM22 run functionally excluded its SEC-DAEC identity.', audit],
  ['Bounded TAEC', 'Repository RTL', 72, 'Selected adjacent masks', 'Verify all adjacent patterns in the declared layout and report non-adjacent aliases. Re-measure after interleaving or banking changes.', registry + 'taec-rtl-bounded-72-64-v1.json'],
  ['Cyclic bounded-search decoder', 'Repository RTL', null, 'Implementation-specific', 'The registry instance is (63,51). Declare segmentation and exact correction and detection guarantees before porting to a 64-bit comparison.', registry + 'cyclic-rtl-bounded-search-63-51-v1.json'],
  ['SafeForge / spatial and hotspot codes', 'Reference model', null, 'Named location-weighted masks', 'Measure the policy outside the trained or targeted fault universe and charge protection policy metadata and reconfiguration.', registry + 'safeforge-robust-72-64-mapping-v1-archived-table-decoder.json'],
  ['Word or bank interleaving with ECC', 'Topology experiment', null, 'Physical-to-logical mapping dependent', 'Validate physical neighbors, mux/banking and placement. Measure wiring and access costs for each implemented depth.', family],
  ['Parity, CRC and replay', 'Research intake', null, 'Detection with optional recovery', 'Keep parity and CRC polynomial and burst guarantees explicit. Charge rollback, replay bandwidth and any independent recovery copy.', null],
  ['2-D parity and product codes', 'Research intake', null, 'Row/column fault universe', 'Measure cross-word data movement and iterative or multi-cycle recovery. Prove behavior on row/column collisions.', null],
  ['Reed–Solomon and symbol protection', 'Research intake', null, 'Symbol errors and erasures', 'Define symbol width, erasure knowledge and bank/device failure geometry. Chipkill-style system organization requires a separate comparison boundary.', null],
  ['LDPC and iterative soft decoding', 'Research intake', null, 'Declared channel and stopping rule', 'Consider only where block length, latency and soft information are available. Capture tail latency, iterations and buffers.', null],
  ['Polar SC and list decoding', 'Research intake', null, 'Channel and decoder dependent', 'Use separate matched service and measured power, buffers and latency. The routed 128-bit hard-decision identity has its own checks.', null],
  ['Variable-strength ECC, scrubbing and repair', 'Protection policy', null, 'State and fault model dependent', 'Charge scrub and recovery traffic, idle-state changes and spares. Validate delivery, latency and mode-switch behavior.', 'green_ecc_physical_simulation/registry/architectures/adaptive-shared-page-v1.json'],
];

const ASML_REPORT = 'https://ourbrand.asml.com/m/6ea363f69344ebd4/original/asml-2025-annual-report-based-on-ifrs.pdf#page=174';
export const SCANNERS = [
  {label: 'ASML NXT:2150 · DUV immersion · 2024', kwh: 0.55},
  {label: 'ASML NXE:3800E · EUV at 30 mJ/cm² · 2024', kwh: 5.9},
  {label: 'ASML NXE:3800E · EUV at 50 mJ/cm² · 2025', kwh: 5.5},
];

export const SOURCES = [
  ['imec.netzero / IEDM', 'Modeled process inventory', 'Bottom-up logic flows from N28 to A14 can anchor sensitivity and process breakdowns. Require exact technology, fab geography, version, wafer size and included steps before using an inventory.', 'https://imec-publications.be/entities/publication/93e35982-76dc-4364-aa6f-b2fb0b90915f'],
  ['TSMC Sustainability Report', 'Foundry aggregate', 'Reported foundry metrics and 12-inch-equivalent wafer mask-layer denominators support context and reconciliation. They require a matched process inventory for allocation to these designs.', 'https://esg.tsmc.com/en-US/ESG-data-hub/latest-sustainability-information?tab=framework-disclosure'],
  ['ASML Annual Report 2025', 'Equipment electricity', 'Scanner electricity per wafer pass is a single process component under the reported throughput and dose. Stack-specific pass counts, track, utilities, consumables and rework still need inventory.', ASML_REPORT],
  ['Canon FPA-1200NZ2C', 'Equipment context', 'Nanoimprint is a process alternative. Request metered kWh/pass, throughput, overlay, template life, rework and yield on the same mask function before quantifying a process substitution.', 'https://global.canon/en/news/2024/20240926.html'],
  ['Apple product environmental reporting', 'Product-level context', 'Deployment assumptions and allocation methods show why lifetime and electricity geography matter. Device-level totals have a different functional unit from an SRAM block.', 'https://www.apple.com/environment/pdf/products/iphone/iPhone_17_PER_Sept2025.pdf'],
  ['EPA eGRID2023, revision 2', 'Grid factor · scenario default', 'U.S. average electricity generation CO₂e output rate, 770.884 lb/MWh or 0.34966710055508 kg/kWh. Local deployment and future grids need their own scenario factors.', 'https://www.epa.gov/system/files/documents/2025-06/summary_tables_rev2.pdf'],
  ['GHG Protocol Product Standard', 'Accounting method', 'Declare the functional unit, attribution, reporting boundary, climate characterization and data quality for each stage.', 'https://ghgprotocol.org/product-standard'],
];
