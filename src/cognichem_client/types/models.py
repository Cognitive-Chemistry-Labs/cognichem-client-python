"""Models for saved user and public models under ``/user-models`` and
``/public-models``."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SavedModelRef(BaseModel):
    """A saved model, as listed.

    Inference selects a model by ``model_type`` and ``name``; scoring jobs
    (``model-score``, Thompson Sampling) take its ``model_id``.

    Attributes
    ----------
    model_id : str
        Model id (``mdl-…``).
    model_type : str
        Model family (e.g. ``mpnn``, ``qsar``); pass as ``model_type`` to
        :meth:`InferenceResource.submit`.
    name : str
        Display name; pass as ``model_name`` to inference.
    status : str
        ``training``, ``ready``, or ``failed``; only ready models predict.
    visibility : str
        ``private`` (yours) or ``public``.
    task : str or None
        ``regression``, ``binary``, or ``multiclass``, when recorded.
    unit : str or None
        Unit of the predicted value, when declared.
    target_names : list of str or None
        The model's targets, primary first.
    classes_by_target : list or None
        Class labels per target of a multiclass model.
    created_at : str or None
        When training started (your models only).
    """

    # ``model_id`` / ``model_type`` are API field names; older pydantic 2.x
    # warns about the ``model_`` prefix without this.
    model_config = ConfigDict(protected_namespaces=())

    model_id: str
    model_type: str
    name: str
    status: str
    visibility: str
    task: str | None = None
    unit: str | None = None
    target_names: list[str] | None = None
    classes_by_target: list[list[str | int]] | None = None
    created_at: str | None = None


class ModelQuota(BaseModel):
    """Saved-model count against the plan's cap.

    Attributes
    ----------
    used : int
        Models that count (training or ready; failed never count).
    limit : int
        The tier's cap; training past it fails before it starts.
    tier : int
        Subscription tier.
    """

    used: int
    limit: int
    tier: int


class UserModelSummary(SavedModelRef):
    """One of your saved models, as listed by :meth:`ModelsResource.list`.

    Attributes
    ----------
    description : str or None
        Your description.
    tags : list of str
        Your tags.
    fold_metrics : dict
        Validation, cross-validation, and test metrics (e.g. ``test/r2``).
    ready_at : str or None
        When training finished.
    failure_reason : str or None
        Why a failed model has no bundle.
    public_model_id : str or None
        The public copy of this model, when it was published.
    published_at : str or None
        When that copy was published.
    """

    description: str | None = None
    tags: list[str] = Field(default_factory=list)
    fold_metrics: dict[str, Any] = Field(default_factory=dict)
    ready_at: str | None = None
    failure_reason: str | None = None
    public_model_id: str | None = None
    published_at: str | None = None


class UserModelList(BaseModel):
    """Your saved models, oldest first, with your model quota.

    Attributes
    ----------
    models : list of UserModelSummary
        Your models.
    quota : ModelQuota or None
        Model count and cap; ``None`` if it could not be read.
    """

    models: list[UserModelSummary] = Field(default_factory=list)
    quota: ModelQuota | None = None


class TrainingJobSummary(BaseModel):
    """The job that trained a model, while it exists.

    Attributes
    ----------
    process_id : str
        Job id for :meth:`JobsResource.status`.
    job_name, status, status_message : str or None
        Job label, status, and last message.
    started_at, finished_at : str or None
        ISO-8601 timestamps.
    runtime_seconds : float or None
        Billed runtime.
    """

    process_id: str
    job_name: str | None = None
    status: str | None = None
    status_message: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    runtime_seconds: float | None = None


class SavedModelDetail(UserModelSummary):
    """One of your saved models with its training settings and history.

    Attributes
    ----------
    state : str
        ``running``, ``finished``, or ``failed``.
    config : dict
        Training settings (``unit`` and the family's parameters).
    metrics_summary : dict
        Validation and test metrics; keys depend on the model family.
    history : list of dict
        Per-epoch training curve (downsampled); empty for some families.
    framework_versions : dict
        Library versions the model was trained with.
    size_bytes : int
        Stored bundle size (0 until ready).
    job_id : str or None
        Training job ``process_id``; ``None`` once that job is deleted.
    training_job : TrainingJobSummary or None
        The training job, while it exists.
    edited_at, failed_at : str or None
        Last edit and failure times.
    failure_message : str or None
        The training job's message when the model failed.
    """

    state: str
    config: dict[str, Any] = Field(default_factory=dict)
    metrics_summary: dict[str, Any] = Field(default_factory=dict)
    history: list[dict[str, Any]] = Field(default_factory=list)
    framework_versions: dict[str, Any] = Field(default_factory=dict)
    size_bytes: int = 0
    job_id: str | None = None
    training_job: TrainingJobSummary | None = None
    edited_at: str | None = None
    failed_at: str | None = None
    failure_message: str | None = None


class PublicModelList(BaseModel):
    """Ready public models anyone can predict with.

    Attributes
    ----------
    models : list of SavedModelRef
        Public models by type and name.
    """

    models: list[SavedModelRef] = Field(default_factory=list)


class PublicModelDetail(SavedModelRef):
    """A public model with the statistics that show how well it predicts.

    Attributes
    ----------
    description : str or None
        What the model predicts, and the training data's source and licence.
    fold_metrics : dict
        Validation, cross-validation, and test metrics.
    model_card : dict or None
        Public model-card sections (endpoint, algorithm, data, validation,
        baselines, split, applicability domain); ``None`` for older models.
    published_at : str or None
        When this public copy was published.
    """

    description: str | None = None
    fold_metrics: dict[str, Any] = Field(default_factory=dict)
    model_card: dict[str, Any] | None = None
    published_at: str | None = None


class PublishModelResult(BaseModel):
    """Outcome of publishing one of your models as a public model.

    Attributes
    ----------
    dry_run : bool
        Whether this was only a preview.
    source_model_id : str
        Your model.
    public_model_id : str or None
        The new public model; ``None`` in a dry run.
    public_name : str
        The public name.
    model_type : str
        The family, which the public copy keeps.
    size_bytes : int
        Size of the public copy.
    retired_model_id : str or None
        The public model this one replaced, if any.
    """

    model_config = ConfigDict(protected_namespaces=())

    dry_run: bool
    source_model_id: str
    public_model_id: str | None = None
    public_name: str
    model_type: str
    size_bytes: int
    retired_model_id: str | None = None


class RetirePublicModelResult(BaseModel):
    """A retired public model.

    Attributes
    ----------
    model_id : str
        The public model.
    model_type, name : str
        Its family and name.
    retired_at : str
        When it was retired.
    """

    model_config = ConfigDict(protected_namespaces=())

    model_id: str
    model_type: str
    name: str
    retired_at: str
