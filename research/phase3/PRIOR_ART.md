# Prior art and comparison controls

Ghosh, Basu and Touba optimized SECDED checker power by selecting columns
and their assignment to data positions. They permuted the standard Hamming
matrix and, for Hsiao(72,64), also selected eight of the 56 weight-five
columns after including every weight-one and weight-three column. The
read/write checker reused a parity generator for writes and read syndrome
formation. The study treated temporal and spatial correlations in memory
access traces as opportunities to reduce transitions. [Primary paper, sections 2–3](https://users.ece.utexas.edu/~touba/research/jlpe05.pdf)

Their objective combined XOR output transitions, two-input XOR count,
and parity-network depth balance. They minimized multiple-output logic
with SIS, used a genetic algorithm and simulated annealing, and tested
against 100 random minimum-weight or standard-matrix permutations on ten
SPEC and MediaBench memory traces obtained with SimpleScalar. Inputs were
assumed synchronized. Their transition estimate accounted for neither
glitch power nor leakage. They reported peak reductions of 27% for Hsiao
and 41% for Hamming under those assumptions. [Primary paper, sections 4–6](https://users.ece.utexas.edu/~touba/research/jlpe05.pdf)

| Work | Established capability | Phase III control |
|---|---|---|
| Hsiao minimum odd-weight SECDED | Distinct, nonzero odd columns give SECDED. Low column weight and balanced rows reduce circuit cost proxies. | Canonical minimum-weight selection and a 27-ones-per-row minimum-weight selection. [Hsiao](https://people.eecs.berkeley.edu/~kubitron/courses/cs252/handouts/papers/hsiao70.pdf) |
| Ghosh, Basu and Touba | Trace-conditioned reranking of Hamming and Hsiao matrices and sharing of write/read parity generation. | B4 approximates the assigned Hsiao matrix search using synthetic traces, transition-conditioned allocation and deterministic swaps. The objective counts complete equation transitions. It uses neither their SIS implementation nor their published traces or GA/SA settings. E implements the known single-service parity reuse as a control. [Ghosh et al.](https://users.ece.utexas.edu/~touba/research/jlpe05.pdf) |
| Binary linear circuit optimization | Common-subexpression elimination, XOR count and depth trade-offs, and broader linear synthesis heuristics. | B5 reuses GREENS's deterministic repeated-pair extraction. C tests a capped-depth graph with ordering by empirical pair activity. [Boyar et al.](https://csrc.nist.gov/pubs/journal/2013/04/logic-minimization-techniques-with-applications-to/final) · [Depth-constrained linear optimization](https://pmc.ncbi.nlm.nih.gov/articles/PMC6463518/) |
| Operand isolation | Data-path activity suppression can save dynamic energy and incur gating area, timing and switching costs. | D and the SRAM22 adaptation test active access gating. Read syndrome verification stays on the read path. [Münch et al.](https://past.date-conference.com/proceedings-archive/2000/DATE00/PDFFILES/09A_4.PDF) |
| Low-power SRAM codec placement | Parity and syndrome computations already share logic in both external checker and in-memory implementations. Macro power and peripheral savings depend on the integration boundary. | Run operation-conditioned traces on a fixed service. Record circuit-only and SRAM-integrated observations with distinct IDs. [Ghosh et al.](https://users.ece.utexas.edu/~touba/research/jlpe05.pdf) · [Li et al.](https://www.sciencedirect.com/science/article/abs/pii/S0026269223001088) |
| Pipeline partitioning and physical optimization | Registers shift critical paths and add sequential and clock load. Place, route and mapping controls can change delay and size. | Compare pipeline cuts at the same initiation interval and latency and collect clock group costs. Apply setup and hold checks directly. [Prior GREENS register analysis](../phase2/repository_audit.md) · [OpenROAD project](https://openroad.org/openroad-key-milestones-on-the-road-towards-good-ppa) |
| ACT | Architectural selection can use both manufacturing and operational carbon and can choose different hardware from a performance or efficiency objective. | Compare the tested Phase II+ wafer models and reduced ACT area model on admitted Phase III routes. [Gupta et al.](https://mariamelgamal.com/assets/pdf/ACT_ISCA2022.pdf) · [ACT model](https://github.com/facebookresearch/ACT) |
| GREENS | The Phase II+ reconstructed standalone ranking and frozen SRAM results already establish estimator and workload boundaries. The earlier campaign found conditional carbon reversals. | Use the hash-verified parent routes where compatible. Use new physical outcomes for every generated implementation. [Phase II+ report](../phase2_plus/PHASE_II_PLUS_RESEARCH_REPORT.md) |

Matrix assignment, sharing, operand isolation and conditional carbon
selection are established. The testable addition is whether inexpensive
joint matrix/graph/locator screening plus mapped feedback produces a
better admitted implementation under equal evaluation budgets. Claims
about a broader optimization advantage require positive baseline and
held-out comparisons.

Register retiming with fixed logical latency and minimum state is
established. The Phase III output-retiming experiment preserves the
existing raw-codeword echo and reuses its registered bits for external
correction. Its contribution is the matched physical evidence for that
ECC interface. [Leiserson and Saxe](https://dspace.mit.edu/entities/publication/f3476d6e-5651-41e5-a2fd-61d9695562e7)
