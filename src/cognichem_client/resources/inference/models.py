"""Inference model metadata resource clients (deprecated MPNN namespace).

``client.inference.models.mpnn`` predates the model-type-generic routes. Its
methods now call ``/user-models`` and ``/public-models`` (the MPNN-only
aliases they used to call stop working after 15 Jan 2027) and return the same
dict shapes as before. New code should use :class:`ModelsResource`
(``client.models``).
"""

from __future__ import annotations

import warnings
from typing import Any

from cognichem_client._http import AsyncHttpClient, HttpClient
from cognichem_client.errors import NotFoundError
from cognichem_client.resources.models import AsyncModelsResource, ModelsResource
from cognichem_client.types import (
    MessageResponse,
    SavedModelDetail,
    SavedModelRef,
    UserModelList,
)

_MPNN = "mpnn"
_DEPRECATED = (
    "client.inference.models.mpnn is deprecated; use client.models.list("
    "model_type='mpnn'), client.models.get / delete(model_id) and "
    "client.models.public.list(model_type='mpnn')."
)
# Keys of the legacy ``model_info`` that are not part of its ``summary``.
_INFO_KEYS = ("featurize_time", "total_time", "invalid_molecules", "model_card")


def _warn() -> None:
    """Emit the namespace's :class:`DeprecationWarning` at the caller."""
    warnings.warn(_DEPRECATED, DeprecationWarning, stacklevel=3)


def _listing(models: list[SavedModelRef], *, sort: bool = False) -> dict[str, Any]:
    """Build the legacy list payload (``model_names`` plus ``models``).

    Parameters
    ----------
    models : list of SavedModelRef
        Models to list.
    sort : bool, optional
        Sort and de-duplicate names (as the public list did).

    Returns
    -------
    dict
        ``{"model_names": [...], "models": [...]}``.
    """
    names = [m.name for m in models]
    return {
        "model_names": sorted(set(names)) if sort else names,
        "models": [m.model_dump() for m in models],
    }


def _find(listing: UserModelList, model_name: str) -> SavedModelRef:
    """Return the caller's MPNN model named ``model_name``.

    Parameters
    ----------
    listing : UserModelList
        The caller's MPNN models.
    model_name : str
        Model name.

    Returns
    -------
    SavedModelRef
        The matching model.

    Raises
    ------
    NotFoundError
        If no model has that name.
    """
    for model in listing.models:
        if model.name == model_name:
            return model
    message = f"Model {model_name} not found"
    raise NotFoundError(message, status=404, detail=message, code="not-found")


def _model_info(detail: SavedModelDetail) -> dict[str, Any]:
    """Rebuild the legacy ``model_info`` dict from a saved model.

    Parameters
    ----------
    detail : SavedModelDetail
        The model, from ``GET /user-models/{model_id}``.

    Returns
    -------
    dict
        ``name``, ``description``, ``id``, ``state``, ``created_at``,
        ``config``, ``history``, ``tags``, ``featurize_time``, ``total_time``,
        ``summary``, ``invalid_molecules`` and ``model_card``.
    """
    metrics = detail.metrics_summary
    return {
        "name": detail.name,
        "description": detail.description,
        "id": detail.model_id,
        "state": detail.state,
        "created_at": detail.created_at,
        "config": detail.config,
        "history": detail.history,
        "tags": detail.tags,
        "featurize_time": metrics.get("featurize_time"),
        "total_time": metrics.get("total_time"),
        "summary": {k: v for k, v in metrics.items() if k not in _INFO_KEYS},
        "invalid_molecules": metrics.get("invalid_molecules", []),
        "model_card": metrics.get("model_card"),
    }


