# GREENS Phase IV-N1

The [contract](contract.json) fixes the Phase III parent, service, development and
hold-out split, six-hour budget, and stop conditions. Phase III receipts and
raw inputs are read-only. The new raw directory is
`G:/GREEN-ECC-PHY/experiments/phase4_n1` (`/mnt/g/GREEN-ECC-PHY/experiments/phase4_n1`
inside AutonomousEDA).

Run from the repository root.

    python research/phase4_n1/preflight.py --init

Initialization records the original start, deadline, contract hash and free
space. Resuming uses that receipt. A contract or parent-artifact hash mismatch
blocks promotion. The experiment uses the exclusive ECC codec boundary and
retains the Phase III SRAM integration as a separate implementation identity.
