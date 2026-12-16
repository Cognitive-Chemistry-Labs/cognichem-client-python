"""Durable artifact resource clients under ``/artifacts``."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

from cognichem_client._http import AsyncHttpClient, HttpClient, ensure_idempotency_key
from cognichem_client.constants import ROUTES
from cognichem_client.resources.jobs import _maybe_save
from cognichem_client.types import (
    Artifact,
    ArtifactBulkDeleteResult,
    ArtifactDownloadLink,
    ArtifactFileList,
    ArtifactImpactList,
    ArtifactListResponse,
    ArtifactPin,
    ArtifactUsage,
    BinaryResult,
    MessageResponse,
    UploadLink,
    UploadLinkInfo,
    UploadLinkStatus,
)

UploadMode = Literal["cognichem_zip", "raw_file"]
ArtifactSource = Literal["run", "job", "upload"]
ArtifactSort = Literal["newest", "oldest", "expiring", "largest"]


def artifact_ref(
    artifact_id: str, port: str, *, records: Sequence[str] | None = None
) -> dict[str, Any]:
    """Build an ``$artifact`` reference for workflow params or job payloads.

    Parameters
    ----------
    artifact_id : str
        Artifact identifier.
    port : str
        Manifest port to bind (e.g. ``structure``, ``poses``).
    records : sequence of str or None, optional
        Keep only these manifest record ids.

    Returns
    -------
    dict
        ``{"$artifact": {"id": ..., "port": ..., "records"?: [...]}}``.

    Examples
    --------
    >>> artifact_ref("art-1", "structure")
    {'$artifact': {'id': 'art-1', 'port': 'structure'}}
    """
    ref: dict[str, Any] = {"id": artifact_id, "port": port}
    if records is not None:
        ref["records"] = list(records)
    return {"$artifact": ref}


def _list_params(
    *,
    limit: int | None,
    offset: int | None,
    data_kind: str | None,
    data_format: str | None,
    run_id: str | None,
    include_archive: bool,
    q: str | None = None,
    source: str | None = None,
    sort: str | None = None,
) -> dict[str, Any] | None:
    """Build ``GET /artifacts`` query parameters, dropping unset values.

    Parameters
    ----------
    limit, offset : int or None
        Pagination.
    data_kind, data_format, run_id : str or None
        Filters.
    include_archive : bool
        Whether to include ``archive`` ports.
    q, source, sort : str or None
        Search words, source filter, and sort order.

    Returns
    -------
    dict or None
        Query parameters, or ``None`` when nothing is set.
    """
    params: dict[str, Any] = {
        "limit": limit,
        "offset": offset,
        "data_kind": data_kind,
        "data_format": data_format,
        "run_id": run_id,
        "q": q,
        "source": source,
        "sort": sort,
    }
    if include_archive:
        params["include_archive"] = "true"
    return {k: v for k, v in params.items() if v is not None} or None


def _upload_parts(
    file: str | Path | bytes,
    *,
    filename: str | None,
    mode: UploadMode | None,
    data_kind: str | None,
    data_format: str | None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Build multipart ``files`` and form ``data`` for ``POST /artifacts``.

    Parameters
    ----------
    file : str or Path or bytes
        File path or raw bytes.
    filename : str or None
        Upload filename (defaults to the path name, or ``upload`` / ``.zip``).
    mode : {"cognichem_zip", "raw_file"} or None
        Upload mode; inferred when ``None`` (``raw_file`` when ``data_kind``
        is set, otherwise ``cognichem_zip``).
    data_kind, data_format : str or None
        Required for ``raw_file`` (e.g. ``protein_structure`` / ``pdb``).

    Returns
    -------
    tuple of (dict, dict)
        httpx ``files`` and ``data`` arguments.

    Raises
    ------
    ValueError
        If ``raw_file`` is missing ``data_kind`` or ``data_format``.
    """
    if isinstance(file, bytes):
        content = file
        name = filename
    else:
        path = Path(file)
        content = path.read_bytes()
        name = filename or path.name
    resolved_mode = mode or ("raw_file" if data_kind else "cognichem_zip")
    if resolved_mode == "raw_file" and not (data_kind and data_format):
        raise ValueError("raw_file uploads need data_kind and data_format")
    name = name or ("result.zip" if resolved_mode == "cognichem_zip" else "upload")
    data: dict[str, str] = {"mode": resolved_mode}
    if data_kind:
        data["data_kind"] = data_kind
    if data_format:
        data["data_format"] = data_format
    return {"file": (name, content)}, data