class MpnnModelsResource:
    """Deprecated MPNN model metadata under ``client.inference.models.mpnn``.

    Each call emits a :class:`DeprecationWarning`; use ``client.models``.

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
        self._models = ModelsResource(http)

    def public(self) -> dict[str, Any]:
        """List publicly available MPNN models.

        .. deprecated:: 1.2.0
           Use ``client.models.public.list(model_type="mpnn")``.

        Returns
        -------
        dict
            ``model_names`` (sorted) and ``models`` (with ``model_id``).
        """
        _warn()
        listing = self._models.public.list(model_type=_MPNN)
        return _listing(listing.models, sort=True)

    def user(self, model_name: str | None = None) -> dict[str, Any]:
        """List the caller's MPNN models, or fetch one by name.

        .. deprecated:: 1.2.0
           Use ``client.models.list(model_type="mpnn")`` and
           ``client.models.get(model_id)``.

        Parameters
        ----------
        model_name : str or None, optional
            When provided, fetch this model's details.

        Returns
        -------
        dict
            ``model_names`` and ``models``; or ``model_info`` for one model.

        Raises
        ------
        NotFoundError
            If ``model_name`` names no model of yours.
        """
        _warn()
        listing = self._models.list(model_type=_MPNN)
        if not model_name:
            return _listing(list(listing.models))
        detail = self._models.get(_find(listing, model_name).model_id)
        return {"model_info": _model_info(detail)}

    def delete(self, model_name: str) -> MessageResponse:
        """Delete a named MPNN user model.

        .. deprecated:: 1.2.0
           Use ``client.models.delete(model_id)``.

        Parameters
        ----------
        model_name : str
            User model name to delete.

        Returns
        -------
        MessageResponse
            Server confirmation message.

        Raises
        ------
        NotFoundError
            If ``model_name`` names no model of yours.
        """
        _warn()
        listing = self._models.list(model_type=_MPNN)
        return self._models.delete(_find(listing, model_name).model_id)


class InferenceModels:
    """Namespace for sync inference model-metadata resources.

    Parameters
    ----------
    http : HttpClient
        Shared HTTP transport.

    Attributes
    ----------
    mpnn : MpnnModelsResource
        Deprecated MPNN model metadata; use ``client.models``.
    """

    def __init__(self, http: HttpClient) -> None:
        """Build nested model-metadata resource clients.

        Parameters
        ----------
        http : HttpClient
            Shared HTTP transport.
        """
        self.mpnn = MpnnModelsResource(http)


class AsyncMpnnModelsResource:
    """Deprecated MPNN model metadata under ``client.inference.models.mpnn``.

    Each call emits a :class:`DeprecationWarning`; use ``client.models``.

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
        self._models = AsyncModelsResource(http)

    async def public(self) -> dict[str, Any]:
        """List publicly available MPNN models.

        .. deprecated:: 1.2.0
           Use ``client.models.public.list(model_type="mpnn")``.

        Returns
        -------
        dict
            ``model_names`` (sorted) and ``models`` (with ``model_id``).
        """
        _warn()
        listing = await self._models.public.list(model_type=_MPNN)
        return _listing(listing.models, sort=True)

    async def user(self, model_name: str | None = None) -> dict[str, Any]:
        """List the caller's MPNN models, or fetch one by name.

        .. deprecated:: 1.2.0
           Use ``client.models.list(model_type="mpnn")`` and
           ``client.models.get(model_id)``.

        Parameters
        ----------
        model_name : str or None, optional
            When provided, fetch this model's details.

        Returns
        -------
        dict
            ``model_names`` and ``models``; or ``model_info`` for one model.

        Raises
        ------
        NotFoundError
            If ``model_name`` names no model of yours.
        """
        _warn()
        listing = await self._models.list(model_type=_MPNN)
        if not model_name:
            return _listing(list(listing.models))
        detail = await self._models.get(_find(listing, model_name).model_id)
        return {"model_info": _model_info(detail)}

    async def delete(self, model_name: str) -> MessageResponse:
        """Delete a named MPNN user model.

        .. deprecated:: 1.2.0
           Use ``client.models.delete(model_id)``.

        Parameters
        ----------
        model_name : str
            User model name to delete.

        Returns
        -------
        MessageResponse
            Server confirmation message.

        Raises
        ------
        NotFoundError
            If ``model_name`` names no model of yours.
        """
        _warn()
        listing = await self._models.list(model_type=_MPNN)
        return await self._models.delete(_find(listing, model_name).model_id)


class AsyncInferenceModels:
    """Namespace for async inference model-metadata resources.

    Parameters
    ----------
    http : AsyncHttpClient
        Shared async HTTP transport.

    Attributes
    ----------
    mpnn : AsyncMpnnModelsResource
        Deprecated MPNN model metadata; use ``client.models``.
    """

    def __init__(self, http: AsyncHttpClient) -> None:
        """Build nested model-metadata resource clients.

        Parameters
        ----------
        http : AsyncHttpClient
            Shared async HTTP transport.
        """
        self.mpnn = AsyncMpnnModelsResource(http)
