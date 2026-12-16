# Changelog

## 1.2.1 — 2026-12-16

### Fixed

- `CogniChem()`, `AsyncCogniChem()` and `from_env()` with no credentials no longer raise `ValueError("Provide api_key or access_token")`. Every release from 1.0 to 1.2.0 raised it, so the calls that need no credentials could not run: the documented sign-in (`client = CogniChem()` then `client.auth.login_email(...)`), `auth.refresh`, and `artifacts.upload_links.info` / `upload` (made for someone without an API key). A client with no credentials now sends no `X-Api-Key` or `Authorization` header. Those calls work, `login_email` and `refresh` store the access token so later calls send `Authorization: Bearer`, and other calls raise `AuthenticationError` (the API's 401).

Header precedence is unchanged: the API key is sent when set, except on JWT-only routes (API key management, Assistant chat), which send the access token. Code that caught the constructor's `ValueError` to detect missing credentials now gets `AuthenticationError` from the first call that needs them.

## 1.2.0 — 2026-12-16

Catches up with `/api/v1` as of 2026-12-16: the client now calls every current operation in the OpenAPI spec (137) and none of the 4 deprecated ones. Additive, except where noted under **Changed**.

### Fixed (upgrade before the old routes are removed)

- `auth.refresh` now sends the refresh token in a JSON body (`POST /auth/refresh`). It used the deprecated `GET /auth/refresh?refresh_token=…`, which puts the token in URLs and logs and stops working after 1 Jan 2027.
- `inference.models.mpnn.public()`, `.user()` and `.delete()` now call `/public-models` and `/user-models` instead of the MPNN-only aliases that stop working after 15 Jan 2027. They return the same dict shapes and emit a `DeprecationWarning`; use `client.models`.

### Added

- **Saved models** (`client.models`): `list(model_type=, include_failed=)` with your quota, `get`, `update` (name, description, tags), `delete`, and `publish` (administrators; dry run by default). `client.models.public`: `list(model_type=)`, `get` (model card and statistics), `retire` (administrators). Works for every model family.
- **Structure drawings and properties** (`client.molecules`): `depict`, `depict_reactions`, `depict_explanation` (atom values on a structure, e.g. MPNN atom contributions), and `describe` (formula, masses, cLogP, TPSA, QED, Lipinski / Veber, PAINS / Brenk, stereo, InChIKey, MS adducts).
- **Jobs**: `digest(process_id)`, the free result summary (headline values, top records, the job's verdict, measured-accuracy evidence).
- **Artifacts**: `list(q=, source=, sort=)`; `files` (list a zip's contents) and `download(path=)` (read one file); `download_link` for large zips; `pin` / `unpin`; `impact`; `delete_many`. `artifacts.upload_links`: `create`, `status`, `info`, and `upload` (sends only the link's token, never your key).
- **Lookups**: `crystals` (COD, OQMD, Alexandria), `literature` (Europe PMC, OpenAlex, Crossref DOIs), `alphafold`; `chembl(include_non_pchembl=, standard_type=)`; `uniprot(reviewed_only=)` and the `sequence` operation.
- **Workflows**: `templates(family=)` and `template_index(family=)`.
- **Auth**: `legal()` and `accept_legal(terms_version=, privacy_version=)` for JWT sessions (API-key requests are never gated).
- **API keys**: `create(inference_monthly_cap=, utils_monthly_cap=)`; `update(spend_ceiling_usd=, inference_monthly_cap=, utils_monthly_cap=)`, where `None` clears a limit and omitting it leaves it.
- **Assistant chat**: `estimate_new` (first turn of a new thread), `set_spend_cap`, `send` / `stream(regenerate=)`; `sessions.update(auto_summarize=)`, `sessions.fork`, `sessions.lineage`; `proposals.list` / `get(include_payload=)`, `proposals.revise`, `proposals.feedback`, `proposals.claim_auto_summary` / `release_auto_summary`; Campaign Brief (`chat.brief`: `get`, `save`, `accept_suggestion`, `dismiss_suggestion`) and candidate ledger (`chat.ledger`: `list`, `sync`, `update`).
- **Errors**: `hint`, `help_url`, and `shortfall_usd` attributes from the API's problem details.
- **Response fields** the API added since 1.1: typical cost ranges (`typical`) and `billing_units` on estimates; artifact `name`, `pinned_at`, `ports`, producer fields, list `total`, and usage `by_source` / `ttl_days` / `limits`; API key `kind`, `oauth_client_id`, and monthly caps / usage; template `title` / `family`; chat session, message, proposal, spend-cap, and citation fields.

### Changed

- `JOB_TYPES` / `JobType` now list the catalog's 111 submittable job types (was 45). `rfantibody-finetune` is removed: the API retired it.
- `MODEL_TYPES` / `ModelType` now list all 7 model families (was `mpnn` only).
- `scripts/sync_routes.py` parses the backend `ROUTE_MAP` with the AST (multi-line entries were cut short) and also checks every OpenAPI operation, method and path, against `scripts/openapi_operations.txt`, failing on any the client does not call or any deprecated one it still calls.

## 1.1.0 — 2026-09-28

Full coverage of the current `/api/v1` (Agent platform epic, cognichem#458; covers the Python-client follow-up cognichem#269). Additive: existing 1.0 calls keep working.

### Added

- **Workflows** (`client.workflows`): `validate`, `estimate`, curated `templates` / `template`, catalog `node_ports`.
  - `workflows.runs`: `create`, `list`, `get(include_spec=)`, `artifacts`, `resume`, `cancel`, `delete`, `wait`, `run`. `wait` stops on `completed | failed | cancelled | paused`.
  - `workflows.definitions`: CRUD, JSON `download`, link `share` / `unshare`, `get_shared` / `fork_shared`, `versions` / `get_version` / `restore_version`.
- **Artifacts** (`client.artifacts`): `list` (filters, paging), `usage`, `upload` (`cognichem_zip` or `raw_file` multipart), `get` (manifest), `download` (whole zip or one `record=`), `delete`. `artifact_ref(id, port)` builds `$artifact` bindings.
- **Completion events** (`client.events`): `list` and a long-polling, de-duplicating `listen` generator.
- **Wallet** (`client.wallet.balance`), **science lookups** (`client.lookup`: PubChem, ChEMBL, Open Targets, UniProt, RCSB PDB, PubChem properties), and the **reference KG** (`client.reference`: `search`, `get`, `neighborhood`).
- **CogniChem Assistant chat** (`client.chat`, JWT only): sessions, message history, turn `estimate`, SSE `stream` / collected `send`, `stop`, thread `spend_cap` / `continue_spend_cap`, and run `proposals` (`list`, `get`, `approve`, `reject`).
- Jobs: `estimate`; `list` pagination and filters (`limit`, `offset`, `status`, `job_type`, `q`, `sort`) with full `items` rows; `status().result_artifact_id`.
- Inference / utils: `cancel`.
- API keys: `create(scopes=, expires_at=, spend_ceiling_usd=, allow_structure_search=)`, `update(name=, allow_structure_search=)`; new key metadata fields.
- `client.health()` / `client.ready()`.
- Errors: `BadRequestError` (400), `PaymentRequiredError` (402), `GoneError` (410), `PayloadTooLargeError` (413), `ServerError` (5xx); `retryability` attribute; `code` is now the problem type slug (e.g. `missing-idempotency-key`, `session-spend-cap`).
- Catalog constants: 45 submittable job types (was 23), utilities `molecule_standardize`, `druglikeness_filter`, `coolprop`, workflow run statuses.

### Fixed

- Mutating calls (`jobs.submit`, `submit_many`, `inference.submit*`, `utils.submit`, run / definition / upload writes) now send an auto-generated `Idempotency-Key` when none is given. The API rejects API-key mutations without one (400 `missing-idempotency-key`), so 1.0 submits failed with API keys.
- `api_keys.delete` returns `None`; it raised on the API's 204 response.

### Changed

- `cognichem_client.types` is now a package (same import path; every model is still importable from it).
- `scripts/sync_routes.py` checks keys **and paths** against backend `ROUTE_MAP` (`scripts/route_map.txt`).

## 1.0.0 — 2026-07-27

Clean-break redesign of the public SDK against the current CogniChem `/api/v1` compute API.

### Breaking changes (vs 0.1.x)

- Renamed facade: `CogniChemClient` → `CogniChem` (async: `AsyncCogniChem`).
- Renamed `client.utility` → `client.utils`.
- Dropped `requests`; transport is **httpx** with timeouts and connection reuse.
- Requires **Python ≥ 3.10**.
- Errors parse RFC 7807 `detail` (no longer the legacy `"default"` key).
- Job polling treats `cancelled` as terminal and uses finite timeouts (no infinite loops).
- Package layout moved to `src/cognichem_client/`.

### Added

- Full route coverage: batch job/inference submit, job info, multi-result ZIP, usage limits, auth, API key CRUD/rotate.
- Nested `client.inference.models.mpnn` for public/user MPNN model metadata.
- `Idempotency-Key` support on submit endpoints.
- Typed Pydantic response models and catalog constants (`JOB_TYPES`, `UTILITY_TYPES`, resources, terminal statuses).
- `wait` / `run` helpers with configurable poll interval and timeout.
- `CogniChem.from_env()` (`COGNICHEM_API_KEY`, `COGNICHEM_BASE_URL`, …).
- Unit tests (pytest + respx), ruff/mypy, CI, route-map drift check.

### Not included

- Billing/wallet APIs (website-only).
- Local payload validation via `cognichem-job-catalog` (optional future extras).
