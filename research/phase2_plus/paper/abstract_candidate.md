# Provisional research-status abstract

Power and carbon choices for equal-service memory ECC depend on the
physical implementation and workload. This study rebuilt combinational
and pipelined SECDED on one matched SKY130HD seed and compared
primary-input propagation with activity from a routed zero-delay gate
simulation. Both estimates favored the reconstructed combinational design.
Its internal-activity estimate was 52.620 pJ per simultaneous codec
pair, versus 79.733 pJ for the pipeline. The frozen historical
implementations had the opposite ordering.

Separately, a four-seed SRAM cohort showed a read/idle trade-off under a
fixed-die model. For two seeds, the logic-only pure-read preference
changed at approximately 8% and 12% utilization. Historical codec
energy and a public mature-wafer proxy put the reference allocated-area
payback at 3.24 years at 1% utilization and the US-average grid. Dynamic
timing-check qualification, routed delayed activity, and calibrated
whole-memory carbon are open. The current study supports conditional
decisions and leaves publication novelty unestablished.
