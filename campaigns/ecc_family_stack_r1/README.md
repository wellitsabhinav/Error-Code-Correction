# Cross-stack ECC, fill, and storage study

This experiment asks when a 64-bit memory protection service changes its energy, area, or operational carbon ordering as the codec, technology, storage fault, and layout fill change. It evaluates exact implementations of Hsiao SECDED, shortened binary BCH, and a new polar-derived hard-decision decoder. The unit of comparison is one registered protection request. The physical layouts contain standard cells and the registered harness. The storage experiments use two explicit 6T schematics and deterministic encoded-data injection.

## Results

Ten unfilled and seven filled layouts qualified across the four technologies. All 102 workload windows passed their transaction checks and replay qualification. Setup and hold were evaluated independently at 10, 25, 50, and 75 ns in 80 extracted STA replays, including the ASAP7 slow-Liberty sensitivity. The SKY130 and IHP BCH routes exceeded their time limits. The separately budgeted SKY130 BCH retry at 22% core utilization and 0.46 placement density also reached the route limit. The archive retains their stage reports and available global-route checkpoints.

The GF180 BCH layout closed setup at 50 ns with +5.30 ns slack and missed setup at 25 ns by 19.70 ns. The extracted hold slack was +0.66 ns at both targets. All three ASAP7 layouts passed the 10 ns replay using the slow Liberty and nominal extraction.

Each cell gives clean-decode energy in **pJ/request** and five-year stress-scenario operational carbon in **g CO₂e**, respectively. These are the nominal unfilled layouts at 20 MHz. The carbon case uses 25% duty, clocked zero-data idle, and 0.349667 kg CO₂e/kWh.

| Platform | Hsiao | BCH | Polar |
| --- | ---: | ---: | ---: |
| ASAP7 | 1.199 / 0.262 | 1.762 / 0.337 | 1.942 / 0.408 |
| SKY130HD | 38.17 / 9.457 | Unavailable | 63.10 / 14.93 |
| IHP SG13G2 | 40.24 / 10.25 | Unavailable | 64.94 / 16.16 |
| GF180MCU | 751.75 / 156.05 | 1096.15 / 207.65 | 1262.63 / 255.89 |

All three GF180 implementations passed both rail solves in every filled and unfilled window, for 72 static rail solves. The seven qualified fill pairs inserted 112,948 DEF shapes in total. Matched signal geometry stayed identical and OpenRCX reported identical total capacitance at its emitted precision on the 19,043 compared signal nets. The corresponding checked operation energies were equal at report precision. The observed equality applies to this extractor and configuration. [Machine-readable results](results.json)

The decoder proof covered arbitrary 64-bit payloads for every weight-0 through weight-2 mask. The four stored-data fills covered 55,872 required injections and 2,200 sampled weight-three cases. A corrected flag accompanied an incorrect word in 348 of 568 Hsiao cases, 44 of 616 BCH cases, and zero of 1,016 polar cases in that diagnostic sample. The compositional registered-interface check passed for all three codecs. The archive retains the monolithic BCH SAT attempt that ended at its resource limit. For the polar decoder, the separate flag proof establishes rejection of every mask of weight two through six.

| Native compact-model schematic | Nominal hold flip bracket, fC |
| --- | ---: |
| ASAP7, BSIM-CMG | 0.680–0.688 |
| SKY130, BSIM4 | 6.813–6.875 |
| IHP SG13G2, PSP103 | 7.125–7.188 |
| GF180, BSIM4 | 80.0–81.0 |

At equal normalized charge on both neighbors, all four schematics flipped both cells at both coupling settings. In the logical depth-one mapping, BCH corrected the two-bit mask and Hsiao and polar rejected it. With depth two, all three decoded both words by single-error correction. These are conditional responses at the tested geometries, supplies, and pulse settings.

## Codes and verification

| Implementation | Stored bits per 64-bit word | Minimum code distance | Single error | Double error |
| --- | ---: | ---: | --- | --- |
| Hsiao SECDED | 72 | 4 | Correct | Detect and reject |
| Shortened binary BCH | 78 | 5 | Correct | Correct |
| Polar BEC construction | 128 | 8 | Correct | Detect and reject |