def _upload_filename_header(filename: str) -> str:
    """Encode ``X-Upload-Filename`` (RFC 5987 when not plain ASCII).

    Parameters
    ----------
    filename : str
        File name.

    Returns
    -------
    str
        Header value.
    """
    if filename.isascii() and filename.isprintable():
        return filename
    return "UTF-8''" + quote(filename, safe="")


class UploadLinksResource:
    """Synchronous upload links under ``client.artifacts.upload_links``.

    An upload link lets someone without your credentials add one file to
    your artifact library: give them ``page_url`` (a browser page) or
    ``curl``. Scripts that hold an API key can use
    :meth:`ArtifactsResource.upload` instead.

    Parameters
    ----------
    http : HttpClient
        Shared HTTP transport.
    """

    def __init__(self, http: HttpClient) -> None:
        """Attach the shared HTTP transport.

        Parameters
        ----------
        http : HttpClient
            Shared HTTP transport.
        """
        self._http = http

    def create(self, *, data_kind: str, data_format: str) -> UploadLink:
        """Sign a single-use link for one file of a kind and format.

        Parameters
        ----------
        data_kind : str
            Kind of file (e.g. ``protein_structure``, ``molecule_set``).
        data_format : str
            Format (e.g. ``pdb``, ``sdf``).

        Returns
        -------
        UploadLink
            Link, token, browser page, and ready ``curl`` command.
        """
        data = self._http.request(
            "POST",
            ROUTES["artifact_upload_links"],
            json={"data_kind": data_kind, "data_format": data_format},
        )
        return UploadLink.model_validate(data)

    def status(self, upload_id: str) -> UploadLinkStatus:
        """Check whether an upload link has been used.

        Parameters
        ----------
        upload_id : str
            ``upload_id`` from :meth:`create`.

        Returns
        -------
        UploadLinkStatus
            ``waiting``, ``uploaded`` (with the artifact), or ``expired``.
        """
        data = self._http.request(
            "GET", ROUTES["artifact_upload_link_status"].format(upload_id=upload_id)
        )
        return UploadLinkStatus.model_validate(data)

    def info(self, token: str) -> UploadLinkInfo:
        """Read what an upload link accepts, with only its token.

        Parameters
        ----------
        token : str
            The link's token.

        Returns
        -------
        UploadLinkInfo
            Kind, format, size limit, expiry, and whether it was used.
        """
        data = self._http.request(
            "GET",
            ROUTES["artifact_upload_link_info"],
            headers={"X-Upload-Token": token},
            authenticate=False,
        )
        return UploadLinkInfo.model_validate(data)

    def upload(
        self,
        token: str,
        file: str | Path | bytes,
        *,
        filename: str | None = None,
    ) -> Artifact:
        """Upload one file with an upload link's token.

        Sends no API key: the token is the credential, and the file lands in
        the link owner's library. Sending the same file again returns the
        same artifact.

        Parameters
        ----------
        token : str
            The link's token.
        file : str or Path or bytes
            File path or raw bytes.
        filename : str or None, optional
            Name for the artifact (defaults to the path name).

        Returns
        -------
        Artifact
            The stored artifact.
        """
        if isinstance(file, bytes):
            content, name = file, filename
        else:
            path = Path(file)
            content, name = path.read_bytes(), filename or path.name
        headers = {"X-Upload-Token": token}
        if name:
            headers["X-Upload-Filename"] = _upload_filename_header(name)
        data = self._http.request(
            "PUT",
            ROUTES["artifact_upload_put"],
            content=content,
            content_type="application/octet-stream",
            headers=headers,
            authenticate=False,
        )
        return Artifact.model_validate(data)


