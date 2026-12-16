"""Core request/response models: auth, API keys, jobs, inference, utilities."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TokenResponse(BaseModel):
    """Authentication token payload returned by login/refresh.

    Attributes
    ----------
    access_token : str
        JWT access token.
    refresh_token : str
        Refresh token used to obtain a new access token.
    token_type : str
        Token type (typically ``bearer``).
    expires_in : int
        Access-token lifetime in seconds.
    expires_at : int
        Access-token expiration as a UNIX timestamp.
    """

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    expires_at: int


class ApiKeyListItem(BaseModel):
    """API key metadata without the raw secret.

    Attributes
    ----------
    id : str
        Credential row UUID.
    name : str
        User-defined display name (unique per user).
    key_prefix : str or None
        Non-secret prefix for display.
    scopes : list of str
        Enforced scopes (``read`` and/or ``write``).
    created_at : datetime
        Creation timestamp.
    last_used_at : datetime or None
        Last successful authentication time, if any.
    rotated_at : datetime or None
        Last rotation time, if any.
    expires_at : datetime or None
        When the key stops authenticating, if set.
    revoked_at : datetime or None
        Soft-revoke timestamp, if any.
    spend_ceiling_usd : float or None
        Per-key USD spend cap (``None`` means wallet-only).
    spend_accrued_usd : float or None
        USD accrued in the current spend window.
    allow_structure_search : bool
        Whether the key may send SMILES to ChEMBL similarity / substructure
        search via ``/lookup/chembl``.
    kind : str
        ``api_key`` for a key, ``oauth`` for a connected app.
    oauth_client_id : str or None
        The connected app's OAuth ``client_id``; ``None`` for API keys.
    inference_monthly_cap, utils_monthly_cap : int or None
        Most predictions / utility calls this key may start per UTC month
        (``None`` means no per-key cap).
    inference_used, utils_used : int
        Predictions / utility calls started with this key this UTC month.
    """

    id: str
    name: str
    key_prefix: str | None = None
    scopes: list[str] = Field(default_factory=list)
    created_at: datetime
    last_used_at: datetime | None = None
    rotated_at: datetime | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    spend_ceiling_usd: float | None = None
    spend_accrued_usd: float | None = None
    allow_structure_search: bool = False
    kind: str = "api_key"
    oauth_client_id: str | None = None
    inference_monthly_cap: int | None = None
    inference_used: int = 0
    utils_monthly_cap: int | None = None
    utils_used: int = 0


class ApiKeyListResponse(BaseModel):
    """Collection of API keys with tier cap metadata.

    Attributes
    ----------
    keys : list of ApiKeyListItem
        Owned keys (no secrets).
    limit : int
        Maximum keys allowed for the user's subscription tier.
    count : int
        Current number of keys.
    """

    keys: list[ApiKeyListItem]
    limit: int
    count: int


class ApiKeyCreatedResponse(ApiKeyListItem):
    """API key metadata plus the raw secret (create/rotate only).

    Attributes
    ----------
    api_key : str
        Raw secret returned once; list/get never include it.
    """

    api_key: str


class JobSubmitRequest(BaseModel):
    """Job submission envelope.

    Attributes
    ----------
    job_name : str
        Unique-per-user job name.
    job_type : str
        Catalog job-type slug.
    payload : dict
        Job-specific parameters.
    resource : str
        Compute resource (e.g. ``default``, ``cpu``, ``a10``).
    """

    job_name: str
    job_type: str
    payload: dict[str, Any]
    resource: str = "default"


class JobSubmitResponse(BaseModel):
    """Response from a single job/inference/utility submit.

    Attributes
    ----------
    process_id : str
        Server-assigned process identifier.
    """

    process_id: str


class JobSubmitMultipleResponse(BaseModel):
    """Response from batch job or inference submit.

    Attributes
    ----------
    process_ids : list of str
        Process identifiers in request order.
    """

    process_ids: list[str] = Field(default_factory=list)


class JobEstimateResponse(BaseModel):
    """Wallet-reservation estimate for one job at the caller's tier.

    Attributes
    ----------
    cost : float
        Soft-hold estimate in USD.
    tier : int
        Caller subscription tier used for the rate.
    resource : str
        Resolved compute resource.
    job_type : str
        Catalog job type.
    expected_runtime_sec : float
        Catalog runtime assumption in seconds.
    rate_per_sec : float
        USD per second at ``tier`` and ``resource``.
    assumptions : dict
        Estimate basis (``validated`` is false for incomplete payloads).
    billing_units : float
        Units the rate is multiplied by (CPU cores for multi-core CPU jobs).
    typical : dict or None
        Typical runtime and cost quantiles from past runs (``runtime_sec``,
        ``cost``, ``n``, ``source``, ``date_range``), when recorded.
    """

    cost: float
    tier: int
    resource: str
    job_type: str
    expected_runtime_sec: float
    rate_per_sec: float
    assumptions: dict[str, Any] = Field(default_factory=dict)
    billing_units: float = 1.0
    typical: dict[str, Any] | None = None


class JobListItem(BaseModel):
    """One Job Queue row.

    Attributes
    ----------
    process_id : str
        Job process identifier.
    job_name : str
        User-chosen job name.
    job_type : str
        Catalog job type.
    resource : str
        Compute resource.
    status : str
        ``queued``, ``dispatched``, ``running``, ``completed``, ``error``, or
        ``cancelled``.
    message : str
        Latest status message.
    created_at, started_at, finished_at : str or None
        ISO-8601 lifecycle timestamps.
    runtime_seconds : float
        Billed runtime so far.
    expected_billing_cost : float or None
        Reservation estimate (USD).
    charged_amount : float or None
        Final charge (USD) once billed.
    result_artifact_id : str or None
        Durable result artifact id, when stored.
    """

    process_id: str
    job_name: str
    job_type: str
    resource: str
    status: str
    message: str = ""
    created_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    runtime_seconds: float = 0.0
    expected_billing_cost: float | None = None
    charged_amount: float | None = None
    result_artifact_id: str | None = None


class ListJobsResponse(BaseModel):
    """Paginated standalone jobs (workflow step jobs are excluded).

    Attributes
    ----------
    job_names : list of str
        Job names (parallel to ``job_pids``).
    job_pids : list of str
        Corresponding process IDs.
    items : list of JobListItem
        Full rows for the same page.
    total : int
        Total matching jobs.
    limit : int
        Page size.
    offset : int
        Page offset.
    """

    job_names: list[str] = Field(default_factory=list)
    job_pids: list[str] = Field(default_factory=list)
    items: list[JobListItem] = Field(default_factory=list)
    total: int = 0
    limit: int = 100
    offset: int = 0


class ProcessStatus(BaseModel):
    """Status payload for a pollable process.

    Attributes
    ----------
    process_id : str
        Process identifier.
    status : str
        Current status string (e.g. ``queued``, ``running``, ``completed``).
    message : str or None
        Optional status message.
    result_artifact_id : str or None
        Durable result artifact id for jobs, when stored. Inspect it with
        ``client.artifacts`` instead of downloading the whole zip.
    """

    process_id: str
    status: str
    message: str | None = None
    result_artifact_id: str | None = None


class JobInfoResponse(BaseModel):
    """Detailed metadata for a job.

    Attributes
    ----------
    process_id : str
        Process identifier.
    info : dict
        Server-provided job metadata.
    """

    process_id: str
    info: dict[str, Any]


class MessageResponse(BaseModel):
    """Simple message response used by several endpoints.

    Attributes
    ----------
    message : str
        Human-readable message.
    """

    message: str


class BinaryResult(BaseModel):
    """Binary download result (job artifacts / ZIP bundles).

    Attributes
    ----------
    content : bytes
        Raw response body.
    filename : str or None
        Filename from ``Content-Disposition``, if present.
    media_type : str or None
        ``Content-Type`` header value, if present.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    content: bytes
    filename: str | None = None
    media_type: str | None = None


