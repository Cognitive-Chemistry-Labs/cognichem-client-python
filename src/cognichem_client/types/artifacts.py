"""Models for durable artifacts under ``/artifacts``."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ArtifactPortSummary(BaseModel):
    """One manifest port of an artifact.

    Attributes
    ----------
    port : str
        Port name.
    data_kind, data_format : str
        Port data kind and format.
    record_count : int
        Records on the port.
    """

    port: str
    data_kind: str
    data_format: str
    record_count: int = 0


class ArtifactSourceUsage(BaseModel):
    """Stored bytes and artifact count for one source.

    Attributes
    ----------
    bytes : int
        Bytes stored.
    count : int
        Artifacts stored.
    """

    bytes: int = 0
    count: int = 0


class ArtifactUsageBySource(BaseModel):
    """Storage usage split by where artifacts came from.

    Attributes
    ----------
    run, job, upload : ArtifactSourceUsage
        Workflow-run outputs, job results, and uploads.
    """

    run: ArtifactSourceUsage = Field(default_factory=ArtifactSourceUsage)
    job: ArtifactSourceUsage = Field(default_factory=ArtifactSourceUsage)
    upload: ArtifactSourceUsage = Field(default_factory=ArtifactSourceUsage)


class ArtifactLimits(BaseModel):
    """Upload and download size limits for the caller.

    Attributes
    ----------
    zip_upload_max_bytes, raw_upload_max_bytes, image_upload_max_bytes : int
        Largest upload per mode.
    download_max_bytes : int
        Largest direct download; use a download link above it.
    link_max_bytes : int or None
        Largest file an upload link accepts.
    """

    zip_upload_max_bytes: int
    raw_upload_max_bytes: int
    image_upload_max_bytes: int
    download_max_bytes: int
    link_max_bytes: int | None = None


class ArtifactListItem(BaseModel):
    """One chainable manifest port of an owned artifact.

    Attributes
    ----------
    artifact_id : str
        Artifact identifier (``art-…``); bind it as ``$artifact`` in a
        WorkflowSpec.
    port : str
        Manifest port name (``archive`` only with ``include_archive=True``).
    data_kind : str
        Port data kind (e.g. ``molecule_set``, ``protein_structure``).
    data_format : str
        Port data format (e.g. ``smiles``, ``pdb``).
    record_count : int
        Records on this port.
    size_bytes : int
        Stored size in bytes.
    is_virtual : bool
        Whether the artifact is a view over a parent artifact.
    created_at, expires_at : str or None
        ISO-8601 timestamps.
    job_id, run_id, step_id : str or None
        Producing job, workflow run, and step, when known.
    job_name, job_type, run_name : str or None
        Display labels for the producer.
    name : str or None
        Upload name, when the artifact was uploaded.
    pinned_at : str or None
        When the artifact was pinned (pinned artifacts never expire).
    """

    artifact_id: str
    port: str
    data_kind: str
    data_format: str
    record_count: int = 0
    size_bytes: int = 0
    is_virtual: bool = False
    created_at: str | None = None
    expires_at: str | None = None
    job_id: str | None = None
    run_id: str | None = None
    step_id: str | None = None
    job_name: str | None = None
    job_type: str | None = None
    run_name: str | None = None
    name: str | None = None
    pinned_at: str | None = None


class ArtifactListResponse(BaseModel):
    """Page of artifact ports.

    Paging is over artifacts, not items: every port of one artifact lands on
    the same page.

    Attributes
    ----------
    items : list of ArtifactListItem
        Port rows.
    has_more : bool
        Whether another page may exist.
    next_offset : int or None
        ``offset`` for the next page, when ``has_more``.
    total : int or None
        Artifacts matching the filters, when counted.
    """

    items: list[ArtifactListItem] = Field(default_factory=list)
    has_more: bool = False
    next_offset: int | None = None
    total: int | None = None


class ArtifactUsage(BaseModel):
    """Artifact storage usage against the tier quota.

    Attributes
    ----------
    used_bytes : int
        Bytes stored.
    quota_bytes : int
        Tier quota in bytes.
    artifact_count : int
        Number of stored artifacts.
    tier : int
        Caller subscription tier.
    by_source : ArtifactUsageBySource or None
        Bytes and count per source (``run``, ``job``, ``upload``).
    ttl_days : int or None
        Retention for the caller's tier, in days.
    limits : ArtifactLimits or None
        Upload and download size limits.
    """

    used_bytes: int
    quota_bytes: int
    artifact_count: int
    tier: int
    by_source: ArtifactUsageBySource | None = None
    ttl_days: int | None = None
    limits: ArtifactLimits | None = None


class Artifact(BaseModel):
    """Owner-visible artifact metadata plus its parsed manifest.

    Attributes
    ----------
    id : str
        Artifact identifier.
    job_id : str or None
        Producing job, when known.
    size_bytes : int
        Stored size in bytes.
    content_type : str
        Media type of the stored object.
    expires_at, created_at : str or None
        ISO-8601 timestamps.
    manifest : dict
        Manifest with ``ports`` → ``records`` (ids, files, metrics). Pass a
        record ``id`` to :meth:`ArtifactsResource.download` as ``record``.
    name : str or None
        Upload name, when the artifact was uploaded.
    is_virtual : bool
        Whether the artifact is a view over ``derived_from``.
    derived_from : str or None
        Parent artifact of a virtual artifact.
    job_name, job_type, run_id, run_name, step_id : str or None
        Producing job, workflow run, and step, when known.
    pinned_at : str or None
        When the artifact was pinned (pinned artifacts never expire).
    ports : list of ArtifactPortSummary
        Manifest ports with their kind, format, and record count.
    """

    id: str
    job_id: str | None = None
    size_bytes: int = 0
    content_type: str = "application/octet-stream"
    expires_at: str | None = None
    created_at: str | None = None
    manifest: dict[str, Any] = Field(default_factory=dict)
    name: str | None = None
    is_virtual: bool = False
    derived_from: str | None = None
    job_name: str | None = None
    job_type: str | None = None
    run_id: str | None = None
    run_name: str | None = None
    step_id: str | None = None
    pinned_at: str | None = None
    ports: list[ArtifactPortSummary] = Field(default_factory=list)


class ArtifactFile(BaseModel):
    """One file inside an artifact's ``result.zip``.

    Attributes
    ----------
    path : str
        Path inside the zip; pass it to :meth:`ArtifactsResource.download`
        as ``path``.
    size_bytes : int
        Uncompressed size.
    """

    path: str
    size_bytes: int


class ArtifactFileList(BaseModel):
    """Files inside an artifact zip, read from its index.

    Attributes
    ----------
    files : list of ArtifactFile
        Files sorted by path (at most 5,000, under ``prefix`` when set).
    file_count : int
        Every file in the zip.
    total_bytes : int
        Uncompressed size of every file.
    truncated : bool
        Whether ``files`` is not every file (under ``prefix``).
    folders : dict
        File count per folder (``""`` is the zip root).
    prefix : str or None
        Folder the listing was narrowed to.
    matched_count : int or None
        Files under ``prefix``.
    unreadable_count : int
        Entries whose names no download could accept (not listed).
    """

    files: list[ArtifactFile] = Field(default_factory=list)
    file_count: int
    total_bytes: int
    truncated: bool
    folders: dict[str, Any] = Field(default_factory=dict)
    prefix: str | None = None
    matched_count: int | None = None
    unreadable_count: int = 0


class ArtifactPin(BaseModel):
    """Pin state of an artifact after a pin or unpin.

    Attributes
    ----------
    id : str
        Artifact identifier.
    pinned : bool
        Whether the artifact is pinned (pinned artifacts never expire).
    pinned_at : str or None
        When it was pinned; ``None`` once unpinned.
    expires_at : str or None
        ``None`` while pinned; after an unpin, the plan's retention from now.
    pinned_parents : int
        Parent artifacts this pin also pinned.
    """

    id: str
    pinned: bool
    pinned_at: str | None = None
    expires_at: str | None = None
    pinned_parents: int = 0


class ArtifactDownloadLink(BaseModel):
    """Signed link that downloads an artifact's whole zip.

    Attributes
    ----------
    url : str
        Open within a few minutes; it streams the zip.
    expires_at : str
        When the link stops working.
    filename : str
        Suggested filename.
    size_bytes : int
        Zip size.
    """

    url: str
    expires_at: str
    filename: str
    size_bytes: int


class ArtifactImpactJob(BaseModel):
    """A job whose result is the artifact.

    Attributes
    ----------
    id : str
        Job ``process_id``.
    artifact_id, job_name, job_type : str or None
        Result artifact and job labels.
    """

    id: str
    artifact_id: str | None = None
    job_name: str | None = None
    job_type: str | None = None


class ArtifactImpactModel(BaseModel):
    """A saved model trained from the artifact.

    Attributes
    ----------
    id : str
        Model id.
    model_type, name : str or None
        Model family and name.
    """

    model_config = ConfigDict(protected_namespaces=())

    id: str
    model_type: str | None = None
    name: str | None = None


class ArtifactImpactRun(BaseModel):
    """An active workflow run that produced or references the artifact.

    Attributes
    ----------
    id : str
        Run id.
    run_name, status : str or None
        Run label and status.
    """

    id: str
    run_name: str | None = None
    status: str | None = None


class ArtifactImpact(BaseModel):
    """What deleting one artifact would touch (advisory only).

    Attributes
    ----------
    artifact_id : str
        The artifact.
    derived : list of str
        Derived artifacts deleted with it.
    jobs : list of ArtifactImpactJob
        Jobs whose result it is.
    models : list of ArtifactImpactModel
        Saved models trained from it.
    runs : list of ArtifactImpactRun
        Active runs that produced or reference it.
    """

    artifact_id: str
    derived: list[str] = Field(default_factory=list)
    jobs: list[ArtifactImpactJob] = Field(default_factory=list)
    models: list[ArtifactImpactModel] = Field(default_factory=list)
    runs: list[ArtifactImpactRun] = Field(default_factory=list)


class ArtifactImpactList(BaseModel):
    """Impact of deleting each requested artifact.

    Attributes
    ----------
    items : list of ArtifactImpact
        One entry per owned artifact id.
    """

    items: list[ArtifactImpact] = Field(default_factory=list)


class ArtifactBulkDeleteFailure(BaseModel):
    """An artifact a bulk delete could not remove.

    Attributes
    ----------
    artifact_id : str
        The artifact.
    detail : str
        Why it failed.
    """

    artifact_id: str
    detail: str


class ArtifactBulkDeleteResult(BaseModel):
    """Outcome of a bulk delete, per artifact id.

    Attributes
    ----------
    deleted : list of str
        Deleted ids, including derived artifacts removed with them.
    not_found : list of str
        Ids that were not found (or not owned).
    failed : list of ArtifactBulkDeleteFailure
        Ids that could not be deleted.
    """

    deleted: list[str] = Field(default_factory=list)
    not_found: list[str] = Field(default_factory=list)
    failed: list[ArtifactBulkDeleteFailure] = Field(default_factory=list)


class UploadLink(BaseModel):
    """Single-use link that uploads one file to the owner's library.

    Attributes
    ----------
    upload_id : str
        Pass to :meth:`UploadLinksResource.status`.
    token : str
        The link's credential (sent as ``X-Upload-Token``).
    page_url : str
        Browser page where a person picks the file.
    upload_url : str
        ``PUT`` the file here with the token.
    curl : str
        Ready terminal command for the upload.
    data_kind, data_format : str
        What the link accepts.
    max_bytes : int
        Largest file the link accepts.
    expires_at : str
        When the link stops working.
    """

    upload_id: str
    token: str
    page_url: str
    upload_url: str
    curl: str
    data_kind: str
    data_format: str
    max_bytes: int
    expires_at: str


class UploadLinkInfo(BaseModel):
    """What an upload link accepts, read with its token.

    Attributes
    ----------
    data_kind, data_format : str
        What the link accepts.
    max_bytes : int
        Largest file the link accepts.
    expires_at : str
        When the link stops working.
    used : bool
        Whether a file was already uploaded with it.
    """

    data_kind: str
    data_format: str
    max_bytes: int
    expires_at: str
    used: bool


class UploadLinkStatus(BaseModel):
    """Whether an upload link has been used.

    Attributes
    ----------
    upload_id : str
        The link.
    status : str
        ``waiting``, ``uploaded`` (``artifact`` is set), or ``expired``.
    artifact : Artifact or None
        The uploaded artifact.
    expires_at : str or None
        When the link stops working.
    """

    upload_id: str
    status: str
    artifact: Artifact | None = None
    expires_at: str | None = None