class AsyncUploadLinksResource:
    """Asynchronous upload links under ``client.artifacts.upload_links``.

    An upload link lets someone without your credentials add one file to
    your artifact library: give them ``page_url`` (a browser page) or
    ``curl``. Scripts that hold an API key can use
    :meth:`ArtifactsResource.upload` instead.

    Parameters
    ----------
    http : AsyncHttpClient
        Shared async HTTP transport.
    """

    def __init__(self, http: AsyncHttpClient) -> None:
        """Attach the shared HTTP transport.

        Parameters
        ----------
        http : AsyncHttpClient
            Shared async HTTP transport.
        """
        self._http = http

    async def create(self, *, data_kind: str, data_format: str) -> UploadLink:
        """Sign a single-use link for one file of a kind and format.

        Parameters
        ----------
        data_kind : str
            Kind of file (e.g. ``protein_structure``, ``molecule_set``).
        data_format : str
            Format (e.g. ``pdb``, ``sdf``).

        Returns
        -------
        UploadLink
            Link, token, browser page, and ready ``curl`` command.
        """
        data = await self._http.request(
            "POST",
            ROUTES["artifact_upload_links"],
            json={"data_kind": data_kind, "data_format": data_format},
        )
        return UploadLink.model_validate(data)

    async def status(self, upload_id: str) -> UploadLinkStatus:
        """Check whether an upload link has been used.

        Parameters
        ----------
        upload_id : str
            ``upload_id`` from :meth:`create`.

        Returns
        -------
        UploadLinkStatus
            ``waiting``, ``uploaded`` (with the artifact), or ``expired``.
        """
        data = await self._http.request(
            "GET", ROUTES["artifact_upload_link_status"].format(upload_id=upload_id)
        )
        return UploadLinkStatus.model_validate(data)

    async def info(self, token: str) -> UploadLinkInfo:
        """Read what an upload link accepts, with only its token.

        Parameters
        ----------
        token : str
            The link's token.

        Returns
        -------
        UploadLinkInfo
            Kind, format, size limit, expiry, and whether it was used.
        """
        data = await self._http.request(
            "GET",
            ROUTES["artifact_upload_link_info"],
            headers={"X-Upload-Token": token},
            authenticate=False,
        )
        return UploadLinkInfo.model_validate(data)

    async def upload(
        self,
        token: str,
        file: str | Path | bytes,
        *,
        filename: str | None = None,
    ) -> Artifact:
        """Upload one file with an upload link's token.

        Sends no API key: the token is the credential, and the file lands in
        the link owner's library. Sending the same file again returns the
        same artifact.

        Parameters
        ----------
        token : str
            The link's token.
        file : str or Path or bytes
            File path or raw bytes.
        filename : str or None, optional
            Name for the artifact (defaults to the path name).

        Returns
        -------
        Artifact
            The stored artifact.
        """
        if isinstance(file, bytes):
            content, name = file, filename
        else:
            path = Path(file)
            content, name = path.read_bytes(), filename or path.name
        headers = {"X-Upload-Token": token}
        if name:
            headers["X-Upload-Filename"] = _upload_filename_header(name)
        data = await self._http.request(
            "PUT",
            ROUTES["artifact_upload_put"],
            content=content,
            content_type="application/octet-stream",
            headers=headers,
            authenticate=False,
        )
        return Artifact.model_validate(data)