class InferenceSubmitRequest(BaseModel):
    """Single inference submission envelope.

    Attributes
    ----------
    model_type : str
        Model family (currently ``mpnn``).
    model_name : str
        Public or user model name.
    payload : dict
        Inference input parameters.
    """

    model_type: str
    model_name: str
    payload: dict[str, Any]


class ListProcessIdsResponse(BaseModel):
    """Response listing process identifiers.

    Attributes
    ----------
    process_ids : list of str
        Process identifiers for the current user.
    """

    process_ids: list[str] = Field(default_factory=list)


class DataResult(BaseModel):
    """JSON result wrapper for inference and utilities.

    Attributes
    ----------
    data : any
        Domain-specific result payload.
    """

    data: Any


class UsageLimitsResponse(BaseModel):
    """Usage statistics and monthly limits.

    Attributes
    ----------
    usage_limits : dict
        Server-provided usage/limit fields.
    """

    usage_limits: dict[str, Any]


class AuthCheckResponse(BaseModel):
    """Response from ``GET /auth/check``.

    Attributes
    ----------
    message : str or None
        Authentication confirmation message when present.
    """

    model_config = ConfigDict(extra="allow")

    message: str | None = None


class HealthResponse(BaseModel):
    """Response from ``GET /health`` or ``GET /ready``.

    Attributes
    ----------
    status : str
        ``ok`` (health) or ``ready`` (readiness).
    """

    model_config = ConfigDict(extra="allow")

    status: str


class WalletBalance(BaseModel):
    """Wallet balance and USD reserved by in-flight jobs, runs and turns.

    Attributes
    ----------
    balance : float
        Wallet balance in USD.
    active_reserved : float
        USD currently held by active reservations.
    """

    balance: float
    active_reserved: float


class ServerSentEvent(BaseModel):
    """One ``text/event-stream`` frame.

    Attributes
    ----------
    event : str
        Event name (``message`` when the frame had no ``event:`` line).
    data : any
        Parsed JSON ``data``, or the raw string when it is not JSON.
    """

    event: str
    data: Any = None


