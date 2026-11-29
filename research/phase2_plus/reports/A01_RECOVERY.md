# A01 physical evidence recovery

| Source or search | Result |
|---|---|
| Published historical archive manifests | Aggregate hashes and member names are retained |
| DATE Revision 2 run archive | MISSING |
| DATE breadth-remediation archive | MISSING |
| Authorized desktop project, archive, and backup roots | No matching archive in the bounded search |
| AutonomousEDA project and archive paths | No matching archive in the bounded search |
| GitHub releases | No release assets |
| GitHub Actions artifact metadata | 35 entries examined, with no matching DATE physical bundle |
| Project Git history and tags | Retained configurations, source identities, reports and archive manifests |
| Reconstructed seed-17 pair | RECONSTRUCTED under a new physical identity |

The [archive manifests](../../../archives/README.md) and
[Phase II member inventory](../../phase2/manifests/archived_physical_references.json)
identify historical routed Verilog, constraint and SPEF bytes. The selected
Revision 2 manifest has no SDF members. Physical files for another campaign
carry their own identities and cannot fill these gaps.

The bounded search stopped after the scoped locations and metadata were
examined. The first inventory attempt failed on a manifest filename lookup.
The corrected attempt kept that raw failure and verified the archive names
and hashes before declaring both archives missing. The matching RTL and the
matching TT Liberty enabled a new [reconstruction](../physical/contract.json).
The replacement ORFS image has a different digest. The new run retained the
synthesis and route outputs, final ODB, Verilog, SDC, SPEF and SDF, timing
paths, and power reports on the experiment drive.
