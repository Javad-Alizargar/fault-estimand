LOGICAL FAULT CENSUS AND EXECUTABLE CAMPAIGN PILOT

This is a reproducible, exploratory software pilot. It uses real licensed RTL
and actual synthesis/evaluation, followed by a complete finite logical fault
census. It is not an FPGA radiation experiment, a sequential simulation or a
physical SET/SEU model. Its purpose is to provide inspectable deterministic
outcomes for testing campaign sampling and incomplete-result analysis.

SETUP AND REPRODUCTION

Python 3.12 was used on Windows. The scripts require Python 3.11 or later.
Install the pinned tool dependencies in an isolated environment:

    python -m pip install -r requirements.txt

From this directory run, in order:

    python synthesize.py
    python run_census.py
    python check_spotcases.py
    python verify_outputs.py

The last command checks all 187,648 compressed event records, 512 clean oracle
cases, event-file hashes and 28 Yosys evaluations of faulted cases. Successful
output has status=passed. Existing generated files are reproducible outputs and
are replaced by these commands. Copy any experimental variant to another
directory before changing the RTL, synthesis settings or oracle definition.

Runtime on the recorded Windows machine was approximately 11-13 seconds for
the two synthesis runs, 2.2 seconds for both censuses and 1.8 seconds for the
external spot checks after the WebAssembly runtime was available. These are
local feasibility measurements, not a comparative performance benchmark.

WHAT IS COMPUTED

The priority8 wrapper instantiates the upstream width 8, most-significant-bit
priority encoder. Its 12-bit endpoint is {valid,encoded,onehot}; when invalid,
encoded and onehot are canonicalized to zero. The entire 12-bit output is
compared, including valid. The independent oracle uses the highest set bit.

The aes_byte wrapper observes only the low byte of the upstream four-byte
S-box, with the other input lanes fixed to zero. Synthesis removes irrelevant
logic. The independent oracle computes the GF(2^8) multiplicative inverse and
AES affine transform from FIPS197 section5.1.1; it does not read the RTL table.

Yosys flattens and maps each wrapper to two-state combinational primitives.
One primitive's Boolean output is inverted for one settled input evaluation;
all its fanout sees that inversion. Inputs and nonfunctional $scopeinfo cells
are not fault sites. The finite frame is every retained site crossed with all
256 input bytes. Faults in added wrapper logic are included where retained by
synthesis. Site identity and netlist hashes are saved explicitly.

Reference results:

  priority8: 36 sites; 9,216 events; 5,536 output differences.
  aes_byte: 697 sites; 178,432 events; 25,940 output differences.

These fractions depend on the representation and the uniform site/stimulus
frame. They must not be used to rank the physical reliability of the circuits,
estimate radiation cross sections, or infer mission failure rates.

CHECKS AND LIMITS

All 256 clean outputs for each circuit agree with its independent mathematical
oracle. The Python census evaluator uses bit-sliced logic. A separate Yosys
evaluation of structural fault netlists agrees for 28 selected cases spanning
every primitive type and the final site. This is a bounded propagation check,
not an exhaustive second-engine verification or an independent physical model.
The executable campaign worker below uses a scalar evaluator and rechecks the
clean mathematical oracle for each selected event. Runtime/version receipts
are in results/. An unfamiliar human has not been tested.

CONTROLLED HALT, RESUME AND RANDOMIZED RECOVERY

Install the companion faultestimand package from the containing software
repository (for example python -m pip install -e . from that repository root).
Return to this pilot directory. The following creates a frame and endpoint:

    python campaign_worker.py frame --circuit priority8 --output-prefix generated/demo

The two outputs are generated/demo.frame.json and generated/demo.endpoint.txt.
Use faultestimand.campaign.make_plan with the frame and the exact endpoint
string (strip the final newline), then save the plan JSON. A runnable complete
demonstration creates the plan, executes 7 of 32 selected jobs, freezes those
results, executes a separate randomized 10-job recovery plan in 4+6 jobs, resumes
the original remaining 25 jobs, verifies the recovery outcomes, and checks that
a repeated resume executes no duplicate jobs:

    python smoke_worker.py

It writes results/worker_smoke_receipt.json. It also verifies refusals for a
foreign frame and a changed endpoint. The demonstration uses clean controlled
stops, not naturally occurring missingness or unmeasured execution-time bias.

For an existing valid plan, actual worker commands are:

    python campaign_worker.py run --circuit priority8 --plan plan.json --log events.jsonl --max-jobs 7 --snapshot initial.json
    python campaign_worker.py run --circuit priority8 --plan plan.json --log events.jsonl --resume --snapshot complete.json

The worker computes from the circuit JSON; it never reads the census CSV.
Each completed event is appended and fsynced to JSONL with plan, endpoint,
netlist, evaluator and worker hashes. Unlaunched jobs remain absent/unresolved.
Existing logs require explicit --resume and must match the same execution
context. Hashes detect accidental changes; they do not prove randomization,
data authenticity or the absence of prior outcome inspection.
This small worker has one writer per log; concurrent writers to a shared log
are not supported. Separate workers can use separate logs for later validated
reconciliation, but that parallel execution mode is not demonstrated here.

Optional --recovery-plan recovery.json --initial-outcomes initial.json executes
the recovery-selected subset only after validating it with the parent package.
Use a separate recovery log. All event IDs and output semantics stay unchanged.
JSON snapshots contain event_id/outcome plus provenance fields and are accepted
by the parent package's analyze and recover-analyze commands.

PROVENANCE AND LICENSES

source_manifest.json pins the two upstream repositories and exact file hashes.
Unmodified upstream source and license files are under rtl/vendor/. The new
scripts/wrappers use the containing software project's MIT license. Upstream
MIT and BSD-2-Clause notices remain applicable to their original/derived RTL.
No copied papers, manuscript material, publication figures, private reviews or
credentials are needed by this bundle.

Version pinning is necessary: another synthesis version, changed wrapper or
alternative gate basis can change the site population. Regenerate the plan
and expected results after such a change; do not continue an older campaign.

The optional_external directory provides a separately pinned downloader and
Clopper-Pearson check for12 historical FIESTA/PROLEAD aggregate datasets. It is
not required for the census or worker. It does not reconstruct individual fault
outcomes or execute the historical campaigns.