class ArtifactsResource:
    """Synchronous artifact endpoints under ``/artifacts``.

    Artifacts are durable job / workflow outputs described by a manifest of
    ports and records. Bind them into workflow params or job payloads with
    :func:`artifact_ref`, and fetch single records with :meth:`download`
    ``record=`` instead of whole zips.

    Parameters
    ----------
    http : HttpClient
        Shared HTTP transport.

    Attributes
    ----------
    upload_links : UploadLinksResource
        Single-use upload links for one file each.
    """

    def __init__(self, http: HttpClient) -> None:
        """Attach the shared HTTP transport.

        Parameters
        ----------
        http : HttpClient
            Shared HTTP transport.
        """
        self._http = http
        self.upload_links = UploadLinksResource(http)

    def list(
        self,
        *,
        limit: int | None = None,
        offset: int | None = None,
        data_kind: str | None = None,
        data_format: str | None = None,
        run_id: str | None = None,
        include_archive: bool = False,
        q: str | None = None,
        source: ArtifactSource | None = None,
        sort: ArtifactSort | None = None,
    ) -> ArtifactListResponse:
        """List owned artifacts, one item per chainable manifest port.

        Parameters
        ----------
        limit : int or None, optional
            Artifacts per page (1-100).
        offset : int or None, optional
            Page offset (use ``next_offset`` from the previous page).
        data_kind : str or None, optional
            Keep only ports of this kind (e.g. ``molecule_set``).
        data_format : str or None, optional
            Keep only ports of this format (e.g. ``sdf``).
        run_id : str or None, optional
            Keep only artifacts from this workflow run.
        include_archive : bool, optional
            Also list whole-zip ``archive`` ports.
        q : str or None, optional
            Words to match, all of them, against the artifact id, upload
            name, job or run name, tool, and output ports.
        source : {"run", "job", "upload"} or None, optional
            Keep only artifacts from this source.
        sort : {"newest", "oldest", "expiring", "largest"} or None, optional
            Sort order (server default ``newest``; ``expiring`` lists the
            soonest-expiring first and pinned artifacts last).

        Returns
        -------
        ArtifactListResponse
            Page of artifact ports.
        """
        data = self._http.request(
            "GET",
            ROUTES["artifacts_list"],
            params=_list_params(
                limit=limit,
                offset=offset,
                data_kind=data_kind,
                data_format=data_format,
                run_id=run_id,
                include_archive=include_archive,
                q=q,
                source=source,
                sort=sort,
            ),
        )
        return ArtifactListResponse.model_validate(data)

    def usage(self) -> ArtifactUsage:
        """Return artifact storage usage against the tier quota.

        Returns
        -------
        ArtifactUsage
            Used bytes, quota, artifact count, and tier.
        """
        data = self._http.request("GET", ROUTES["artifacts_usage"])
        return ArtifactUsage.model_validate(data)

    def upload(
        self,
        file: str | Path | bytes,
        *,
        mode: UploadMode | None = None,
        data_kind: str | None = None,
        data_format: str | None = None,
        filename: str | None = None,
        idempotency_key: str | None = None,
    ) -> Artifact:
        """Upload a library artifact.

        Parameters
        ----------
        file : str or Path or bytes
            File path or raw bytes.
        mode : {"cognichem_zip", "raw_file"} or None, optional
            ``cognichem_zip`` for a CogniChem ``result.zip``; ``raw_file`` for
            an allowlisted PDB / SDF / SMILES file. Inferred when omitted
            (``raw_file`` if ``data_kind`` is given).
        data_kind : str or None, optional
            Required for ``raw_file`` (e.g. ``protein_structure``).
        data_format : str or None, optional
            Required for ``raw_file`` (e.g. ``pdb``).
        filename : str or None, optional
            Upload filename (defaults to the path name).
        idempotency_key : str or None, optional
            Idempotency key for safe retries. A random key is generated when
            omitted (API-key callers must send one).

        Returns
        -------
        Artifact
            The stored artifact and its manifest.

        Raises
        ------
        ValueError
            If ``raw_file`` is missing ``data_kind`` or ``data_format``.
        """
        files, form = _upload_parts(
            file,
            filename=filename,
            mode=mode,
            data_kind=data_kind,
            data_format=data_format,
        )
        data = self._http.request(
            "POST",
            ROUTES["artifacts_upload"],
            data=form,
            files=files,
            content_type=None,
            idempotency_key=ensure_idempotency_key(idempotency_key),
        )
        return Artifact.model_validate(data)

    def get(self, artifact_id: str) -> Artifact:
        """Fetch metadata and the parsed manifest of an owned artifact.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        Artifact
            Metadata plus manifest (ports and records).
        """
        data = self._http.request(
            "GET", ROUTES["artifacts_get"].format(artifact_id=artifact_id)
        )
        return Artifact.model_validate(data)

    def download(
        self,
        artifact_id: str,
        *,
        record: str | None = None,
        port: str | None = None,
        path: str | None = None,
        save_path: str | Path | None = None,
    ) -> BinaryResult:
        """Download a whole artifact zip, one manifest record, or one file.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.
        record : str or None, optional
            Manifest record id to fetch alone. Required for virtual artifacts.
        port : str or None, optional
            Port that scopes ``record`` when the id is ambiguous.
        path : str or None, optional
            One file inside the zip, by its path (see :meth:`files`); used
            when ``record`` is not set.
        save_path : str or Path or None, optional
            Optional file or directory path to write the bytes.

        Returns
        -------
        BinaryResult
            Content bytes plus filename and media type.
        """
        params = {
            k: v for k, v in {"record": record, "port": port, "path": path}.items() if v
        }
        result = self._http.request(
            "GET",
            ROUTES["artifacts_download"].format(artifact_id=artifact_id),
            params=params or None,
            expect_json=False,
        )
        assert isinstance(result, BinaryResult)
        return _maybe_save(result, save_path)

    def delete(self, artifact_id: str) -> MessageResponse:
        """Delete an owned artifact and its stored files.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        MessageResponse
            Server confirmation message.
        """
        data = self._http.request(
            "DELETE", ROUTES["artifacts_delete"].format(artifact_id=artifact_id)
        )
        return MessageResponse.model_validate(data)

    def files(self, artifact_id: str, *, prefix: str | None = None) -> ArtifactFileList:
        """List the files inside an artifact's zip without reading them.

        Read one with :meth:`download` ``path=``.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.
        prefix : str or None, optional
            Folder to list (e.g. ``poses/``); narrows the listing before its
            5,000-file cap.

        Returns
        -------
        ArtifactFileList
            Files, counts, and per-folder totals.
        """
        data = self._http.request(
            "GET",
            ROUTES["artifacts_files"].format(artifact_id=artifact_id),
            params={"prefix": prefix} if prefix else None,
        )
        return ArtifactFileList.model_validate(data)

    def download_link(self, artifact_id: str) -> ArtifactDownloadLink:
        """Sign a short-lived link that downloads the artifact's whole zip.

        Use it for zips above the direct download's size limit.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        ArtifactDownloadLink
            ``url`` to open within a few minutes, plus size and expiry.
        """
        data = self._http.request(
            "POST", ROUTES["artifacts_download_link"].format(artifact_id=artifact_id)
        )
        return ArtifactDownloadLink.model_validate(data)

    def pin(self, artifact_id: str) -> ArtifactPin:
        """Pin an artifact so it does not expire.

        A pinned artifact still counts toward the storage quota and can still
        be deleted. Pinning a workflow filter output also pins the artifacts
        it was made from. Repeating a pin is a no-op.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        ArtifactPin
            Pin state.
        """
        data = self._http.request(
            "PUT", ROUTES["artifacts_pin"].format(artifact_id=artifact_id)
        )
        return ArtifactPin.model_validate(data)

    def unpin(self, artifact_id: str) -> ArtifactPin:
        """Let a pinned artifact expire again.

        Its plan's retention starts again from now. Refused with 409 while
        pinned artifacts made from it still need it.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        ArtifactPin
            Pin state, with the new ``expires_at``.
        """
        data = self._http.request(
            "DELETE", ROUTES["artifacts_pin"].format(artifact_id=artifact_id)
        )
        return ArtifactPin.model_validate(data)

    def impact(self, artifact_ids: Sequence[str]) -> ArtifactImpactList:
        """Report what deleting artifacts would touch (advisory only).

        Parameters
        ----------
        artifact_ids : sequence of str
            Up to 50 artifact ids; ids you don't own are left out.

        Returns
        -------
        ArtifactImpactList
            Per artifact: derived artifacts, jobs, saved models, and active
            runs.
        """
        data = self._http.request(
            "GET", ROUTES["artifacts_impact"], params={"ids": list(artifact_ids)}
        )
        return ArtifactImpactList.model_validate(data)

    def delete_many(
        self, artifact_ids: Sequence[str], *, idempotency_key: str | None = None
    ) -> ArtifactBulkDeleteResult:
        """Delete up to 50 artifacts, each with its derived artifacts.

        One failure doesn't stop the rest; every id is reported as
        ``deleted``, ``not_found``, or ``failed``.

        Parameters
        ----------
        artifact_ids : sequence of str
            Artifact ids.
        idempotency_key : str or None, optional
            Idempotency key for safe retries (generated when omitted).

        Returns
        -------
        ArtifactBulkDeleteResult
            Outcome per id.
        """
        data = self._http.request(
            "POST",
            ROUTES["artifacts_bulk_delete"],
            json={"artifact_ids": list(artifact_ids)},
            idempotency_key=ensure_idempotency_key(idempotency_key),
        )
        return ArtifactBulkDeleteResult.model_validate(data)


