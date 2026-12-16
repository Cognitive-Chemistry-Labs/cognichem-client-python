"""Saved model resource clients under ``/user-models`` and ``/public-models``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from cognichem_client._http import AsyncHttpClient, HttpClient, ensure_idempotency_key
from cognichem_client.constants import ROUTES
from cognichem_client.types import (
    MessageResponse,
    PublicModelDetail,
    PublicModelList,
    PublishModelResult,
    RetirePublicModelResult,
    SavedModelDetail,
    UserModelList,
)


def _type_params(model_type: str | None, **extra: Any) -> dict[str, Any] | None:
    """Build list query parameters, dropping unset values.

    Parameters
    ----------
    model_type : str or None
        Model family filter.
    **extra : any
        Other query parameters.

    Returns
    -------
    dict or None
        Query parameters, or ``None`` when nothing is set.
    """
    params = {"model_type": model_type, **extra}
    return {k: v for k, v in params.items() if v is not None} or None


class PublicModelsResource:
    """Synchronous public model endpoints under ``client.models.public``.

    Public models are ready models anyone can predict with; inference
    selects one by ``model_type`` and ``name``.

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

    def list(self, *, model_type: str | None = None) -> PublicModelList:
        """List the ready public models, by type and name.

        Parameters
        ----------
        model_type : str or None, optional
            Only models of this family (e.g. ``mpnn``, ``qsar``).

        Returns
        -------
        PublicModelList
            Public models.
        """
        data = self._http.request(
            "GET", ROUTES["public_models"], params=_type_params(model_type)
        )
        return PublicModelList.model_validate(data)

    def get(self, model_id: str) -> PublicModelDetail:
        """Get a public model with its description and statistics.

        Parameters
        ----------
        model_id : str
            Public model id.

        Returns
        -------
        PublicModelDetail
            Validation / test metrics, baselines, data split, and
            applicability domain (``model_card``).
        """
        data = self._http.request(
            "GET", ROUTES["public_model"].format(model_id=model_id)
        )
        return PublicModelDetail.model_validate(data)

    def retire(
        self,
        model_id: str,
        *,
        reason: str,
        idempotency_key: str | None = None,
    ) -> RetirePublicModelResult:
        """Retire a public model you published (administrators only).

        A retired model leaves :meth:`list` and name lookups; jobs, workflows,
        and clients that use its ``model_id`` keep working. It is not deleted.

        Parameters
        ----------
        model_id : str
            Public model id.
        reason : str
            Why it is retired (kept in the administrator audit log).
        idempotency_key : str or None, optional
            Idempotency key for safe retries (generated when omitted).

        Returns
        -------
        RetirePublicModelResult
            The retired model.
        """
        data = self._http.request(
            "POST",
            ROUTES["public_model_retire"].format(model_id=model_id),
            json={"reason": reason},
            idempotency_key=ensure_idempotency_key(idempotency_key),
        )
        return RetirePublicModelResult.model_validate(data)


