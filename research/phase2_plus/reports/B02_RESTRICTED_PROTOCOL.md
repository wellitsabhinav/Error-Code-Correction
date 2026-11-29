# B02 draft protocol for restricted delay-aware power

**Production eligibility is blocked.** This draft needs scientific approval
before it can change the earlier production readiness gate. The independent
zero-delay activity import has its own admitted evidence and scope.

## Evidence matrix

| Requirement | Existing evidence | Production state |
|---|---|---|
| Matching layout, netlist, Liberty and parasitics | Reconstructed seed-17 pair, with output hashes and direct setup and hold checks | Available |
| Observable cell-path and wire timing | Icarus 13.0 upstream tests, SKY130 BUF/XOR fixture and combined five-arc synthetic control | Qualified only on the exercised synthetic models |
| Rise/fall asymmetry and multiple sinks | Combined control produced 1,100 ps and 1,200 ps XOR hazard pulses and the expected sequential samples | Qualified in common ns annotation |
| SDF timescale conversion | Equivalent ps input missed the expected sample | Failed |
| Dynamic timing-check and notifier behavior | Deliberate violations left the notifier at zero and v13 emitted timing-check warnings | Failed |
| Conditional and negative timing checks | Pinned Icarus parser reports unsupported timing constructs. Actual routed SDF contains explicit setup, hold, and width checks. | Unavailable |
| Full routed cell timing model compatibility | Functional Liberty-derived models passed zero-delay operation checks | Open for assembled timing models |
| Full routed delay annotation coverage | [Construct inventory](../processed/sdf_annotation_coverage.csv) counts the required arcs. Bound instance and arc observations are unavailable. | Blocked |
| Power-ready activity and pin coverage | Validated matched import of the 1,000-operation B waveforms | Available for zero delay |
| Delayed waveform X/Z, correctness and convergence | Delay-aware production activity unavailable | Blocked |

## Restricted eligibility proposal

1. Build a versioned timing-model map for every referenced routed cell.
   Require compatible port definitions and behavior, actual IOPATH and
   INTERCONNECT instance matches, exact observed annotation coverage, and
   reviewed diagnostics for the chosen netlist and SDF. Use a negative control
   with intentionally unmatched hierarchy and preserve its logs.
2. Preserve the post-route setup and hold reports, path constraints, reset
   behavior, and route status. Have both timing analyses reviewed independently.
   Use conservative common clock points and explicitly record unsupported
   setup, hold, width, recovery, or negative checks.
3. Run the alignable encoder and decoder scoreboards at two or more
   timing-safe clock points. Verify completed counts, expected latency,
   window delimiters, and absence of unexplained X/Z. Preserve positive and
   negative pulse controls and include a trace-length convergence check.
4. Inspect exact activity sources before and after the power report.
   Maintain a name and bit mapping for actual routed annotations. Quantify
   unsupported pins, stable known bits and full internal coverage. Retain the
   power-import waveform in compressed, byte-verifiable form.
5. Place restricted evidence under a new protocol revision. It can support
   a power sensitivity question within the qualified scope. Dynamic timing
   qualification and silicon measurement remain separate requirements.

The cached image contains functional and synthesis models. It lacks a
qualified full timing-model set for the reconstructed netlists. The reviewed
OSS CVC fork at `1c5e043ec33ef6f1fdbf38565501c944893a83cf` carries a modified
Artistic license with explicit acceptance and redistribution terms, and its
fork README disclaims open-source status. Its public source and license were
inspected. There is no CVC execution result in the open-source-only tool
population. [Tachyon quick start](https://www.tachyon-da.com/wp-content/uploads/2014/12/oss-cvc-quick-start-061014.pdf) ·
[Reviewed fork](https://github.com/cambridgehackers/open-src-cvc/tree/1c5e043ec33ef6f1fdbf38565501c944893a83cf)
