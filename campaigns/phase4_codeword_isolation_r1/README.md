# GREENS Phase IV-N1

The [contract](contract.json) fixes the Phase III parent, service, development and
hold-out split, six-hour budget, and stop conditions. Phase III receipts and
raw inputs are read-only. The new raw directory is
`G:/GREEN-ECC-PHY/experiments/phase4_n1` (`/mnt/g/GREEN-ECC-PHY/experiments/phase4_n1`
inside AutonomousEDA).

Run from the repository root.

    python research/phase4_n1/preflight.py --init
    python research/phase4_n1/qualify.py
    python research/phase4_n1/replay.py development
    python research/phase4_n1/screen.py development
    python research/phase4_n1/replay.py held_out
    python research/phase4_n1/screen.py held_out
    python research/phase4_n1/package.py --publish

Initialization records the original start, deadline, contract hash and free
space. Resuming uses that receipt. A contract or parent-artifact hash mismatch
blocks promotion. The experiment uses the exclusive ECC codec boundary and
retains the Phase III SRAM integration as a separate implementation identity.

    python research/phase4_n1/package.py
    python research/phase4_n1/package.py --recompute

Both checks are read-only and can use the retained raw evidence after the
execution deadline. The second also recomputes the development selection and
the waveform and screening outputs. The [manifest](manifest.json) binds
the raw receipts to the derived tables. CSV blanks indicate unavailable
measurements or inapplicable quantities. See the [research report](../../research/phase4_n1/RESULTS.md).
