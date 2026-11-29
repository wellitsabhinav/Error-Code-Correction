# GREENS Phase II+

[Research report](PHASE_II_PLUS_RESEARCH_REPORT.md) · [Campaign status](STATUS.md) ·
[Preregistered contract](../../campaigns/phase2_plus_r1/contract.json)

The experiment reconstructs the standalone SECDED pair on a new physical
identity, checks simulated activity import on that pair, and evaluates
manufacturing and deployment scenarios for the frozen standalone and
SRAM-integrated cohorts. The treated workloads, unit of service, evidence
class, and admission rules accompany each result.

## Reproduce the research analysis

Use Python 3.11 or later for the Phase II+ runner. From the repository root
with the pinned evidence blobs available:

```powershell
python research/phase2/scripts/validate_phase2.py
python -m pytest -q research/phase2_plus/tests research/phase2/tests
python research/phase2_plus/scenarios.py --output tmp/phase2_plus_carbon
```

The full scenario rows are produced under the output directory. A subset of
the small, derived tables is tracked in [processed](processed/). The existing
ISCAS verifier can run on a full checkout or through A03's selective snapshot.

The publication tables and vector figures can be regenerated from the
completed campaign on the experiment drive:

```powershell
python research/phase2_plus/publish_results.py
python research/phase2_plus/make_figures.py
python research/phase2_plus/validate_package.py
```

See the [figure index](figures/README.md) and
[provisional publication package](paper/paper_outline.md).

## Inspect an existing campaign

```powershell
python research/phase2_plus/run_campaign.py --status
```

The coordinator defaults to the designated experiment drive. Specify
`--root` for another authorized campaign location. It is intended to run
on one host. WSL and container commands run as its workers. Use
`--initialize` only for the initial setup. The existing checkpoint retains
its start, contract hash and deadline on subsequent calls.

```powershell
python research/phase2_plus/run_campaign.py --resume
python research/phase2_plus/run_campaign.py --gate A03
python research/phase2_plus/run_campaign.py --track carbon
```

A blocked or failed gate can be retried once with `--gate GATE --retry`
within the original deadline when its stated condition is corrected.
The build input hashes and simulator fixture are in
[the simulator contract](simulator/contract.json). Reconstruction and
workload settings are in [the physical contract](physical/contract.json),
the [zero-delay protocol](physical/zero_delay_contract.json), and the
[workload protocol](physical/workload_contract.json). Model acquisition,
placement, activity and verification logs stay in the external campaign.

## Evidence limits

The reconstructed physical pair is post-route tool evidence. Synthetic delay
results apply to the exercised circuits, timescales and simulator arguments.
The SRAM campaign has ECC and wrapper logic power only. The manufacturing
comparisons use declared wafer-category proxies and hypothetical integration
geometry. The historical DATE workload counts simultaneous independent
encoder and decoder requests, while the SRAM workload counts memory-side
operations at its separate logic boundary.
