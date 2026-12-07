SQLITE EVENT/ATTEMPT ADAPTER AND CONTROLLED INTERRUPTION STUDY

The ledger is a generic local SQLite adapter for the fixed FaultEstimand plan.
It is not an integration with MCY, DAVOS, FIJI or a physical FPGA instrument.
MCY and DAVOS already provide persistent campaign records. SQLite provides the
atomic database transactions; these are established capabilities, not a new
durability algorithm. The additional contract binds event identity, endpoint,
execution version and a single registered recovery plan to the statistical
workflow.

REPRODUCE

Install the containing package, then run from its root directory:

    python -m unittest discover -s tests -p test_ledger.py -v
    python pilot/interruption_study.py run --output benchmarks/execution_new --seeds 10 --sample-size 64

To replay the recorded recovery selections instead of drawing new ones, add:

    --replay-recovery-seeds benchmarks/execution_v02c/recovery_seed_manifest.json

Version 0.0.2a2 uses the v2 ledger/execution protocol and the eight-case v02c
current-release validation run. The 80-case v02b scientific study is frozen at
producer commit 8b42d812111d77d460209cc04a9c9f84aff3393d (tag v0.0.2a1).
To regenerate that historical study with its recorded draws, use a separate
checkout of that entire commit and its v02b manifest. Current v2 code refuses
legacy v1 ledger reopening and legacy seed receipts; no automatic migration
retrospectively certifies registration timing.

After a completed run, check hashes, ledger states and full scalar outputs
against the previously frozen bit-sliced census, without changing run files:

    python pilot/check_execution.py --run benchmarks/execution_new --output benchmarks/execution_new_verification.json

For a replay using identical recorded recovery draws, add --compare followed
by the new replay directory. The check compares logical tables and recovery
plans, excluding timing, PID, timestamps and binary database identity. Census
labels are used only by this post hoc checker, never by execution workers.

The output directory must be new. The study starts and forcibly terminates only
child Python processes that it creates. Do not point it at an existing field
campaign database. A 1-seed smoke run uses the same script with --seeds 1.
The planned final grid contains both circuits,10 seeds and4 kill barriers per
seed/circuit. Runtime includes process startup, JSON validation, evaluation,
disk commits, waiting for controlled barriers, and reopening. It is not a
performance comparison against another fault-injection tool.

THE FOUR KILL BARRIERS

1. before_begin: terminate before recording the next attempt.
2. after_begin: terminate after the attempt-start transaction is durable but
   before the next event is evaluated.
3. before_commit: evaluate the event, update both verdict/attempt state inside
   a transaction, then terminate before COMMIT. SQLite must discard that
   uncommitted verdict. The evaluation is repeated on recovery; computation
   can be lost even when sampling-unit accounting is correct.
4. after_commit: terminate after COMMIT returns. That resolved event must be
   retained and skipped on resume.

The parent launches the real base interpreter and verifies an early identity
handshake before authorizing graph or database access. It checks that the
barrier-reported PID equals Popen.pid, then calls Popen.kill(),
waits for process exit, then reopens the database. It marks orphan running
attempts as infrastructure_unknown only after confirming that worker exit.
No missing verdict is silently assigned a verified failure. A new attempt can
evaluate the same logical event; the population/sample denominator is unchanged.
This is idempotent accounting, not exactly-once physical or computational
execution. The receipts separately report attempts and lost evaluated jobs.

AFTER EACH INTERRUPTION

Freeze the initial observed-label snapshot. Register one fixed uniform recovery
sample of up to16 unresolved IDs, using a fresh independent secrets.randbits(128)
seed drawn after the snapshot is frozen. The recorded seed manifest makes the
selected IDs reproducible. Statistical design interpretation assumes this draw
was not selected using unrevealed outcomes; the software cannot enforce that
behavior across copied ledgers or external prior investigations.
Actually execute those IDs with the original
scalar gate evaluator and mathematical golden oracle. Execute remaining original
jobs, reopen again, and confirm that a subsequent resume performs no new work.
Compare final selected IDs, labels, unknown counts and numeric inference limits
against an uninterrupted execution of the same64 selected events. Attempt logs
are intentionally different and are not required to be byte-identical.

The original and recovery workers compute directly from the synthesized gate
JSON. They never read the full census CSV. Recovery keeps the circuit, fault,
stimulus and endpoint fixed. There is no physical timing horizon in this static
combinational model. The separate census-based masking study remains a replay;
it must not be described as this actual process-termination experiment.

INFERENCE OUTPUTS

inference_snapshots.csv contains initial, after-recovery and final observations.
It preserves the original planned97.5% completion envelope, a standalone95%
same-label completion envelope, and the precommitted joint95% recovery interval.
The latter is evaluated at initial and after-recovery snapshots. Final additional
revelations are compared using completion envelopes; they are not silently
folded into a differently selected recovery plan. Widths are fractions of the
declared finite logical population. These are software outputs conditional on
the recorded design, not physical failure probabilities.

OUTPUT INVENTORY

specification.json: scope, grid, source hashes, assumptions, timestamp.
execution_cases.csv: durable progress, orphan/extra attempts, lost evaluations,
  actual recovery counts, final agreement and observed wall times.