class JobDigestStat(BaseModel):
    """One headline value of a job digest.

    Attributes
    ----------
    key, label : str
        Stable key and display label.
    value : any
        The value (number, bool, string, or ``None``).
    unit : str or None
        Unit, when the value has one.
    """

    key: str
    label: str
    value: float | int | bool | str | None = None
    unit: str | None = None


class JobDigestColumn(BaseModel):
    """A column of a digest table.

    Attributes
    ----------
    key, label : str
        Key in each row's ``values`` and display label.
    unit : str or None
        Unit, when the column has one.
    """

    key: str
    label: str
    unit: str | None = None


class JobDigestRow(BaseModel):
    """A row of a digest table.

    Attributes
    ----------
    values : dict
        Values by column key.
    label, smiles, record_id : str or None
        Row label, structure, and manifest record id.
    port : str or None
        Overrides the table's port for this row.
    """

    values: dict[str, Any] = Field(default_factory=dict)
    label: str | None = None
    smiles: str | None = None
    record_id: str | None = None
    port: str | None = None


class JobDigestTable(BaseModel):
    """Top rows of one result table, ranked by the job's main score.

    Attributes
    ----------
    key, title : str
        Table key and display title.
    columns : list of JobDigestColumn
        Columns in display order.
    rows : list of JobDigestRow
        At most 10 rows.
    total : int
        Rows before the 10-row cut.
    rank_by : str or None
        Column the rows are ranked by.
    better : str or None
        ``lower`` or ``higher``: which way ``rank_by`` is better.
    port, port_kind, port_format : str or None
        Manifest port the rows come from.
    """

    key: str
    title: str
    columns: list[JobDigestColumn] = Field(default_factory=list)
    rows: list[JobDigestRow] = Field(default_factory=list)
    total: int
    rank_by: str | None = None
    better: str | None = None
    port: str | None = None
    port_kind: str | None = None
    port_format: str | None = None


class JobDigestVerdict(BaseModel):
    """The job's own recorded outcome.

    Attributes
    ----------
    status : str
        ``pass``, ``concern``, or ``fail``.
    reason : str
        What the job recorded, in one sentence.
    basis : str
        What was checked and what the verdict does not cover.
    """

    status: str
    reason: str
    basis: str


class JobDigestEvidence(BaseModel):
    """A measured-accuracy record for the job's tool.

    Attributes
    ----------
    id, task : str
        Record id and the task it measured.
    kind : str
        ``accuracy`` (against experiment) or ``verification`` (against
        another code; not accuracy).
    verdict : str
        ``supports``, ``does_not_support``, or ``mixed``.
    status : str
        ``current``, or ``stale`` when the tool changed after the run.
    basis, scope : str
        Why the record has this verdict, and what it covers.
    """

    id: str
    task: str
    kind: str
    verdict: str
    status: str
    basis: str
    scope: str


class JobDigest(BaseModel):
    """Summary of a finished job's result, without downloading it.

    Attributes
    ----------
    process_id, job_type, artifact_id : str
        The job, its type, and its result artifact.
    dedicated : bool
        Whether the job type has its own summarizer (``False`` for the
        generic per-port summary).
    summary : list of JobDigestStat
        Headline values.
    tables : list of JobDigestTable
        Top records per result table.
    notes : list of str
        Caveats and pointers.
    verdict : JobDigestVerdict or None
        The job's recorded outcome; ``None`` when its type records none.
    evidence : list of JobDigestEvidence
        Measured-accuracy records for the tool (at most 3).
    log_tail : str or None
        Last lines of a ``python-sandbox`` run's log.
    """

    process_id: str
    job_type: str
    artifact_id: str
    dedicated: bool
    summary: list[JobDigestStat] = Field(default_factory=list)
    tables: list[JobDigestTable] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    verdict: JobDigestVerdict | None = None
    evidence: list[JobDigestEvidence] = Field(default_factory=list)
    log_tail: str | None = None


class LegalDocumentVersion(BaseModel):
    """A version of the Terms of Service or the privacy policy.

    Attributes
    ----------
    document : str
        ``terms`` or ``privacy``.
    version : str
        Version label shown at the top of the document.
    """

    document: str
    version: str


class LegalAcceptanceStatus(BaseModel):
    """Which current Terms / privacy versions the user has accepted.

    Attributes
    ----------
    accepted : bool
        ``True`` when nothing is missing.
    enforced : bool
        Whether signed-in (JWT) requests are refused until the user accepts.
        API-key requests are never gated.
    required : list of LegalDocumentVersion
        The current version of each document.
    missing : list of LegalDocumentVersion
        Current versions the user has not accepted yet.
    """

    accepted: bool
    enforced: bool
    required: list[LegalDocumentVersion] = Field(default_factory=list)
    missing: list[LegalDocumentVersion] = Field(default_factory=list)
