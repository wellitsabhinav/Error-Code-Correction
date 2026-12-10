# GREENS Phase III joint ECC optimization

[Campaign contract](contract.json) defines the 24-hour deadline, 8 GiB
persistent and 5 GiB temporary ceilings, single physical worker, common
tool and Liberty identities, fault universe, search budgets and decision
rules. The [Phase II+ parent](../../research/phase2_plus/STATUS.md) remains
the authoritative source of its evidence. This campaign records new
implementations and links reused evidence by artifact hash.

Raw results use `G:/GREEN-ECC-PHY/experiments/phase3` on Windows and
`/mnt/g/GREEN-ECC-PHY/experiments/phase3` inside AutonomousEDA. The coordinator
fixes the original start and deadline. Numbered logs and receipts record
failed and partial runs. Generated RTL and tool results are content-addressed
by the actual inputs that produced them.

Run from the repository root.

    python research/phase3/physical.py preflight
    python research/phase3/physical.py replicate
    python research/phase3/campaign.py design --wait-for-physical
    python research/phase3/power.py baseline --detail
    python research/phase3/power.py generated --detail

The follow-up commands share the same physical and activity locks. Start
each in its own shell after launching the initial design and measurement
commands. The follow-up state stores completed and failed stage outcomes
with the original deadline.

    python research/phase3/continue_campaign.py physical
    python research/phase3/continue_campaign.py activity
    python research/phase3/publish.py
    python research/phase3/make_figures.py
    python research/phase3/validate_package.py --verify-raw

The physical runner verifies the frozen reconstruction source and final
artifacts. The route gate requires detailed-route completion, zero remaining
tool markers and separate setup and hold passes. Method B replays the
same-netlist waveforms and checks counts, input activity, pin coverage
and X/Z time. Its window starts after six reset cycles and ends after four
drain cycles. All outputs use either a completed concurrent codec pair or
one completed exclusive read/write codec operation.

Codeword compatibility requires identical data/parity layout and the
same systematic generator. Row-basis changes keep the codeword unchanged.
A new code with equivalent protection requires re-encoding existing data.
The campaign holds the code fixed during operation.

[Prior art](../../research/phase3/PRIOR_ART.md) records the algorithm and
physical comparison controls.

[Research report](../../research/phase3/PHASE_III_RESEARCH_REPORT.md) ·
[Results](results/README.md) ·
[Retimed SECDED reference RTL](rtl/p3-2332bd7829a6d326f096.v)