inference_snapshots.csv and reports/: numeric inference from actual labels.
negative_controls.csv: foreign IDs, conflicting duplicates, ambiguous timeout,
  changed evidence, stale endpoint/engine binding, same IDs with wrong endpoint;
  a different recovery plan is also
  refused in every interrupted campaign.
clean_labels.csv: independently executed uninterrupted reference labels.
worker_runs.jsonl: per-process timing, termination and completion receipts.
plans/: compressed original plans with the complete frame and selected IDs.
recovery_seed_manifest.json: seed, frozen-snapshot hash and drawing/replay source.
ledgers/: final SQLite databases; snapshots/: provenance-bound envelopes,
  recovery plans and exact post-kill event/attempt/transition states.
traces/: append-only transition exports. receipt.json and artifact_manifest.json
  link the calculations and retained files to exact hashes.

API AND STATE MODEL

CampaignLedger(path, plan, execution_binding) validates the immutable plan and
stores its hash, endpoint hash, compact plan summary and execution binding.
The complete original plan is retained separately in plans/. The binding must
contain enough identifiers to detect changes to the local evaluator/oracle.

begin_attempt(event_id, attempt_id) registers a logical execution attempt.
Duplicate identical attempt IDs are idempotent; a live attempt cannot be stolen
by another retry. commit_verdict accepts only adjudicated pass/fail plus oracle
evidence and commits the event/attempt/transition updates atomically. A conflicting
duplicate or changed evidence is refused. Repeating an identical committed
verdict does not add an event or a transition.

mark_infrastructure_unknown requires explicit confirmation that the worker has
stopped. Such an attempt remains in the audit trail and never becomes a failure
label. A replacement attempt must use a new attempt ID. Missing oracle evidence
is an unknown observation, whereas a verified DUT failure must be adjudicated
under the fixed endpoint before commit_verdict is called.

freeze_snapshot saves the current resolved event labels. register_recovery uses
the original plan and frozen snapshot to verify the random selection. It locks
one recovery plan for the entire campaign; re-registering the identical plan is
idempotent, and changing the seed, size or snapshot is refused. First registration
also requires the frozen labels still to be current inside the transaction;
previously unobserved verdicts cannot be added before that registration.
Application-level
bindings and hashes are not authentication against someone editing the database
directly, and cannot prove that an experimenter avoided prior outcome inspection.

export_snapshot returns an envelope binding the plan, endpoint, execution engine
and records by hash. analyze_snapshot(plan, envelope, expected_execution_binding)
checks those bindings before invoking inference. For recovery, obtain the
expected local receipt with ledger.export_registration() and pass it as
registration=receipt to analyze_recovery_snapshots. The method
ledger.analyze_registered_recovery(initial, current=None) obtains that receipt
and the registered plan directly. The transfer function rejects missing or
different registration bindings and requires the current envelope to preserve
every initial verdict. Receipt hashes are not signatures or proof of behavior
outside the ledger. Use these
paths for transferred ledger results. export_records and generic campaign
analysis accepting bare event_id/outcome rows remain trusted-caller interfaces;
bare IDs cannot prove which endpoint produced a result. Plan/binding properties
return defensive copies, and mutation of the original caller dictionaries cannot
rebind an open ledger. Direct SQL changes are outside the supported API.

The v2 execution binding includes the semantic driver that decodes event IDs and
adjudicates the binary verdict, as well as the netlist, scalar evaluator and
mathematical oracle engine. Replay manifests bind the initial full envelope,
parent plan, execution binding and resulting recovery-plan digest. Intentional
seed reuse under changed code is distinct from exact bound replay and is refused
by this replay interface. Parent and child optimization levels are recorded
separately; a parent -O flag does not by itself optimize the child interpreter.

DATABASE CHOICE AND LIMITS

The final adapter explicitly uses SQLite rollback-journal DELETE mode with
synchronous FULL, verified by querying the settings. The tested Python runtime
uses SQLite3.49.1. Current SQLite documentation describes a WAL-reset race in
versions before3.51.3 (and specific backports); the final adapter avoids WAL
rather than claiming to validate that concurrent usage on this older runtime.
Earlier execution_v02 and smoke outputs are development history, not final
evidence. A Windows virtual-environment redirector was found to give Popen a
launcher PID rather than the actual interpreter PID. The corrected v02b study
requires exact worker/Popen PID agreement before termination and checks the
durable state at each barrier before retiring orphan attempts.

These tests cover controlled process termination on the recorded Windows host,
not sudden power loss, storage-controller behavior, disk corruption, network
filesystems, concurrent workers, arbitrary multi-host concurrency or all possible
crash locations. In particular, no kill during the COMMIT operation is claimed.
Only sequential single-worker execution and resume are tested. The single
registered recovery plan restriction is per database; an experimenter must not
select between copied ledgers or report whichever interval looks preferable.
Database transaction semantics do not validate the scientific meaning of a
supplied oracle result. No time savings or unfamiliar-human benefit are claimed.

Primary database documentation:
https://www.sqlite.org/atomiccommit.html
https://www.sqlite.org/pragma.html#pragma_synchronous
https://www.sqlite.org/wal.html#the_wal_reset_bug
