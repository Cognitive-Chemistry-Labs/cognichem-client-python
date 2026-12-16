![CogniChem Logo](https://cognichem.com/images/cc-logo-color.svg)

# CogniChem Python Client

[![PyPI version](https://badge.fury.io/py/cognichem-client.svg)](https://badge.fury.io/py/cognichem-client)
[![GitHub license](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](https://github.com/Cognitive-Chemistry-Labs/cognichem-client-python/blob/main/LICENSE)

Official Python SDK for the [CogniChem](https://cognichem.com) compute API (`/api/v1`).

## Installation

```bash
pip install cognichem-client
```

Requires **Python 3.10+**.

## Quick start

```python
from cognichem_client import CogniChem

client = CogniChem(api_key="YOUR_API_KEY")
# or: CogniChem.from_env()  # reads COGNICHEM_API_KEY / COGNICHEM_BASE_URL

# Short utility
result = client.utils.run(
    "convert",
    {
        "input_data": "CCO",
        "input_format": "smiles",
        "output_format": "pdbblock",
    },
)
print(result.data)

# Long-running job: submit → wait → download
submitted = client.jobs.submit(
    job_name="my-padel-run",
    job_type="padel-descriptor",
    payload={
        "input_data": ["CCO", "CCC"],
        "input_format": "smiles",
        "descriptor_types": ["ALOGP", "AtomCount"],
    },
)
status = client.jobs.wait(submitted.process_id)  # completed | error | cancelled
if status.status == "completed":
    artifact = client.jobs.result(submitted.process_id, save_path="./")
    print(artifact.filename)
```

## Authentication

| Mode | How |
|------|-----|
| **API key** (recommended for scripts) | `CogniChem(api_key=...)` → `X-Api-Key` header |
| **JWT** (API key management, Assistant chat) | `CogniChem(access_token=...)`, or sign in with `client.auth.login_email(email, password)` → `Authorization: Bearer` header |
| **None** (sign-in, token refresh, upload links) | `CogniChem()` → no auth header |

Sign in on a client with no credentials:

```python
client = CogniChem()
tokens = client.auth.login_email("you@example.com", "your-password")  # stores the access token
client.api_keys.list()  # sent with Authorization: Bearer

# Later, swap the saved refresh token for a new access token:
client = CogniChem()
client.auth.refresh(tokens.refresh_token)  # stores the new access token
```

A client with no credentials (`CogniChem()`, or `from_env()` with neither variable set) sends no auth header. Sign-in, token refresh, the upload-link calls (`artifacts.upload_links.info` / `upload`, where the link's token is the credential), `health()` and `ready()` work; other calls raise `AuthenticationError` (401) until you sign in. Releases before 1.2.1 raise `ValueError` when built without a credential. When both an API key and an access token are set, the API key is sent, except on JWT-only routes, which send the token.

API keys carry `read` and/or `write` scopes. Submitting jobs, workflow runs, or uploads needs `write`. API-key mutations must send an `Idempotency-Key`; the client generates one per call unless you pass `idempotency_key=` (pass your own to make retries safe).

Environment variables:

- `COGNICHEM_API_KEY`
- `COGNICHEM_ACCESS_TOKEN` (optional Bearer)
- `COGNICHEM_BASE_URL` (default `https://api.cognichem.com`)

Create and manage keys in your [CogniChem account](https://cognichem.com). Collection endpoints under `/auth/api-keys` require JWT.

## API surface

| Resource | Methods |
|----------|---------|
| `client.jobs` | `submit`, `submit_many`, `estimate`, `wait`, `run`, `digest` (free result summary), `result`, `result_many`, `info`, `status`, `list` (paginated, filters), `cancel`, `delete` |
| `client.workflows` | `validate`, `estimate`, `templates(family=)`, `template_index`, `template`, `node_ports` |
| `client.workflows.runs` | `create`, `list`, `get`, `artifacts`, `resume`, `cancel`, `delete`, `wait`, `run` |
| `client.workflows.definitions` | `create`, `list`, `get`, `update`, `delete`, `download`, `share`, `unshare`, `get_shared`, `fork_shared`, `versions`, `get_version`, `restore_version` |
| `client.artifacts` | `list` (`q`, `source`, `sort` filters), `usage`, `upload`, `get`, `files`, `download` (whole zip, one `record=`, or one file `path=`), `download_link`, `pin`, `unpin`, `impact`, `delete`, `delete_many` |
| `client.artifacts.upload_links` | `create`, `status`, `info`, `upload` (single-use links for someone without your key) |
| `client.events` | `list`, `listen` (long-poll completion events for jobs and workflow runs) |
| `client.wallet` | `balance` |
| `client.lookup` | `pubchem`, `chembl`, `targets` (Open Targets), `uniprot`, `pdb`, `properties`, `crystals` (COD, OQMD, Alexandria), `literature` (Europe PMC, OpenAlex, Crossref), `alphafold` |
| `client.molecules` | `depict`, `depict_reactions`, `depict_explanation` (SVG), `describe` (computed properties) |
| `client.reference` | `search`, `get`, `neighborhood` (literature / method papers) |
| `client.chat` (JWT) | `estimate`, `estimate_new`, `stream`, `send`, `stop`, `spend_cap`, `set_spend_cap`, `continue_spend_cap`, plus `sessions.*` (incl. `fork`, `lineage`), `proposals.*` (incl. `revise`, `feedback`), `brief.*`, and `ledger.*` |
| `client.inference` | `submit`, `submit_batch`, `wait`, `run`, `result`, `list`, `cancel`, `delete` |
| `client.models` | `list`, `get`, `update`, `delete`, `publish` (saved models of every family), plus `models.public.list`, `.get`, `.retire` |
| `client.utils` | `submit`, `wait`, `run`, `result`, `list`, `cancel`, `delete` |
| `client.usage` | `limits(month=None)` |
| `client.auth` / `client.api_keys` | login, check, refresh, logout, legal, accept_legal; list/create/get/update/rename/rotate/delete keys (spend ceiling and monthly count caps) |
| `client` | `health()`, `ready()` |

`client.inference.models.mpnn` still works but is deprecated (it warns); use `client.models`.

Async twin: `AsyncCogniChem` with the same method names (`await client.jobs.run(...)`, `async for event in client.chat.stream(...)`).

## Workflows

```python
from cognichem_client import CogniChem, artifact_ref

client = CogniChem.from_env()

spec = client.workflows.template("smiles-embed-dock").spec
target = client.artifacts.upload("target.pdb", data_kind="protein_structure", data_format="pdb")
params = {
    "ligands": ["CCO", "c1ccccc1O"],
    "target_structure": artifact_ref(target.id, "structure"),
}

assert client.workflows.validate(spec, params=params).valid
estimate = client.workflows.estimate(spec, params=params)  # USD hold at your tier

run = client.workflows.runs.run("dock-demo", spec, params=params, max_run_cost=estimate.total * 1.5)
# run.status is "completed" (or "paused" if it hit max_run_cost; call runs.resume)
for item in client.workflows.runs.artifacts(run.id).items:
    print(item.step_key, item.port, item.artifact_id, item.record_count)
```

`runs.wait` stops on `completed`, `failed`, `cancelled`, or `paused` (a paused run needs you to resume it). `runs.run` raises `ProcessFailedError` / `ProcessCancelledError` on failure.

Job and run outputs are durable **artifacts**: `client.jobs.status(pid).result_artifact_id` points at one. Read `client.jobs.digest(pid)` first (free: headline values, top records, the job's verdict). Inspect the manifest with `client.artifacts.get(...)` and fetch single records with `download(..., record=...)` or single files with `download(..., path=...)` (list them with `files(...)`) instead of whole zips. Artifacts expire with your plan's retention unless you `pin` them. Bind artifacts into workflow params or job payloads with `artifact_ref(id, port)`.

## Saved models

```python
for model in client.models.list(model_type="mpnn").models:
    print(model.model_id, model.name, model.status)

public = client.models.public.list(model_type="mpnn").models
result = client.inference.run("mpnn", public[0].name, {"smiles": "CCO"})
```

Inference selects a model by `model_type` and `name`; scoring jobs (`model-score`, Thompson Sampling) take its `model_id`.

## Completion events

```python
for event in client.events.listen(kind="workflow_run"):
    print(event.subject_id, event.status)  # re-read the run for detail
```

## CogniChem Assistant (JWT)

```python
client = CogniChem(access_token=token)
session = client.chat.sessions.create("Docking plan")
reply = client.chat.send(session.id, "Dock aspirin against COX-1", reasoning_effort="low")
print(reply.content, reply.billed_usd)
for proposal in client.chat.proposals.list(session.id).items:
    client.chat.proposals.approve(session.id, proposal.id, proposal.estimate_usd)
```

Each turn holds wallet funds at your tier's token rate and bills the metered tokens. A thread at its spend cap raises `ConflictError` (`code == "session-spend-cap"`); `continue_spend_cap` raises the cap.

## Errors

API failures raise subclasses of `CogniChemError` parsed from RFC 7807 problem details (`detail`, `title`, `status`, `type`, `request_id`, `retryability`, `errors`, and, when the API gives them, `hint`, `help_url`, and `shortfall_usd`). `code` is the problem type slug (for example `missing-idempotency-key`, `insufficient-scope`, `spend-ceiling-exceeded`, `insufficient-wallet`, `session-spend-cap`, `estimate-changed`), and `body` holds any extra fields.

| Status | Exception |
|--------|-----------|
| 400 | `BadRequestError` |
| 401 | `AuthenticationError` |
| 402 | `PaymentRequiredError` |
| 403 | `ForbiddenError` |
| 404 | `NotFoundError` |
| 409 | `ConflictError` |
| 410 | `GoneError` |
| 413 | `PayloadTooLargeError` |
| 422 | `ValidationError` (WorkflowSpec diagnostics in `errors`) |
| 429 | `RateLimitError` |
| 5xx | `ServerError` |

Polling helpers raise `PollTimeoutError`, `ProcessFailedError`, or `ProcessCancelledError` when appropriate.

## Examples

See [`examples/`](examples/) for scripts covering utilities, inference, job submission and digests, workflow templates, artifact records, science lookups, saved models, and the Assistant.

Live OpenAPI docs: [https://api.cognichem.com/docs](https://api.cognichem.com/docs)

## Development

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ruff check src tests
mypy
pytest
python scripts/sync_routes.py
# check against, then refresh the snapshots from, a monorepo checkout:
python scripts/sync_routes.py --backend-config ../cognichem/apps/back-end-api/src/core/config.py --openapi ../cognichem/packages/api-spec/openapi.v1.json
python scripts/sync_routes.py --backend-config ../cognichem/apps/back-end-api/src/core/config.py --openapi ../cognichem/packages/api-spec/openapi.v1.json --write-snapshot
```

## Migrating from 0.1.x

**1.0 is a clean break.** There is no compatibility shim for `CogniChemClient` / `client.utility`. See [CHANGELOG.md](CHANGELOG.md).

## License

Apache 2.0
