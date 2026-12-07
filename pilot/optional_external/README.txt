OPTIONAL EXTERNAL AGGREGATE CHECK

FIESTA is a close prior statistical fault-injection tool, currently integrated
into PROLEAD. Its original-results JSONs and historical configuration files
provide an external check for conventional completed binomial campaigns.

Install requirements.txt in this directory, then run:

    python check_fiesta_aggregates.py

The script downloads only the exact pinned license, count outputs and configs
listed in fiesta_sources.json, checks every SHA256, and recomputes the saved
Clopper-Pearson limits. It downloads no manuscript, paper, PDK or circuit file.
Expected result:12 cases;24 endpoints agree within absolute tolerance1e-10.
The previously observed maximum discrepancy was3.99e-14 with SciPy1.16.3.

These12 configurations each describe100,000,000 historical simulations. This
adapter does not rerun those simulations. Aggregate output does not recover
individual labels, run durations, incomplete jobs or completion order. The
original configurations use a historical schema; do not pass them to the
current PROLEAD executable without following its documented migration.

Primary sources:
https://github.com/ChairImpSec/FIESTA
https://github.com/ChairImpSec/PROLEAD
https://doi.org/10.46586/tches.v2025.i4.215-253

Repository BSD-3-Clause license is retained alongside downloaded fixtures.
Its scope does not grant permission to redistribute unrelated third-party PDK
or circuit assets. Downloads are optional and not included in the initial
public allowlist; the exact retrieval manifest and executable check are.
