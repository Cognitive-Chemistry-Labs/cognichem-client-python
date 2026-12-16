"""Sync CogniChem API client facade."""

from __future__ import annotations

import os

from cognichem_client._http import HttpClient
from cognichem_client.constants import DEFAULT_BASE_URL, DEFAULT_HTTP_TIMEOUT, ROUTES
from cognichem_client.resources.api_keys import ApiKeysResource
from cognichem_client.resources.artifacts import ArtifactsResource
from cognichem_client.resources.auth import AuthResource
from cognichem_client.resources.chat import ChatResource
from cognichem_client.resources.events import EventsResource
from cognichem_client.resources.inference import InferenceResource
from cognichem_client.resources.jobs import JobsResource
from cognichem_client.resources.lookup import LookupResource
from cognichem_client.resources.models import ModelsResource
from cognichem_client.resources.molecules import MoleculesResource
from cognichem_client.resources.reference import ReferenceResource
from cognichem_client.resources.usage import UsageResource
from cognichem_client.resources.utils import UtilsResource
from cognichem_client.resources.wallet import WalletResource
from cognichem_client.resources.workflows import WorkflowsResource
from cognichem_client.types import HealthResponse


class CogniChem:
    """Synchronous client for the CogniChem compute API (``/api/v1``).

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
    Both credentials are optional. ``CogniChem()`` sends no auth header, so
    only the public routes work: ``auth.login_email`` and ``auth.refresh``
    (both store the returned access token on the client), the upload-link
    calls ``artifacts.upload_links.info`` / ``upload`` (the link's token is
    the credential), ``health`` and ``ready``. Other calls raise
    :class:`~cognichem_client.errors.AuthenticationError` until you sign in.
    When both are set, the API key is sent, except on JWT-only routes
    (API key management, Assistant chat), which send the access token.

    Attributes
    ----------
    auth : AuthResource
        Authentication helpers (login, check, refresh, logout).
    api_keys : ApiKeysResource
        API key CRUD and rotation (JWT required).
    jobs : JobsResource
        Long-running job submit/poll/result endpoints.
    inference : InferenceResource
        Inference submit/poll/result (model metadata lives on ``models``).
    utils : UtilsResource
        Short-running utility endpoints.
    usage : UsageResource
        Usage limit queries.
    workflows : WorkflowsResource
        Workflow validate / estimate / templates, plus ``runs`` and
        ``definitions``.
    artifacts : ArtifactsResource
        Durable job / workflow artifacts (list, inspect, upload, download).
    events : EventsResource
        Job and workflow run completion events feed.
    wallet : WalletResource
        Wallet balance.
    lookup : LookupResource
        Science database lookups (PubChem, ChEMBL, Open Targets, UniProt,
        RCSB PDB, crystal databases, literature, AlphaFold DB).
    models : ModelsResource
        Saved user models of every family, plus ``models.public``.
    molecules : MoleculesResource
        Structure drawings (SVG) and computed molecular properties.
    reference : ReferenceResource
        Reference-KG literature search.
    chat : ChatResource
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
        """Initialize the synchronous client and resource namespaces.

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
        self._http = HttpClient(
            base_url=base_url or DEFAULT_BASE_URL,
            api_key=api_key,
            access_token=access_token,
            timeout=timeout,
        )
        self.auth = AuthResource(self._http)
        self.api_keys = ApiKeysResource(self._http)
        self.jobs = JobsResource(self._http)
        self.inference = InferenceResource(self._http)
        self.utils = UtilsResource(self._http)
        self.usage = UsageResource(self._http)
        self.workflows = WorkflowsResource(self._http)
        self.artifacts = ArtifactsResource(self._http)
        self.events = EventsResource(self._http)
        self.wallet = WalletResource(self._http)
        self.lookup = LookupResource(self._http)
        self.models = ModelsResource(self._http)
        self.molecules = MoleculesResource(self._http)
        self.reference = ReferenceResource(self._http)
        self.chat = ChatResource(self._http)

    @classmethod
    def from_env(
        cls,
        *,
        api_key_var: str = "COGNICHEM_API_KEY",
        access_token_var: str = "COGNICHEM_ACCESS_TOKEN",
        base_url_var: str = "COGNICHEM_BASE_URL",
        timeout: float = DEFAULT_HTTP_TIMEOUT,
    ) -> CogniChem:
        """Construct a client from environment variables.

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
        CogniChem
            Configured client instance.
        """
        return cls(
            api_key=os.environ.get(api_key_var) or None,
            access_token=os.environ.get(access_token_var) or None,
            base_url=os.environ.get(base_url_var) or None,
            timeout=timeout,
        )

    def health(self) -> HealthResponse:
        """Check API liveness (``GET /health``, no auth needed).

        Returns
        -------
        HealthResponse
            ``status`` is ``ok`` when the API is up.
        """
        data = self._http.request("GET", ROUTES["health"])
        return HealthResponse.model_validate(data)

    def ready(self) -> HealthResponse:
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
        data = self._http.request("GET", ROUTES["ready"])
        return HealthResponse.model_validate(data)

    def close(self) -> None:
        """Close the underlying HTTP client and free connections.

        Returns
        -------
        None
        """
        self._http.close()

    def __enter__(self) -> CogniChem:
        """Enter a context manager that closes the client on exit.

        Returns
        -------
        CogniChem
            This client instance.
        """
        return self

    def __exit__(self, *args: object) -> None:
        """Exit the context manager and close the client.

        Parameters
        ----------
        *args : object
            Standard context-manager exception info (unused).
        """
        self.close()
