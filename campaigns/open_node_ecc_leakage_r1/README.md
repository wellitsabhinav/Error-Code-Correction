# ECC timing and leakage across open technology nodes

GREENS implemented the same registered Extended-Hamming and Hsiao (72,64) codecs independently on ASAP7, SKY130HD, IHP SG13G2, and GF180MCU. Each pair uses two independent encoder and decoder paths, one cycle of latency, and an initiation interval of one. The stored codewords follow each codec’s own layout. This study covers standard-cell logic through the registered interface. [Experiment contract](contract.json) · [Machine-readable results](results.json)

| Platform | Nominal library | Setup / hold WNS in ns, Extended Hamming | Setup / hold WNS in ns, Hsiao |
| --- | --- | ---: | ---: |
| ASAP7, predictive 7 nm FinFET | 7.5-track RVT, TT, 0.70 V, 25 °C | 8.724 / 0.057 | 8.605 / 0.049 |
| SKY130HD, 130 nm | HD, TT, 1.80 V, 25 °C | 5.601 / 0.435 | 6.335 / 0.443 |
| IHP SG13G2, 130 nm | SG13G2 CMOS standard cells, typical, 1.20 V, 25 °C | 6.867 / 0.258 | 7.451 / 0.261 |
| GF180MCU, 180 nm | 9-track, TT, 5.00 V, 25 °C | 0.291 / 0.656 | 0.065 / 0.659 |

All eight selected runs reached signal-route extraction with zero remaining router markers and passed separate setup and hold checks at **10 ns**. Each used seed 17, 1 ns input and output delays, and a 1 fF output load. The extracted SPEFs capture the routed interconnect resistance and capacitance. The selected layouts span roughly 8,100–84,100 µm of detailed-route wire length. ASAP7 is an academic predictive kit. The platform results include library, supply voltage, and layout differences. [ASAP7 PDK](https://asap.asu.edu/) · [OpenROAD platforms](https://openroad-flow-scripts.readthedocs.io/en/latest/index2.html) · [IHP open PDK](https://github.com/IHP-GmbH/IHP-Open-PDK) · [GF180 standard cells](https://gf180mcu-pdk.readthedocs.io/en/latest/digital/standard_cells/standard_cells.html)

## Held-state leakage

Both RTL implementations and all eight selected routed netlists passed 5,260 streamed tests. The bench checks reset, response timing, clean transactions, all 72 single-bit masks and all 2,556 double-bit masks on each of two payloads, and retains one out-of-contract three-bit observation per payload. The zero-delay routed VCDs use 16 warm-up cycles and 256 measured clocks with `valid_i=0`. The two held payloads are `0x0000000000000000` and `0x0123456789abcdef`. Each decoder holds its matching clean codeword. OpenSTA reported two unannotated pins per window and at least 99.95% reported pin annotation. [Service bench](tb_service.sv) · [Replay tool](replay_routes.py)

| Platform | Extended Hamming leakage in nW, zero / patterned | Hsiao leakage in nW, zero / patterned |
| --- | ---: | ---: |
| ASAP7 | 320.9 / 327.6 | 309.4 / 315.9 |
| SKY130HD | 6.56 / 6.20 | 6.41 / 6.01 |
| IHP SG13G2 | 2,820 / 2,845 | 2,742 / 2,769 |
| GF180MCU | 558.4 / 565.4 | 552.0 / 559.6 |

Hsiao had lower modeled leakage in all eight matched platform–state comparisons for these implementations. Clocked-idle power also includes internal and switching power. At GF180’s zero state, it was **44.63 mW for Extended Hamming** and **46.32 mW for Hsiao**. The held windows contain zero useful operations, so these power estimates carry no energy-per-operation denominator. [Full power records](results.json)

## ASAP7 FinFET effects

The pinned RVT cards enable gate-to-channel and gate-to-source/drain tunneling (`IGCMOD=1`) and gate-induced drain/source leakage (`GIDLMOD=1`). They set gate-to-body tunneling and self-heating controls to `IGBMOD=0` and `SHMOD=0`. The separate Xyce experiment swept gate bias with one and two fins on RVT nMOS and pMOS devices at TT/0.70 V/25 °C and SS/0.63 V/100 °C. At one fin in the TT nMOS off-state, it reported 0.126 pA in gate-current magnitude, 25.2 pA entering the drain, and a 6.04 pA GIDL model component. The nMOS runs retain the simulator’s `EOTACC` range warning. These are isolated-device diagnostics. The codec leakage values come from their own Liberty power model. [Pinned ASAP7 cards](https://github.com/The-OpenROAD-Project/asap7_pdk_r1p7/tree/58d72c9d291e186a77468586ab0c43d8a21eda6a/models/hspice) · [BSIM-CMG controls](https://bsim.gitbooks.io/bsimcmg/content/Ch7.2.html) · [Xyce device reference](https://xyce.sandia.gov/files/xyce/Xyce_Reference_Guide_7.9.pdf#page=180) · [Device sweep](device_leakage.py)

Replaying both ASAP7 routed netlists at SS/0.63 V/100 °C with the TT extracted interconnect increased vectorless leakage from **0.242 to 3.443 µW** for Extended Hamming and **0.229 to 3.303 µW** for Hsiao. This is a joint process, voltage, and temperature sensitivity with fixed interconnect. [Results](results.json)

## Failure records and reproduction

The dataset retains all 13 layout attempts. The original ASAP7 attempts hit duplicate Liberty definitions. The first Extended-Hamming retry reached detailed routing and timed out before writing the final extracted files. The longer attempt used the original deadline. The initial IHP attempts exceeded the default power-ring margin. Both selected IHP runs use 20 µm core-to-die spacing. The original GF180 finish reached signal-route extraction and stopped in PDNSim with an invalid resistance map. Read-only replay recovered signal timing and power reporting on those same hash-verified layouts. IR drop and EM remain unavailable for GF180. Router markers and setup/hold checks establish tool results for the scoped layout. Foundry signoff, SRAM macro power, silicon measurements and cross-node lifecycle carbon are outside this study’s evidence. [Results and failure records](results.json)

Verify the table from the detached evidence ZIP with Python 3.11 or newer.

```bash
python campaigns/open_node_ecc_leakage_r1/reproduce.py tmp/open_node_ecc_leakage_evidence.zip --check
```

New executions use the pinned local ORFS image, a new output directory, and a persisted deadline. The runner supports the recorded ASAP7 timeout and IHP floorplan controls. The replay tool consumes each run’s hashed routed assets. The device runner accepts the public pinned model cards and an installed or portable Xyce executable. The original raw logs, routed assets, VCDs, device outputs, and unsuccessful attempts travel in the evidence ZIP. [Layout runner](run_campaign.py) · [Service verification](verify_service.py) · [Replay tool](replay_routes.py) · [Device audit and simulator](device_leakage.py)
