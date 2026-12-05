# bug-predictor
Machine Learning application for software bug prediction using Git history and code metrics.

## Continuous integration

`.github/workflows/ci.yml` is the repository gate for pull requests targeting `main` and for
feature-branch pushes. It is deliberately tree-aware because the application work is being
integrated in separate BUG-30/31/32/33 branches:

- when a backend is present, the workflow requires backend tests whenever backend application
  sources are present, fails an empty or source-only backend tree, runs `pytest`, runs Ruff using
  the repository configuration when one is present (otherwise Ruff's default rules), and runs an
  explicit `test_validation.py` import and security test step when that file exists;
- when a frontend is present, a committed lockfile is required, then the configured typecheck,
  frontend test script, and production build are run; `typecheck` and `build` scripts are required,
  while missing frontend unit tests are reported as **not applicable**, not silently treated as
  passing;
- historical Python directories are syntax-checked with `compileall` whenever they exist, and
  controls for components not in a given branch are printed as **not applicable**.

These checks establish that configured commands execute; they do not judge whether a test suite has
enough assertions or meaningful fixtures. That remains part of code review and the acceptance
criteria for the relevant Jira ticket.

## Model comparison status

The BUG-27 robustness notebook is exploratory and has not produced approved performance claims. It
uses only train/validation data; the locked test split remains reserved for a later independent
evaluation. Training is gated by the BUG-25 review flag, which is false by default. No model binary
or production threshold is included. See [`backend/README.md`](backend/README.md) for artifact trust,
ZIP limits, configurable data location, test coverage, and production boundaries.

## Deployment prerequisites

The current workflow is CI only. It does not deploy, provision staging, or require secrets. Before
adding continuous delivery, the team must choose an environment that can run the Flask backend and
asynchronous worker and provide durable persistence; a static-only host is insufficient. The team
must also decide how the approved model artifact will be delivered at runtime, pin its version and
independently verify its SHA-256, and define the data-retention and access policy.

Once those decisions are approved, the intended sequence is an immutable commit/artefact, protected
GitHub Environment secrets, automatic staging deployment, staging smoke tests (`/health`, worker
readiness, a small fixture, result retrieval, and a controlled error), human approval, and a known
rollback artefact. No model binary, database, `.env` file, credential, or hosting assumption belongs
in this repository.
