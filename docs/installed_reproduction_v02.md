# Installed-wheel reproduction, v0.2

The current alpha2 receipt
[`benchmarks/reproduction_v02a2.json`](../benchmarks/reproduction_v02a2.json)
(also copied to `benchmarks/reproduction_v02.json`) records an
**AI-assisted developer exercise**, completed on 7 December 2026.
The earlier alpha1 receipt remains separately available as
[`benchmarks/reproduction_v02a1.json`](../benchmarks/reproduction_v02a1.json).
The evaluator had already read the code and documentation. This is not an
unfamiliar-human user test, and no task time, usability score, adoption or
decision-quality benefit was measured.

The protocol was to create a fresh environment, build and install a wheel,
execute the bundled example through that installation, import compatible
records, run the installed CLI and diagnose deliberate identity/context
mismatches through bound ledger snapshots. The imported data are existing
priority-encoder census labels, not newly executed fault injections. Package
imports were isolated from the source checkout with Python `-I` and checked
against the installed path.

## Observed result and assistance

All eight subprocess commands returned their expected exit codes. The bound
snapshot API checks also passed:

- The bundled synthetic example ran, including its informative refusal.
- A fixed sample of 64 events from 9,216 census events imported 12 labels:
  five failures, seven passes and 52 unresolved events. Its initial limits
  were `[201, 8853]` population failures at the reserved 97.5% base level.
- Sixteen uniformly selected original unknown events were imported as the
  single recovery sample. The joint-95% recovery limits were `[1630, 7347]`.
  This is a smoke example, not evidence of general precision improvement.
- Foreign-ID and ambiguous-timeout CLI inputs were refused with exit code 2
  and JSON reasons. Bound snapshots refused a foreign event, a changed
  endpoint with exactly the same selected identities, and a changed execution
  binding. The alpha2 exercise additionally refused missing/mismatched
  registered-recovery receipts and a stale snapshot at first registration.
  The correctly registered transferred-snapshot report agreed with the ledger
  convenience method and the generic CLI arithmetic. An identical repeat
  verdict was idempotent and changed no counts.
- The installed package files exactly matched the wheel and the recorded
  source hashes. `pip check` found no broken dependencies.

During the earlier alpha1 preparation, inspection found distribution metadata `0.0.2a1` but a package
`__version__` attribute of `0.0.1a1`. The maintainer corrected that metadata
before building the wheel; the inference modules were unchanged. The current
alpha2 installation reports `0.0.2a2` consistently. An explicit adapter translated
census `site_id`, `stimulus` and `failed` fields into the package's
`event_id`/`outcome` rows. This is additional reproduction code, not a claim of
native arbitrary-CSV import. The evaluator consulted the ledger API to construct
the bound-snapshot tasks. For alpha2, the driver was updated before execution
to pass the exported registered-recovery receipt and test the convenience API.
Expected refusal probes were planned checks, not
unexpected task failures. No further installation repair was needed.

The fresh environment contained Python 3.12.10, pip 25.0.1, setuptools 80.9.0,
wheel 0.45.1 and FaultEstimand 0.0.2a2 on Windows; SQLite was 3.49.1. No SciPy,
NumPy, plotting package or synthesis tool was required. The tested wheel was
14,755 bytes with SHA-256
`143593cf5eb4fceda087469a84e730c9a5617280b41b115a62500c4c68bb9006`.
The receipt gives all Python source hashes and the base Git commit while
explicitly identifying the tested working-tree snapshot. The base commit alone
does not identify the uncommitted v0.2 source additions at test time.

## Reproduce in another fresh environment

The following PowerShell commands correspond to the performed preparation and
test. Use a new reproduction directory; the smoke script refuses existing run
or receipt paths. Start in the repository root. The checkout supplies the
example and census; the wheel installs the library and CLI, not the entire
research dataset.

```powershell
$Repo = (Get-Location).Path
$ReproductionRoot = Join-Path (Split-Path $Repo -Parent) 'installed-reproduction-new'
$Build = Join-Path $ReproductionRoot 'build'
$Venv = Join-Path $ReproductionRoot 'venv'
New-Item -ItemType Directory -Path $Build -ErrorAction Stop
Copy-Item -LiteralPath (Join-Path $Repo 'src') -Destination (Join-Path $Build 'src') -Recurse
Copy-Item -LiteralPath (Join-Path $Repo 'pyproject.toml'),(Join-Path $Repo 'LICENSE'),(Join-Path $Repo 'Licence.txt'),(Join-Path $Repo 'README.md') -Destination $Build
py -3.12 -m venv $Venv
$Python = Join-Path $Venv 'Scripts/python.exe'
& $Python -m pip install setuptools==80.9.0 wheel==0.45.1
& $Python -m pip wheel --no-build-isolation --no-deps --wheel-dir (Join-Path $Build 'dist') $Build
$Wheel = Join-Path $Build 'dist/faultestimand-0.0.2a2-py3-none-any.whl'
& $Python -m pip install --no-deps $Wheel
& $Python -I (Join-Path $Repo 'analysis/reproduce_install_smoke_v02.py') --repo $Repo --wheel $Wheel --output (Join-Path $ReproductionRoot 'run') --receipt (Join-Path $ReproductionRoot 'receipt.json')
```

The script records the actual subprocess argument arrays, expected/observed
exit codes, output hashes, installed environment and declared data conversion.
Absolute local paths are replaced by `<REPO>`, `<RUN>`, `<VENV>` and `<WHEEL>`
in the public receipt. It also compares installed Python files to both the wheel
and checkout snapshot. Wheel ZIP timestamps and receipt timestamps may differ
on replay; source content and numerical outputs are the relevant comparisons.
The deliberately interrupted process experiment is separate and is not tested
by these commands.

To reproduce the historical alpha1 installation, use producer commit
`8b42d812111d77d460209cc04a9c9f84aff3393d` and its earlier driver in a separate
environment. Alpha1's wheel hash and old ledger hash belong only to its own
receipt. Alpha2 requires ledger schema v2 and refuses old ledger-v1 databases;
the installation exercise creates new databases.
