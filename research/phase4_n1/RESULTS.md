# Phase IV-N1 · Codeword-constrained operand isolation

**NO-GO before candidate RTL and routing.** For the tested Phase III workload profile, the sustainability objective selected the same decoder word as transition-only optimization. Its best development saving in matched parity switching was equivalent to 0.033% of total modeled codec energy. It increased parity switching on two of three held-out workloads with useful operations. Retention had the lower parity proxy on every useful-work trace before charging its hardware cost.

The hypothesis was that a compile-time, ECC-valid inactive decoder word could jointly improve isolation transitions, inactive power, and scoped lifecycle carbon against zero, one, majority-input, minimum-leakage, unconstrained joint optimization, and retention controls. The service boundary is one completed exclusive 64-bit ECC read or write with the same stored SECDED(72,64) word, one-cycle latency, initiation interval of one, and synchronous active-low reset. The Phase III controls characterize the ECC codec. The separate SRAM22 macro composition has its own evidence identity. [Campaign contract](../../campaigns/phase4_codeword_isolation_r1/contract.json) · [Phase III report](../phase3/PHASE_III_RESEARCH_REPORT.md)

## Closest work

- Chattopadhyay et al. compare AND-based zero, OR-based one, and latch-based retention isolation and identify the overhead of selecting and driving the isolation controls. Srikantam and Kopley select idle vectors under gate-level logic constraints and state-dependent power. [DATE 2006](https://www.cecs.uci.edu/~papers/date08/PAPERS/2006/DATE06/PDFFILES/06A_1.PDF) · [US20040236973A1](https://patents.google.com/patent/US20040236973A1/en) · [US20040236971A1 application text](https://patents.justia.com/patent/20040236971)
- Abdollahi, Fallah, and Pedram select standby inputs for minimum leakage. Tsui, Au, and Choi jointly account for dynamic power, standby leakage, and duty cycle in technology mapping. Fine-grain leakage work already analyzes the idle-time crossover created by transition cost. [Input vector control](https://mpedram.com/Papers/leakage-control-journal.pdf) · [Joint dynamic and leakage mapping](https://researchportal.hkust.edu.hk/en/publications/minimizing-the-dynamic-and-sub-threshold-leakage-power-consumptio/) · [Fine-Grain Dynamic Leakage Reduction](https://publications.csail.mit.edu/lcs/pubs/pdf/MIT-LCS-TR-832.pdf)
- Ghosh and Touba use memory traces and internal switching to select parity-check matrices for memory ECC. Here the matrix and XOR computation are frozen. ACT establishes hardware selection using embodied and operational carbon. The focused search found no primary source combining a fixed SECDED code's nullspace, boundary-conditioned internal XOR activity, standby state, and lifecycle selection. That gap alone gives no evidence of a useful new capability. [Low-power memory checkers](https://users.ece.utexas.edu/~touba/research/jlpe05.pdf) · [ACT paper](https://mariamelgamal.com/assets/pdf/ACT_ISCA2022.pdf) · [ACT implementation](https://github.com/facebookresearch/ACT)

## Mechanism · N1-G00

D0 captures both input buses on every nonreset clock. D1 captures encoder payload only on a valid write and decoder word only on a valid read, otherwise writing zero into the respective input registers. E uses those isolations and shares a parity generator through a mux. The exact seed-17 SKY130HD TT, 1.8 V, 25 °C and 10 ns routes pass detailed route, setup, and hold. Method B uses post-route SPEF and zero-delay internal VCD activity. [Parent physical records](../../campaigns/phase3_joint_optimization_r1/results/physical_results.csv)

| Control | Area (µm²) | Setup / hold WNS (ns) | Low-HD alternating (pJ/op) | Uniform mixed interleaved (pJ/op) | Same mixed multiset blocked (pJ/op) |
|---|---:|---:|---:|---:|---:|
| D0 unisolated | 16,607.2 | +5.969 / +0.411 | 33.102 | 64.826 | 58.720 |
| D1 zero clamp | 17,132.7 | +5.380 / +0.403 | 52.490 | 59.793 | 48.757 |
| E shared parity | 17,643.2 | +4.319 / +0.465 | 57.907 | 67.015 | 54.674 |

All reported comparisons matched the archived transaction counts and regenerated fixture hashes. Low-HD alternates 500 writes and 500 clean reads. The two payload streams use distinct seeds and flip three payload bits per stimulus cycle, including cycles when their path is inactive. Uniform uses independent SplitMix64 streams with the same alternating schedule. Average adjacent raw decoder-word Hamming distance is 7.02 for low-HD and 36.00 for uniform. Correlated repeats a byte lane across the payload and XORs the index group. The interleaved mixed trace uses a 16-operation pattern with clean and injected-fault reads, writes, and idle. Blocked sorts exactly those transactions by operation class. Their marginal active decoder one rate is the same, 0.4979, while their boundary-conditioned rates and frequencies differ. The power windows include four drain cycles. [Phase III workload generator](../phase3/workload.py)

Low-HD isolation adds 19.388 pJ/op relative to D0. About +13.89 pJ/op is in the Method B combinational group, +5.68 pJ/op in sequential, and −0.19 pJ/op in clock. The D1 waveform places all settled encoder parity and decoder syndrome toggles in active-to-inactive or inactive-to-active bins. The corresponding load-weighted switching proxies are 0.824 and 1.132 pJ/op. This supports isolation boundaries as a mechanism while leaving the full power difference attributable only at the group level. The per-net accounting identifies encoder parity, decoder syndrome, input isolation/reset, correction/status, sequential, and clock logic. Shared nets are counted once. [Boundary activity](../../campaigns/phase4_codeword_isolation_r1/boundary_switching.csv)

| Workload | Decoder AA / AI / IA / II | Boundary fraction | Input λ₁ | RTL XOR λ₁ | Decoder parity share of D1 | Optimistic saving as share of D1 |
|---|---:|---:|---:|---:|---:|---:|
| Uniform alternating | 0 / 500 / 500 / 4 | 99.60% | 0.5004 | 0.4721 | 4.01% | 0.081% |
| Correlated alternating | 0 / 500 / 500 / 4 | 99.60% | 0.4955 | 0.4673 | 3.91% | 0.101% |
| Low-HD alternating | 0 / 500 / 500 / 4 | 99.60% | 0.4911 | 0.4738 | 4.03% | 0.090% |
| Mixed interleaved | 187 / 376 / 376 / 65 | 74.90% | 0.4989 | 0.4765 | 4.49% | 0.058% |
| Mixed blocked | 561 / 2 / 2 / 439 | 0.40% | 0.5243 | 0.4899 | 3.33% | 0.005% |

λ₁ is the mean probability of one conditioned on the last active operand at entry or the first active operand at exit. The raw derivation records each bit and node by direction. The optimistic saving assigns each mapped parity net its own best inactive value, without requiring a common clamp or charging its control costs. It uses nominal Liberty sink plus matched SPEF wire loads and counts settled toggles as $CV^2/2$. Under that fixed-cone model, granting removal of *all* baseline internal and leakage power in the parity cone still raises the largest development projection only to 2.025% of total Method B energy. The looser ceiling that deletes all power in decoder-tagged capture, combinational, and downstream cells is 44.4–49.3%. It includes required sequential service and gives no estimate of its recoverability. Decoder opportunity exceeded encoder opportunity on every development trace under the independent-net switching bound. The decoder also exposes the nullspace constraint, so the candidate screen used that path alone. [Boundary opportunity and assumptions](../../campaigns/phase4_codeword_isolation_r1/boundary_opportunity.csv)

## Fixed-matrix objective · N1-G01–G03 and S02–S03

For the archived row-balanced Hsiao matrix, wire bits 0–63 carry the payload and bits 64–71 carry the systematic checks. With $H=[P\ I_8]$, $c=d\mathbin{\vert}(Pd\ll64)$ makes $Hc^T=0$ over GF(2). The encoder domain is an unconstrained 64-bit payload. The decoder domain is 72 bits, either unconstrained for an analytical ablation or parameterized by the 64 payload bits for C1 and B7. The all-one decoder clamp has syndrome `ff`. Zero already satisfies the constraint. A valid codeword keeps inactive syndrome and decoded status zero. A nonzero word can change the raw echo and data ports when read-valid is low. The parent proof checks those ports according to the valid contract. Candidates with nonzero inactive syndrome are screening ablations with no admission for an unmasked external interface.

Let $g_i(x)=a_i^T x$ and let $n_{i1}$ count ones for that form across the $N$ boundary operands. The contribution to $J(c)$ is $w_i n_{i1}$ if $g_i(c)=0$ and $w_i(N-n_{i1})$ otherwise. Summing $w_i\min(n_{i1},N-n_{i1})$ gives the independent-node lower bound. Bitwise majority minimizes the analogous unweighted input Hamming objective. A uniformly sampled operand makes each nonzero linear form balanced on its domain, by pairing each operand with its translation by a vector on which the form is one. For a uniform clean codeword this applies to nonzero restrictions to $\ker H$. Forms in the row space of $H$ are identically zero there, already matched by zero clamp. The 141 nonzero restrictions in the decoder RTL averaged 0.4989 ones on the archived uniform boundary operands. An exhaustive 4-bit example confirmed the uniform prediction and checked the bounded search against 16-point and 8-point optima.

The Icarus 13 source check compared all 141 encoder and 149 decoder RTL XOR nodes, plus eight outputs per module, on zero, every basis operand, and 16 dense operands per domain. After accounting for inversions, 146 encoder and 129 decoder mapped parity nets in D1 matched the extracted coefficients and routed waveforms. The 1,536-evaluation search used the same pooled development traces and deterministic restart policy for each optimized objective, including zero, one within the domain, and majority-derived starts. Gaps are measured against the independent-node lower bound. The unrestricted exact search space contains every constrained solution.

The joint objective summed the matched parity switching proxy and qualified downstream leakage multiplied by the 2,394 inactive cycles in the pooled development profile (23.94 µs). Leakage entered every B6 and C1 objective evaluation. Each row below is a fixed D1 mapping estimate with its own input vector. The denominator for the joint estimate covers the same pooled boundary events and inactive durations.

| Patch ID and objective | 72-bit clamp | Syndrome | Parity transition proxy (pJ) | Conditional cone leakage (nW) |
|---|---|---:|---:|---:|
| B0 zero | `000000000000000000` | 00 | 4,364.073 | 2.0007 |
| B1 one | `ffffffffffffffffff` | ff | 7,698.329 | 1.4787 |
| B2 input majority | `7e8a039561b581d071` | 30 | 5,670.253 | 1.7858 |
| B4 and B6 unrestricted transition and joint | `e7200c76e3d5e20f4d` | 00 | 4,348.589 | 1.7176 |
| B5 minimum-leakage search | `7fffdffbffdffffeff` | 67 | 6,735.381 | 1.4315 |
| B7 and C1 codeword transition and joint | `3c9a2b98347c5cac4a` | 00 | 4,315.173 | 1.6901 |

The independent-node lower bound is 4,288.095 pJ, leaving 27.078 pJ for C1 and 60.494 pJ for B4 and B6. C1 saved 48.900 pJ in the pool against zero. C1 was available to B6's search space and its improvement over the observed B6 result demonstrates a difference between heuristic search trajectories. It establishes neither an advantage over the unrestricted optimum nor better characterization efficiency. B3 retention and D0 unisolated have no static vector. B8 needs a matched set of admitted architectures and lifecycle costs. [Objective comparison](../../campaigns/phase4_codeword_isolation_r1/sustainability_objective_comparison.csv)

| Workload | C1 input / RTL XOR reduction (%) | B2 parity saving (pJ/op) | B3 retention parity saving (pJ/op) | B6 parity saving (pJ/op) | C1 parity saving (pJ/op) |
|---|---:|---:|---:|---:|---:|
| Uniform alternating | +0.472 / −0.563 | −0.347 | +0.578 | +0.0078 | +0.0097 |
| Correlated alternating | −0.062 / −3.562 | −0.375 | +0.571 | +0.0045 | +0.0140 |
| Low-HD alternating | −0.911 / −1.309 | −0.386 | +0.753 | +0.0053 | +0.0174 |
| Mixed interleaved | +0.059 / −0.382 | −0.251 | +0.533 | −0.0060 | +0.0064 |
| Mixed blocked | −0.010 / +0.010 | +0.001 | +0.004 | +0.0003 | +0.0001 |
| Held-out read-dominated | +0.152 / +0.252 | −0.153 | +0.287 | −0.0003 | −0.0035 |
| Held-out write-dominated | −4.406 / −4.161 | −0.103 | +0.158 | +0.0033 | +0.0063 |
| Held-out bursty | −0.679 / −1.869 | −0.257 | +0.515 | +0.0042 | −0.0100 |

These are proxy differences from zero clamp. Negative values indicate increased transitions or switching. Bursty is the worst held-out case for C1 and has 775 idle cycles and 225 useful operations. The separate all-idle trace has no per-operation denominator. Two diagnostic permutations held the blocked schedule, payload multiset, and fault schedule fixed while moving clean-read LSB values to the boundaries. They moved C1's parity change from +0.000088 to −0.000008 pJ/op in savings. The permutations also change local data adjacency. They were evaluated after the freeze and contribute no hardware or deployment evidence. [Development, held-out, and diagnostic rows](../../campaigns/phase4_codeword_isolation_r1/clamp_screening.csv)

## State-dependent power · S00

The exact pinned Liberty has conditional leakage groups, Boolean `when` expressions, nominal pin loads, and internal-power tables. At each of four static input states for NAND2, XOR2, and XNOR2, OpenSTA agreed with the independently evaluated conditional entry in watts. Its reported dynamic components were zero. The evaluator rejects unresolved or overlapping conditions and rail-scoped groups without qualified aggregation. The archived replay and the evaluator use the same 1 nW Liberty unit. The zero-clamp D1 replay also matched the independent 545-cell decoder downstream estimate at 2.000718 nW. D1's full codec clocked-idle power is 2.785 mW, including 6.877 nW in reported leakage. The S00 parser and link failures and the first RTL compile in the wrong language dialect are retained. [Qualification table](../../campaigns/phase4_codeword_isolation_r1/state_dependent_power_qualification.csv)

- **H-S1:** Two valid vectors, zero and C1, differ by 0.311 nW of predicted conditional leakage in the matched downstream cone. C1's complete clocked-idle power is unavailable.
- **H-S2:** B5 reduces cone leakage further and pays more in transition switching. Transition and leakage objectives can prefer different vectors under this model.
- **H-S3:** The fixed-vector preference changes across trace families. The matched interleaved/blocked control establishes operation-order sensitivity. A numerical idle-duration preference boundary awaits matched candidate power.
- **H-S4:** Lifecycle selection could change the decision if the candidates had different admitted manufacturing or operational costs. This experiment found no sustainability-driven choice in the qualified screening objective.
- **H-S5:** A static constant needs no extra retention register in the clamp expression. The compared static vector had no material benefit, and retention's complete implementation cost is unavailable.

## Crossover and lifecycle · S04–S08

For equal active behavior, set $\Delta E=E_{\mathrm{entry},A}+E_{\mathrm{exit},A}-E_{\mathrm{entry},B}-E_{\mathrm{exit},B}$ and $\Delta P=P_{\mathrm{idle},A}-P_{\mathrm{idle},B}$. The difference is $\Delta E+t\Delta P$. A positive $t^*=-\Delta E/\Delta P$ exists when the signs oppose. Equal power leaves an energy tie or a fixed preference. Equal transition energy yields a tie at zero and the lower-power choice at positive durations. A negative root gives a fixed preference for all nonnegative durations. Different idle states contribute the sum of their power-times-duration terms over disjoint intervals. If an active measurement includes entry and exit, those costs are counted within that measurement.

At deployment scale, active useful operations, event count, and the inactive-duration distribution determine energy over the lifetime. Adding incremental manufacturing and multiplying disjoint operational energy windows by their grid intensities gives the scoped lifecycle comparison. With one positive grid intensity and equal manufacturing, lifecycle ranks total energy in the same order. Exact ACT-style selection on the complete same candidate set would be an oracle under those assumptions. The Phase II+ fixed-die, allocated-area, and marginal-growth models require admitted implementation inputs. Their TSMC wafer-category factors remain proxies and a calibrated SKY130 manufacturing inventory is unavailable. [Phase II+ assumptions](../phase2_plus/sustainability/scenario_assumptions.yaml) · [Phase II+ lifecycle implementation](../phase2_plus/lifecycle.py)

## Gate decision

The boundary mechanism is observable. Its recoverable parity switching is small across traces, and the codeword constraint adds the same zero-syndrome property already available with zero clamp. It provides no material advantage over the unrestricted joint screen or the transition-only codeword. The sustainability, hardware, robustness, and publication criteria were unmet within this fixed code, mapping, and workload profile.

The inherited D0, D1, and E qualification receipts pass the declared service universe of one clean mask, 72 single errors, and 2,556 double errors, with the parent temporal reset and transaction checks. N1-G04 through G07 and S05 through S07 stayed gated. There are no candidate RTL equivalence results, routes, independent layouts, full entry/exit energy measurements, or numerical lifecycle costs. The crossover and carbon tables retain unavailable fields. Method C remains unavailable, and the zero-delay analysis covers settled switching. [Manifest](../../campaigns/phase4_codeword_isolation_r1/manifest.json) · [Cost matrix](../../campaigns/phase4_codeword_isolation_r1/sustainability_cost_matrix.csv) · [Crossover](../../campaigns/phase4_codeword_isolation_r1/idle_duration_crossover.csv) · [Lifecycle decision](../../campaigns/phase4_codeword_isolation_r1/sustainability_decision_matrix.csv) · [Regret](../../campaigns/phase4_codeword_isolation_r1/carbon_selection_regret.csv)

## Reproduction

The run uses the original six-hour window and stores receipts in `G:/GREEN-ECC-PHY/experiments/phase4_n1`. The drive had 76.39 GB free at preflight and Phase IV retained 14.5 MB. The first development iteration consumed its trace iterator before counting inactive cycles. It is excluded in the archive. The corrected development selection was frozen before any held-out candidate report was produced. [Replay and verification commands](../../campaigns/phase4_codeword_isolation_r1/README.md)

The parent is `0a8b6a92580538a6e071e8a6acc2ac6c14577055`. The preregistration commit is `43b81dae3dc59e945dcd27ef194fceb9efa43d3c` and the evidence commit is `84d04ec4e3314f9e7b389e91bef3e1e3a4c3696f`. [Research branch](https://github.com/wellitsabhinav/Error-Code-Correction/tree/research/phase4-codeword-isolation)