class ModelsResource:
    """Synchronous saved model endpoints under ``/user-models``.

    Covers every model family (``mpnn``, ``qsar``, ``admet_custom``,
    ``protein_fitness``, ``reaction_mpnn``, ``thermo_hybrid``,
    ``thermo_mixture``). Inference selects a model by ``model_type`` and
    ``name``; scoring jobs take its ``model_id``.

    Parameters
    ----------
    http : HttpClient
        Shared HTTP transport.

    Attributes
    ----------
    public : PublicModelsResource
        Public model endpoints.
    """

    def __init__(self, http: HttpClient) -> None:
        """Attach the shared HTTP transport.

        Parameters
        ----------
        http : HttpClient
            Shared HTTP transport.
        """
        self._http = http
        self.public = PublicModelsResource(http)

    def list(
        self, *, model_type: str | None = None, include_failed: bool = False
    ) -> UserModelList:
        """List your saved models, oldest first, with your model quota.

        Parameters
        ----------
        model_type : str or None, optional
            Only models of this family (e.g. ``mpnn``).
        include_failed : bool, optional
            Also list your newest failed models (up to 100).

        Returns
        -------
        UserModelList
            Your models and quota.
        """
        data = self._http.request(
            "GET",
            ROUTES["user_models"],
            params=_type_params(
                model_type, include_failed="true" if include_failed else None
            ),
        )
        return UserModelList.model_validate(data)

    def get(self, model_id: str) -> SavedModelDetail:
        """Get one of your models with its training settings and history.

        Parameters
        ----------
        model_id : str
            Model id (``mdl-…``).

        Returns
        -------
        SavedModelDetail
            Settings, metrics, training curve, and training job.
        """
        data = self._http.request("GET", ROUTES["user_model"].format(model_id=model_id))
        return SavedModelDetail.model_validate(data)

    def update(
        self,
        model_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        tags: Sequence[str] | None = None,
    ) -> SavedModelDetail:
        """Rename, describe, or tag one of your models.

        Fields left as ``None`` keep their values. Inference selects models
        by name, so pass the new name as ``model_name`` after a rename; jobs
        and workflows that take ``model_id`` are unaffected.

        Parameters
        ----------
        model_id : str
            Model id.
        name : str or None, optional
            New name, unique among your models of this family.
        description : str or None, optional
            New description; ``""`` clears it.
        tags : sequence of str or None, optional
            Replacement tags; ``[]`` clears them.

        Returns
        -------
        SavedModelDetail
            The updated model.
        """
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if description is not None:
            body["description"] = description
        if tags is not None:
            body["tags"] = list(tags)
        data = self._http.request(
            "PATCH", ROUTES["user_model"].format(model_id=model_id), json=body
        )
        return SavedModelDetail.model_validate(data)

    def delete(self, model_id: str) -> MessageResponse:
        """Delete one of your models; its name and quota slot free at once.

        Parameters
        ----------
        model_id : str
            Model id.

        Returns
        -------
        MessageResponse
            Server confirmation message.
        """
        data = self._http.request(
            "DELETE", ROUTES["user_model"].format(model_id=model_id)
        )
        return MessageResponse.model_validate(data)

    def publish(
        self,
        model_id: str,
        *,
        public_name: str,
        description: str,
        attribution_confirmed: bool = False,
        dry_run: bool = True,
        retire_model_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> PublishModelResult:
        """Publish a copy of one of your ready models as a public model.

        Administrators only. Defaults to a dry run that checks everything and
        reports the copy's size without writing. The public copy is a
        snapshot with a new ``model_id``; your model stays private.

        Parameters
        ----------
        model_id : str
            Your model id.
        public_name : str
            Name in the public list.
        description : str
            Public description, with the attribution the training data's
            terms require (your private description and tags are never
            published).
        attribution_confirmed : bool, optional
            Confirm ``description`` carries the required attribution
            (required to publish for real).
        dry_run : bool, optional
            Check and preview only (default).
        retire_model_id : str or None, optional
            Your public model of the same type and name to replace in the
            same step.
        idempotency_key : str or None, optional
            Idempotency key for safe retries (generated when omitted).

        Returns
        -------
        PublishModelResult
            The new public model, or the preview.
        """
        body: dict[str, Any] = {
            "public_name": public_name,
            "description": description,
            "attribution_confirmed": attribution_confirmed,
            "dry_run": dry_run,
        }
        if retire_model_id is not None:
            body["retire_model_id"] = retire_model_id
        data = self._http.request(
            "POST",
            ROUTES["user_model_publish"].format(model_id=model_id),
            json=body,
            idempotency_key=ensure_idempotency_key(idempotency_key),
        )
        return PublishModelResult.model_validate(data)


class AsyncPublicModelsResource:
    """Asynchronous public model endpoints under ``client.models.public``.

    Public models are ready models anyone can predict with; inference
    selects one by ``model_type`` and ``name``.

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

    async def list(self, *, model_type: str | None = None) -> PublicModelList:
        """List the ready public models, by type and name.

        Parameters
        ----------
        model_type : str or None, optional
            Only models of this family (e.g. ``mpnn``, ``qsar``).

        Returns
        -------
        PublicModelList
            Public models.
        """
        data = await self._http.request(
            "GET", ROUTES["public_models"], params=_type_params(model_type)
        )
        return PublicModelList.model_validate(data)

    async def get(self, model_id: str) -> PublicModelDetail:
        """Get a public model with its description and statistics.

        Parameters
        ----------
        model_id : str
            Public model id.

        Returns
        -------
        PublicModelDetail
            Validation / test metrics, baselines, data split, and
            applicability domain (``model_card``).
        """
        data = await self._http.request(
            "GET", ROUTES["public_model"].format(model_id=model_id)
        )
        return PublicModelDetail.model_validate(data)

    async def retire(
        self,
        model_id: str,
        *,
        reason: str,
        idempotency_key: str | None = None,
    ) -> RetirePublicModelResult:
        """Retire a public model you published (administrators only).

        A retired model leaves :meth:`list` and name lookups; jobs, workflows,
        and clients that use its ``model_id`` keep working. It is not deleted.

        Parameters
        ----------
        model_id : str
            Public model id.
        reason : str
            Why it is retired (kept in the administrator audit log).
        idempotency_key : str or None, optional
            Idempotency key for safe retries (generated when omitted).

        Returns
        -------
        RetirePublicModelResult
            The retired model.
        """
        data = await self._http.request(
            "POST",
            ROUTES["public_model_retire"].format(model_id=model_id),
            json={"reason": reason},
            idempotency_key=ensure_idempotency_key(idempotency_key),
        )
        return RetirePublicModelResult.model_validate(data)


class AsyncModelsResource:
    """Asynchronous saved model endpoints under ``/user-models``.

    Covers every model family (``mpnn``, ``qsar``, ``admet_custom``,
    ``protein_fitness``, ``reaction_mpnn``, ``thermo_hybrid``,
    ``thermo_mixture``). Inference selects a model by ``model_type`` and
    ``name``; scoring jobs take its ``model_id``.

    Parameters
    ----------
    http : AsyncHttpClient
        Shared async HTTP transport.

    Attributes
    ----------
    public : AsyncPublicModelsResource
        Public model endpoints.
    """

    def __init__(self, http: AsyncHttpClient) -> None:
        """Attach the shared HTTP transport.

        Parameters
        ----------
        http : AsyncHttpClient
            Shared async HTTP transport.
        """
        self._http = http
        self.public = AsyncPublicModelsResource(http)

    async def list(
        self, *, model_type: str | None = None, include_failed: bool = False
    ) -> UserModelList:
        """List your saved models, oldest first, with your model quota.

        Parameters
        ----------
        model_type : str or None, optional
            Only models of this family (e.g. ``mpnn``).
        include_failed : bool, optional
            Also list your newest failed models (up to 100).

        Returns
        -------
        UserModelList
            Your models and quota.
        """
        data = await self._http.request(
            "GET",
            ROUTES["user_models"],
            params=_type_params(
                model_type, include_failed="true" if include_failed else None
            ),
        )
        return UserModelList.model_validate(data)

    async def get(self, model_id: str) -> SavedModelDetail:
        """Get one of your models with its training settings and history.

        Parameters
        ----------
        model_id : str
            Model id (``mdl-…``).

        Returns
        -------
        SavedModelDetail
            Settings, metrics, training curve, and training job.
        """
        data = await self._http.request(
            "GET", ROUTES["user_model"].format(model_id=model_id)
        )
        return SavedModelDetail.model_validate(data)

    async def update(
        self,
        model_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        tags: Sequence[str] | None = None,
    ) -> SavedModelDetail:
        """Rename, describe, or tag one of your models.

        Fields left as ``None`` keep their values. Inference selects models
        by name, so pass the new name as ``model_name`` after a rename; jobs
        and workflows that take ``model_id`` are unaffected.

        Parameters
        ----------
        model_id : str
            Model id.
        name : str or None, optional
            New name, unique among your models of this family.
        description : str or None, optional
            New description; ``""`` clears it.
        tags : sequence of str or None, optional
            Replacement tags; ``[]`` clears them.

        Returns
        -------
        SavedModelDetail
            The updated model.
        """
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if description is not None:
            body["description"] = description
        if tags is not None:
            body["tags"] = list(tags)
        data = await self._http.request(
            "PATCH", ROUTES["user_model"].format(model_id=model_id), json=body
        )
        return SavedModelDetail.model_validate(data)

    async def delete(self, model_id: str) -> MessageResponse:
        """Delete one of your models; its name and quota slot free at once.

        Parameters
        ----------
        model_id : str
            Model id.

        Returns
        -------
        MessageResponse
            Server confirmation message.
        """
        data = await self._http.request(
            "DELETE", ROUTES["user_model"].format(model_id=model_id)
        )
        return MessageResponse.model_validate(data)

    async def publish(
        self,
        model_id: str,
        *,
        public_name: str,
        description: str,
        attribution_confirmed: bool = False,
        dry_run: bool = True,
        retire_model_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> PublishModelResult:
        """Publish a copy of one of your ready models as a public model.

        Administrators only. Defaults to a dry run that checks everything and
        reports the copy's size without writing. The public copy is a
        snapshot with a new ``model_id``; your model stays private.

        Parameters
        ----------
        model_id : str
            Your model id.
        public_name : str
            Name in the public list.
        description : str
            Public description, with the attribution the training data's
            terms require (your private description and tags are never
            published).
        attribution_confirmed : bool, optional
            Confirm ``description`` carries the required attribution
            (required to publish for real).
        dry_run : bool, optional
            Check and preview only (default).
        retire_model_id : str or None, optional
            Your public model of the same type and name to replace in the
            same step.
        idempotency_key : str or None, optional
            Idempotency key for safe retries (generated when omitted).

        Returns
        -------
        PublishModelResult
            The new public model, or the preview.
        """
        body: dict[str, Any] = {
            "public_name": public_name,
            "description": description,
            "attribution_confirmed": attribution_confirmed,
            "dry_run": dry_run,
        }
        if retire_model_id is not None:
            body["retire_model_id"] = retire_model_id
        data = await self._http.request(
            "POST",
            ROUTES["user_model_publish"].format(model_id=model_id),
            json=body,
            idempotency_key=ensure_idempotency_key(idempotency_key),
        )
        return PublishModelResult.model_validate(data)
