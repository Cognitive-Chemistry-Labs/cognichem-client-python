"""Async CogniChem API client facade."""

from __future__ import annotations

import os

from cognichem_client._http import AsyncHttpClient
from cognichem_client.constants import DEFAULT_BASE_URL, DEFAULT_HTTP_TIMEOUT, ROUTES
from cognichem_client.resources.api_keys import AsyncApiKeysResource
from cognichem_client.resources.artifacts import AsyncArtifactsResource
from cognichem_client.resources.auth import AsyncAuthResource
from cognichem_client.resources.chat import AsyncChatResource
from cognichem_client.resources.events import AsyncEventsResource
from cognichem_client.resources.inference import AsyncInferenceResource
from cognichem_client.resources.jobs import AsyncJobsResource
from cognichem_client.resources.lookup import AsyncLookupResource
from cognichem_client.resources.models import AsyncModelsResource
from cognichem_client.resources.molecules import AsyncMoleculesResource
from cognichem_client.resources.reference import AsyncReferenceResource
from cognichem_client.resources.usage import AsyncUsageResource
from cognichem_client.resources.utils import AsyncUtilsResource
from cognichem_client.resources.wallet import AsyncWalletResource
from cognichem_client.resources.workflows import AsyncWorkflowsResource
from cognichem_client.types import HealthResponse


class AsyncCogniChem:
    """Asynchronous client for the CogniChem compute API (``/api/v1``).

    Parameters
    ----------
    api_key : str or None, optional
        Raw API key secret sent as ``X-Api-Key``.
    access_token : str or None, optional
        JWT access token sent as ``Authorization: Bearer``. Required for
        API key management routes when no API key should take precedence.
    base_url : str or None, optional
        API origin. Defaults to ``https://api.cognichem.com``.
    timeout : float, optional
        Default HTTP timeout in seconds.

    Notes
    -----
    Both credentials are optional. ``AsyncCogniChem()`` sends no auth
    header, so only the public routes work: ``auth.login_email`` and
    ``auth.refresh`` (both store the returned access token on the client),
    the upload-link calls ``artifacts.upload_links.info`` / ``upload`` (the
    link's token is the credential), ``health`` and ``ready``. Other calls
    raise :class:`~cognichem_client.errors.AuthenticationError` until you
    sign in. When both are set, the API key is sent, except on JWT-only
    routes (API key management, Assistant chat), which send the access token.

    Attributes
    ----------
    auth : AsyncAuthResource
        Authentication helpers (login, check, refresh, logout).
    api_keys : AsyncApiKeysResource
        API key CRUD and rotation (JWT required).
    jobs : AsyncJobsResource
        Long-running job submit/poll/result endpoints.
    inference : AsyncInferenceResource
        Inference submit/poll/result (model metadata lives on ``models``).
    utils : AsyncUtilsResource
        Short-running utility endpoints.
    usage : AsyncUsageResource
        Usage limit queries.
    workflows : AsyncWorkflowsResource
        Workflow validate / estimate / templates, plus ``runs`` and
        ``definitions``.
    artifacts : AsyncArtifactsResource
        Durable job / workflow artifacts (list, inspect, upload, download).
    events : AsyncEventsResource
        Job and workflow run completion events feed.
    wallet : AsyncWalletResource
        Wallet balance.
    lookup : AsyncLookupResource
        Science database lookups (PubChem, ChEMBL, Open Targets, UniProt,
        RCSB PDB, crystal databases, literature, AlphaFold DB).
    models : AsyncModelsResource
        Saved user models of every family, plus ``models.public``.
    molecules : AsyncMoleculesResource
        Structure drawings (SVG) and computed molecular properties.
    reference : AsyncReferenceResource
        Reference-KG literature search.
    chat : AsyncChatResource
        CogniChem Assistant chat (JWT only).
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        access_token: str | None = None,
        base_url: str | None = None,
        timeout: float = DEFAULT_HTTP_TIMEOUT,
    ) -> None:
        """Initialize the asynchronous client and resource namespaces.

        Parameters
        ----------
        api_key : str or None, optional
            Raw API key secret sent as ``X-Api-Key``.
        access_token : str or None, optional
            JWT access token sent as ``Authorization: Bearer``.
        base_url : str or None, optional
            API origin. Defaults to production when omitted.
        timeout : float, optional
            Default HTTP timeout in seconds.
        """
        self._http = AsyncHttpClient(
            base_url=base_url or DEFAULT_BASE_URL,
            api_key=api_key,
            access_token=access_token,
            timeout=timeout,
        )
        self.auth = AsyncAuthResource(self._http)
        self.api_keys = AsyncApiKeysResource(self._http)
        self.jobs = AsyncJobsResource(self._http)
        self.inference = AsyncInferenceResource(self._http)
        self.utils = AsyncUtilsResource(self._http)
        self.usage = AsyncUsageResource(self._http)
        self.workflows = AsyncWorkflowsResource(self._http)
        self.artifacts = AsyncArtifactsResource(self._http)
        self.events = AsyncEventsResource(self._http)
        self.wallet = AsyncWalletResource(self._http)
        self.lookup = AsyncLookupResource(self._http)
        self.models = AsyncModelsResource(self._http)
        self.molecules = AsyncMoleculesResource(self._http)
        self.reference = AsyncReferenceResource(self._http)
        self.chat = AsyncChatResource(self._http)

    @classmethod
    def from_env(
        cls,
        *,
        api_key_var: str = "COGNICHEM_API_KEY",
        access_token_var: str = "COGNICHEM_ACCESS_TOKEN",
        base_url_var: str = "COGNICHEM_BASE_URL",
        timeout: float = DEFAULT_HTTP_TIMEOUT,
    ) -> AsyncCogniChem:
        """Construct an async client from environment variables.

        Unset or empty variables count as absent. With neither credential
        set, the client starts signed out (see the class notes).

        Parameters
        ----------
        api_key_var : str, optional
            Environment variable holding the API key.
        access_token_var : str, optional
            Environment variable holding a JWT access token.
        base_url_var : str, optional
            Environment variable holding the API base URL.
        timeout : float, optional
            Default HTTP timeout in seconds.

        Returns
        -------
        AsyncCogniChem
            Configured async client instance.
        """
        return cls(
            api_key=os.environ.get(api_key_var) or None,
            access_token=os.environ.get(access_token_var) or None,
            base_url=os.environ.get(base_url_var) or None,
            timeout=timeout,
        )

    async def health(self) -> HealthResponse:
        """Check API liveness (``GET /health``, no auth needed).

        Returns
        -------
        HealthResponse
            ``status`` is ``ok`` when the API is up.
        """
        data = await self._http.request("GET", ROUTES["health"])
        return HealthResponse.model_validate(data)

    async def ready(self) -> HealthResponse:
        """Check API readiness (``GET /ready``, no auth needed).

        Returns
        -------
        HealthResponse
            ``status`` is ``ready`` when dependencies are reachable.

        Raises
        ------
        ServerError
            When the API is not ready (503).
        """
        data = await self._http.request("GET", ROUTES["ready"])
        return HealthResponse.model_validate(data)

    async def aclose(self) -> None:
        """Close the underlying async HTTP client and free connections.

        Returns
        -------
        None
        """
        await self._http.aclose()

    async def __aenter__(self) -> AsyncCogniChem:
        """Enter an async context manager that closes the client on exit.

        Returns
        -------
        AsyncCogniChem
            This client instance.
        """
        return self

    async def __aexit__(self, *args: object) -> None:
        """Exit the async context manager and close the client.

        Parameters
        ----------
        *args : object
            Standard context-manager exception info (unused).
        """
        await self.aclose()