The BCH experiment reuses the shortened primitive binary implementation with GF(2⁷) specified by `0x83` and codeword payload in the low 64 bits. The polar construction embeds payload bits in ascending information indices before multiplying the row vector by $F^{\otimes 7}$, with $F=\left[\begin{smallmatrix}1&0\\1&1\end{smallmatrix}\right]$ over GF(2) in natural bit order. The 64 indices come from exact binary erasure probabilities computed by $z\mapsto(2z-z^2,z^2)$ starting at $1/2$. The minimum-distance proof uses the polar subcode generator-row weight theorem and retains a distance-achieving codeword. These construction parameters fix the matrix independently of the fault stimuli. [Arıkan’s construction](https://arxiv.org/abs/0807.3917) · [Polar subcode distance](https://infoscience.epfl.ch/bitstreams/98ef881f-6de0-4a70-b8ad-d4c3e0ff7566/download)

The hard-decision polar decoder applies the same involutive transform to the received word. A single error at index $j$ produces frozen coordinate $i$ equal to $[i\subseteq j]$, where inclusion is bitwise. Frozen index 0 checks odd error weight. Frozen indices $2^b$ recover $j$. The decoder checks the complete frozen syndrome before applying a single-bit correction. The implemented correction radius is one, and double-error rejection is checked over the entire mask universe.

The reference verifies ranks, the parity-check kernel, exhaustive syndrome separation over each guaranteed radius, and exact distance witnesses. The Yosys-elaborated RTL proves the encoder and check matrices against the reference. The decoder proof represents every intermediate wire as a linear form in a symbolic 64-bit payload plus a constant bitset indexed by the exact fault mask. It carries unknown masks through elaborated don't-cares and requires all obligated outputs to be defined. This checks every payload for each weight-0, weight-1, and weight-2 mask. A separate four-step SAT check covers reset, valid and echo alignment for the registered harness. The Icarus replay exercises the reset, encode, decode, echo, and delivery behavior of each admitted routed netlist during the activity window. [Yosys SAT documentation](https://yosyshq.readthedocs.io/projects/yosys/en/latest/using_yosys/more_scripting/interactive_investigation.html)

The stored-data experiment uses zero, all-ones, checkerboard, and seeded-hash payload fills. It encodes a word before XOR injection, checks every required mask on the actual elaborated decoder, and records adjacent and spaced weight-three responses separately. `uncorrectable` means the test rejects the result. A corrected flag with a wrong word on an unsupported mask counts as miscorrection. No probability distribution is assigned to the diagnostic masks.

The polar flag proof checks equivalence to the complete set of one-error frozen signatures on arbitrary received words. With distance 8, an error of weight 2 through 6 can share neither the clean syndrome nor that of a single error. Otherwise its XOR with the corresponding zero- or one-bit mask would be a nonzero codeword of weight at most 7. This establishes the polar rejection bound separately from the common workload universe. The compositional harness proof checks every registered payload, echo, valid, and flag connection with the verified combinational core at explicit cutpoints.

## Layout, fill, power, and timing

The [contract](contract.json) fixes the parent commit, physical container, PVT libraries, seed, constraints, output load, workflow budgets, and activity denominators. Nominal layout uses 50 ns, 1 ns input and output delays, 1 fF load, and seed 17. ASAP7 is a predictive 7 nm FinFET kit. The planar nodes use SKY130HD, IHP SG13G2, and GF180MCU. A filled view starts from exactly the corresponding unfilled route database and SDC. Each available density recipe has a pinned checksum. Publication of a filled view requires actual DEF shapes and matched components, pins, and signal routes. The comparison checks named-net capacitance in SPEF after unit conversion and reports whether the emitted extraction responds to the inserted fill. Floating fill geometry, extractor response, and foundry density signoff are distinct measurements. The pinned ASAP7 image has no density-fill recipe. [OpenROAD fill documentation](https://openroad.readthedocs.io/en/latest/main/openroad/fin/README.html)

Each operation has a 16-cycle warmup and a 128-cycle measured VCD window. Workloads exercise encode, clean decode, single error, and double error, with two clocked-idle anchors. Both registered lanes share the interface and clock. The unused lane receives a held input in each operation. The window energy is $P_{\mathrm{total}}\Delta t/N_{\mathrm{completed}}$, with a null per-request result for idle. Eligibility requires completed layout, zero detailed signal-route markers, setup and hold closure, checked transactions, and the contracted VCD pin annotation. GF180 also checks both PDNSim rails under each replay's activity with the prior nominal via-resistance repair. PDNSim reports static supply behavior at the declared boundary. [GF180 repair evidence](../gf180_pdn_recovery_r1/README.md)

The clock sensitivity independently replays 10, 25, 50, and 75 ns constraints against the routed ODB and SPEF. For ASAP7 it also uses the pinned slow Liberty at 0.63 V and 100 °C with the same nominal extraction. That is a cell-delay sensitivity. The SDC, PVT, and extraction source remain attached to each row.

## Device physics and interleaving

The cell simulations park the access transistors in hold with equalized bitlines and complementary stored states. The model families are SKY130 BSIM4, GF180 BSIM4 in the GF deck's compatibility mode, ASAP7 BSIM-CMG in Xyce, and IHP PSP103 through OpenVAF/OSDI. The planar BSIM4 cards disable both gate-tunneling switches. The ASAP7 card enables the gate-to-channel and GIDL branches, with gate-to-body tunneling and self-heating disabled. The paired injection uses these stock model settings. The earlier held-state study measured terminal current components and single-cell hold/read behavior, including where a model or simulator omitted a component. Those values retain their own evidence identities. [Compact-model and terminal-current study](../open_node_ecc_workload_ppas_r1/README.md) · [IHP PSP sources](https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13g2/libs.tech)

Each scenario drains the initially high storage node by a 50 ps triangular current pulse with peak $I_{\mathrm{pk}}=2Q/t_{\mathrm{width}}$. The dose is normalized to 1.15 times that schematic's uncoupled upper flip bracket. The bracket has explicit 1 ps step endpoint checks. With the bitline held and wordline low, the paired trials sweep charge fractions `(0,0)`, `(1,0)`, `(1,0.5)`, and `(1,1)` with 0 and 0.08 fF of illustrative coupling between the two high storage nodes. A node pair must clear the 0.35/0.65 supply thresholds throughout 6–8 ns to classify as recovered or flipped. Two flipped neighbors map to one two-bit mask at interleave depth one, or one single-bit mask in each of two words at depth two. The concrete masks are replayed through the elaborated RTL. The circuit provides conditional response given the modeled dose, with field flux, physical cell position distributions, and calibrated coupling unavailable.

## Operational carbon

For lifetime $T$, duty $u$, active service rate $f$, operation mix $p_o$, and idle power $P_i$, operational carbon is

$$
C_{\rm op}=\gamma\frac{Tuf\sum_o p_o E_o + T(1-u)P_i}{3.6\times10^6},
$$

where $E_o$ is in joules/request and $\gamma$ is in kg CO₂e/kWh. The study evaluates 24 duty, emissions-factor, and idle-anchor combinations per workload and eligible layout. The reference scenario uses five years, 25% duty, the middle grid factor, and clocked zero-data idle. The balanced mix is 50% encode and 50% clean decode. The stress mix is 10% encode, 60% clean decode, 20% single correction and 10% double error. The stress results report completed requests and delivered or rejected results so stronger BCH double-error service remains visible. Pareto comparisons are within matching guaranteed service. [Emissions-factor inventory](../../research/phase2_plus/sustainability/sources.csv)

For paired layouts $a,b$, $C_{\rm op,b}-C_{\rm op,a}$ is the additional marginal embodied carbon $a$ could incur before tying $b$. A project cap $B$ permits at most $B-C_{\rm op}$ incremental embodied carbon when positive. These are thresholds with real operation-energy inputs and scenario grid intensities. Measured manufacturing inventory, memory macro power, and full lifecycle impacts remain unavailable.

## Reproduction

The first WSL pilot used volatile scratch, and the ASAP7 BCH and polar attempts reached their route limits. WSL restarted before the pilot files could be archived. The persistent run uses a newly declared budget and retains failed and partial cases in the detached archive. The IHP PSP results include the unsuccessful setup attempts and the successful `--startup osdi` replay of the same model sources. Its solver build is identified separately in the recorded ngspice and OpenVAF receipts. [ngspice OSDI installation and use](https://ngspice.sourceforge.io/docs/ngspice-manual.pdf#page=304)

The raw dataset is kept outside Git. `reproduce_stack.py pack` seals the staged source, commands, route and fill reports, PPA and activity, formal artifacts, and trial decks. The archive verifier checks member SHA-256 values and regenerates the tracked results. Full layout regeneration uses the bounded WSL flow in `layout.py`. [Detached archive identity](evidence_lock.json)

From the repository root, reproduce the tables with Python 3.12 and the detached ZIP.

```console
python campaigns/ecc_family_stack_r1/reproduce_stack.py check tmp/greens-ecc-family-stack-evidence.zip
```
