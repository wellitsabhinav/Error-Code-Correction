# Scope and derivations

## Protection service

Both codecs implement a systematic binary `[72,64,4]` code. The reference constructs `G = [I | P]` and `H = [Pᵀ | I]`, verifies `HGᵀ = 0` over GF(2), and tests all 72 one-bit and 2,556 two-bit mask syndromes. The all-zero syndrome denotes any valid codeword. Each one-bit syndrome selects a distinct bit. Every two-bit syndrome is nonzero and outside the set of single-bit syndromes. Those statements are independent of the original payload because `H(c + e)ᵀ = Heᵀ`. The reference permutation for positional Extended Hamming maps the systematic matrix to the RTL codeword positions.

This proves the declared service for the code definitions. The parent RTL checks exercise the implementation on all weight-zero through weight-two masks for two payloads, with a weight-three diagnostic, reset and valid sequencing. The present zero-delay gate checks exercise fresh deterministic payloads on each extracted layout. Each workload checks the registered encoder, decoder echo, flags, payload when delivery is required, and request and response counts. Of the 59,640 weight-three masks, 45,304 Extended Hamming syndromes and 34,164 Hsiao syndromes alias a single-bit syndrome. Those are reference-matrix counts. A probability or field-correction claim would require a fault distribution and implementation-level evidence.

## Physical admission and operation energy

The workload runner reopens the exact parent routed ODB, SDC and SPEF and independently verifies the mapped netlist and functional cell models. The 10 ns target, seed 17, 1 ns I/O delays and 1 fF load match the parent. ASAP7 uses an additional slow-library replay with the same TT parasitics. The normalized table identifies the distinct corner and records its own setup and hold slack, total negative slack and violation counts.

The four active streams are encode, clean decode, one-bit correction and two-bit detection. In each stream the other data path is held constant while the shared pipeline stays clocked. Each measured window lasts 2,560 ns with 256 admitted and completed requests. Idle keeps the clock running with invalid inputs held at zero or a fixed nonzero state. Its request count is zero.

For power component `c` in operation `j`, the derived energy is `E[j,c] = P[j,c] · T[j] / N[j]` in joules. This uses the full active-window power, including the clock and static power during the measured window. Idle enters through watts and idle duration. A qualified signal result requires zero detailed-route markers, nonnegative setup and hold worst slack, zero setup and hold total negative slack and endpoints, verified activity counts, and the declared VCD annotation coverage. The decision set also requires successful completion of the parent flow. GF180's signal diagnostics survive its recorded power-grid failure.

For active request fractions `w[j]` with `sum(w) = 1`, the mean energy is `Ē = Σⱼ w[j] E[j,total]`. The Hsiao minus Extended Hamming comparison is linear in the same fractions. For encode fraction `x` and clean-decode fraction `1 − x`, the tie is `x = −ΔE[decode] / (ΔE[encode] − ΔE[decode])` when the endpoint differences have opposite signs. Each primary Pareto set minimizes standard-cell area, mean active energy and the specified idle power within one platform and replay corner.

## Storage experiments

The schematic is a cross-coupled 6T cell initialized to `(Q, Q̅) = (VDD, 0)`. Both bitlines use ideal sources at `VDD`. The hold case keeps the wordline low. The read-bias case raises it before the pulse and reports the low-node rise after settling. The read probe measures disturbance with clamped bitlines. A sense amplifier and a charge-distributing array require their own simulation.

A triangular current sink from the high storage node has duration `τ` and peak `2q/τ`, so its integrated injected charge is exactly `q`. With currents positive out of a storage node, its circuit equation is `C_ext · dV/dt + Σₘ(I_cond,m + dQ_term,m/dt) + I_hit = 0`. The sum is over the connected transistor terminals. Their conduction currents and terminal charges depend on the terminal biases, model and temperature. The terminal charge derivatives couple the two storage nodes to each other and to driving nodes. The charge required to flip the state can therefore depend on pulse duration, restoring drive and wordline bias as well as capacitance.

The threshold search starts with a verified zero-charge baseline, increases charge to find opposite settled states, then bisects. Over the full interval from 6 to 8 ns, the high node must stay at or above 0.65 VDD and the low node at or below 0.35 VDD. A reported bracket has a recovered lower endpoint and flipped upper endpoint at maximum steps of both 2 ps and 1 ps. The endpoints certify those two simulated observations. A single crossing between observations is a local interpretation, with timestep sensitivities and unbracketed states kept in the records.

The stock planar decks supply their intrinsic charge and leakage behavior. In the ASAP7 sensitivity runs, geometry, added load, voltage, temperature and corner keep separate identities. The two compact-model interventions disable gate-channel tunneling or GIDL separately in the SRAM models. These trials probe model sensitivity on the same circuit. The rail-plus-bitline hold power uses signed source currents, so the reported value depends on source bias, the model and numerical leakage floors at small currents. The SRAM compact-model experiments have their own identity and do not allocate currents to Liberty power or predict the mix of ECC fault classes.

## Deployment carbon

Let lifetime `T` be in seconds, utilization `u` be the fraction of clocked time serving useful requests, active rate `r` be in requests per second, and grid factor `g` be in kgCO₂e/kWh. For one powered codec with one specified idle input state,

```text
completed_requests = T u r
active_J = T u r Ē
idle_J = T (1 − u) P_idle
C_op = g (active_J + idle_J) / 3,600,000
```

The reference uses five Julian years, `u = 0.25`, `r = 100 MHz`, the eGRID2023 U.S. total factor and idle zero. Each workload also sweeps four utilization values, three grid factors and two idle anchors. These 24 cases are declared scenarios. Use the selected eGRID factors as location-based historical inputs. [Frozen source ledger](../../research/phase2_plus/sustainability/sources.csv) · [EPA eGRID summary data](https://www.epa.gov/egrid/summary-data)

For a cap `B`, a nonnegative attributable embodied burden `C_emb` is feasible if `C_emb ≤ B − C_op`. The robust cap tightens the right-hand side to `B − max(C_op)` across the specified scenarios. Both quantities are unavailable when the operation burden already exceeds the cap. For an admitted pair, the signed extra embodied burden that Hsiao can carry at equal total carbon is `C_op,EH − C_op,H`. This is a crossover condition, with no sign or magnitude assumed for the actual embodied difference. The result table gives the crossover range over the matched scenarios.

An actual lifecycle result needs an allocation for a matching manufacturing inventory, yield and die boundary, plus any package, system and end-of-life terms claimed. A whole-memory result also needs a common organization, matched data and ECC macros, operational characterization for the exact read and write windows, and physical admission. Until those operands are available, the corresponding fields remain null.
