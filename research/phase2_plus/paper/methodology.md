# Methodology

## Define the useful service

The standalone matched pair corrects weight-one errors and detects
weight-two errors in a 72-bit codeword with 64 useful bits. One operation
is a simultaneous independent encoder and decoder request. The wrapper
latencies are one and three cycles. Initiation interval is one in both.
The SRAM study uses the inherited 256×64 + 256×8 SRAM22 organization and
a separate logic-only energy boundary. BCH's stronger correction contract
and setup failure place it outside the primary selection cohort.

## Qualify and compare the hardware

Reuse the exact SECDED RTL source hashes and matching TT Liberty with a
separate physical run identity. Preserve the 10 ns SDC, seed 17, route
result, extraction, area, setup and hold WNS. Method A imports the primary
trace. B imports zero-delay internally observed gate activity with the
same window and final parasitics. The scoreboard determines the useful
count. C requires qualified per-instance delay annotation and remains
blocked. For all methods use:

```text
E_op = P_average × observation_time / completed_operations
```

Do not add power group subtotals to component totals. The matched
ground-capacitance proxy counts both binary directions and excludes
coupling and Liberty pin capacitance. Reviewer reproduction uses the
historical SRAM hashes and measured denominator.

## Evaluate deployment decisions

Share scenario parameters across the pair. Bound the service and timing
first. Estimate good dies from the wafer layout approximation and use a
single yield adjustment. Assign manufacturing using a common die outline,
allocated effective area, or marginal enlargement. Convert useful
operation and disjoint idle energy with the grid for each interval.
Calculate signed lifecycle deltas, exact piecewise crossings and worst
regret. Enumeration describes the tested grid. Sampling inference and
scenario probabilities require additional evidence.
[Assumptions](../sustainability/scenario_assumptions.yaml) · [Evidence table](../processed/README.md)