class AsyncArtifactsResource:
    """Asynchronous artifact endpoints under ``/artifacts``.

    Parameters
    ----------
    http : AsyncHttpClient
        Shared async HTTP transport.
    """

    def __init__(self, http: AsyncHttpClient) -> None:
        """Attach the shared async HTTP transport.

        Parameters
        ----------
        http : AsyncHttpClient
            Shared async HTTP transport.
        """
        self._http = http
        self.upload_links = AsyncUploadLinksResource(http)

    async def list(
        self,
        *,
        limit: int | None = None,
        offset: int | None = None,
        data_kind: str | None = None,
        data_format: str | None = None,
        run_id: str | None = None,
        include_archive: bool = False,
        q: str | None = None,
        source: ArtifactSource | None = None,
        sort: ArtifactSort | None = None,
    ) -> ArtifactListResponse:
        """List owned artifacts, one item per chainable manifest port.

        Parameters
        ----------
        limit : int or None, optional
            Artifacts per page (1-100).
        offset : int or None, optional
            Page offset (use ``next_offset`` from the previous page).
        data_kind : str or None, optional
            Keep only ports of this kind (e.g. ``molecule_set``).
        data_format : str or None, optional
            Keep only ports of this format (e.g. ``sdf``).
        run_id : str or None, optional
            Keep only artifacts from this workflow run.
        include_archive : bool, optional
            Also list whole-zip ``archive`` ports.
        q : str or None, optional
            Words to match, all of them, against the artifact id, upload
            name, job or run name, tool, and output ports.
        source : {"run", "job", "upload"} or None, optional
            Keep only artifacts from this source.
        sort : {"newest", "oldest", "expiring", "largest"} or None, optional
            Sort order (server default ``newest``; ``expiring`` lists the
            soonest-expiring first and pinned artifacts last).

        Returns
        -------
        ArtifactListResponse
            Page of artifact ports.
        """
        data = await self._http.request(
            "GET",
            ROUTES["artifacts_list"],
            params=_list_params(
                limit=limit,
                offset=offset,
                data_kind=data_kind,
                data_format=data_format,
                run_id=run_id,
                include_archive=include_archive,
                q=q,
                source=source,
                sort=sort,
            ),
        )
        return ArtifactListResponse.model_validate(data)

    async def usage(self) -> ArtifactUsage:
        """Return artifact storage usage against the tier quota.

        Returns
        -------
        ArtifactUsage
            Used bytes, quota, artifact count, and tier.
        """
        data = await self._http.request("GET", ROUTES["artifacts_usage"])
        return ArtifactUsage.model_validate(data)

    async def upload(
        self,
        file: str | Path | bytes,
        *,
        mode: UploadMode | None = None,
        data_kind: str | None = None,
        data_format: str | None = None,
        filename: str | None = None,
        idempotency_key: str | None = None,
    ) -> Artifact:
        """Upload a library artifact.

        Parameters
        ----------
        file : str or Path or bytes
            File path or raw bytes.
        mode : {"cognichem_zip", "raw_file"} or None, optional
            Upload mode; inferred when omitted (``raw_file`` if ``data_kind``
            is given).
        data_kind : str or None, optional
            Required for ``raw_file`` (e.g. ``protein_structure``).
        data_format : str or None, optional
            Required for ``raw_file`` (e.g. ``pdb``).
        filename : str or None, optional
            Upload filename (defaults to the path name).
        idempotency_key : str or None, optional
            Idempotency key for safe retries. A random key is generated when
            omitted (API-key callers must send one).

        Returns
        -------
        Artifact
            The stored artifact and its manifest.

        Raises
        ------
        ValueError
            If ``raw_file`` is missing ``data_kind`` or ``data_format``.
        """
        files, form = _upload_parts(
            file,
            filename=filename,
            mode=mode,
            data_kind=data_kind,
            data_format=data_format,
        )
        data = await self._http.request(
            "POST",
            ROUTES["artifacts_upload"],
            data=form,
            files=files,
            content_type=None,
            idempotency_key=ensure_idempotency_key(idempotency_key),
        )
        return Artifact.model_validate(data)

    async def get(self, artifact_id: str) -> Artifact:
        """Fetch metadata and the parsed manifest of an owned artifact.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        Artifact
            Metadata plus manifest (ports and records).
        """
        data = await self._http.request(
            "GET", ROUTES["artifacts_get"].format(artifact_id=artifact_id)
        )
        return Artifact.model_validate(data)

    async def download(
        self,
        artifact_id: str,
        *,
        record: str | None = None,
        port: str | None = None,
        path: str | None = None,
        save_path: str | Path | None = None,
    ) -> BinaryResult:
        """Download a whole artifact zip, one manifest record, or one file.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.
        record : str or None, optional
            Manifest record id to fetch alone. Required for virtual artifacts.
        port : str or None, optional
            Port that scopes ``record`` when the id is ambiguous.
        path : str or None, optional
            One file inside the zip, by its path (see :meth:`files`); used
            when ``record`` is not set.
        save_path : str or Path or None, optional
            Optional file or directory path to write the bytes.

        Returns
        -------
        BinaryResult
            Content bytes plus filename and media type.
        """
        params = {
            k: v for k, v in {"record": record, "port": port, "path": path}.items() if v
        }
        result = await self._http.request(
            "GET",
            ROUTES["artifacts_download"].format(artifact_id=artifact_id),
            params=params or None,
            expect_json=False,
        )
        assert isinstance(result, BinaryResult)
        return _maybe_save(result, save_path)

    async def delete(self, artifact_id: str) -> MessageResponse:
        """Delete an owned artifact and its stored files.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        MessageResponse
            Server confirmation message.
        """
        data = await self._http.request(
            "DELETE", ROUTES["artifacts_delete"].format(artifact_id=artifact_id)
        )
        return MessageResponse.model_validate(data)

    async def files(
        self, artifact_id: str, *, prefix: str | None = None
    ) -> ArtifactFileList:
        """List the files inside an artifact's zip without reading them.

        Read one with :meth:`download` ``path=``.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.
        prefix : str or None, optional
            Folder to list (e.g. ``poses/``); narrows the listing before its
            5,000-file cap.

        Returns
        -------
        ArtifactFileList
            Files, counts, and per-folder totals.
        """
        data = await self._http.request(
            "GET",
            ROUTES["artifacts_files"].format(artifact_id=artifact_id),
            params={"prefix": prefix} if prefix else None,
        )
        return ArtifactFileList.model_validate(data)

    async def download_link(self, artifact_id: str) -> ArtifactDownloadLink:
        """Sign a short-lived link that downloads the artifact's whole zip.

        Use it for zips above the direct download's size limit.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        ArtifactDownloadLink
            ``url`` to open within a few minutes, plus size and expiry.
        """
        data = await self._http.request(
            "POST", ROUTES["artifacts_download_link"].format(artifact_id=artifact_id)
        )
        return ArtifactDownloadLink.model_validate(data)

    async def pin(self, artifact_id: str) -> ArtifactPin:
        """Pin an artifact so it does not expire.

        A pinned artifact still counts toward the storage quota and can still
        be deleted. Pinning a workflow filter output also pins the artifacts
        it was made from. Repeating a pin is a no-op.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        ArtifactPin
            Pin state.
        """
        data = await self._http.request(
            "PUT", ROUTES["artifacts_pin"].format(artifact_id=artifact_id)
        )
        return ArtifactPin.model_validate(data)

    async def unpin(self, artifact_id: str) -> ArtifactPin:
        """Let a pinned artifact expire again.

        Its plan's retention starts again from now. Refused with 409 while
        pinned artifacts made from it still need it.

        Parameters
        ----------
        artifact_id : str
            Artifact identifier.

        Returns
        -------
        ArtifactPin
            Pin state, with the new ``expires_at``.
        """
        data = await self._http.request(
            "DELETE", ROUTES["artifacts_pin"].format(artifact_id=artifact_id)
        )
        return ArtifactPin.model_validate(data)

    async def impact(self, artifact_ids: Sequence[str]) -> ArtifactImpactList:
        """Report what deleting artifacts would touch (advisory only).

        Parameters
        ----------
        artifact_ids : sequence of str
            Up to 50 artifact ids; ids you don't own are left out.

        Returns
        -------
        ArtifactImpactList
            Per artifact: derived artifacts, jobs, saved models, and active
            runs.
        """
        data = await self._http.request(
            "GET", ROUTES["artifacts_impact"], params={"ids": list(artifact_ids)}
        )
        return ArtifactImpactList.model_validate(data)

    async def delete_many(
        self, artifact_ids: Sequence[str], *, idempotency_key: str | None = None
    ) -> ArtifactBulkDeleteResult:
        """Delete up to 50 artifacts, each with its derived artifacts.

        One failure doesn't stop the rest; every id is reported as
        ``deleted``, ``not_found``, or ``failed``.

        Parameters
        ----------
        artifact_ids : sequence of str
            Artifact ids.
        idempotency_key : str or None, optional
            Idempotency key for safe retries (generated when omitted).

        Returns
        -------
        ArtifactBulkDeleteResult
            Outcome per id.
        """
        data = await self._http.request(
            "POST",
            ROUTES["artifacts_bulk_delete"],
            json={"artifact_ids": list(artifact_ids)},
            idempotency_key=ensure_idempotency_key(idempotency_key),
        )
        return ArtifactBulkDeleteResult.model_validate(data)
