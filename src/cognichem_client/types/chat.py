"""Models for CogniChem Assistant chat (``/chat``; JWT only)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ChatSession(BaseModel):
    """One Assistant thread.

    Attributes
    ----------
    id : str
        Session identifier.
    title : str or None
        Thread title.
    created_at, updated_at : str
        ISO-8601 timestamps.
    allow_structure_search : bool
        Whether the Assistant may send SMILES to external databases for
        similarity / substructure search in this thread.
    auto_summarize : bool
        Whether each finished plan card in the thread is summarized once,
        automatically.
    auto_summarize_since : str or None
        When ``auto_summarize`` was last switched on.
    """

    id: str
    title: str | None = None
    created_at: str
    updated_at: str
    allow_structure_search: bool = False
    auto_summarize: bool = False
    auto_summarize_since: str | None = None


class ChatSessionList(BaseModel):
    """The caller's Assistant threads.

    Attributes
    ----------
    items : list of ChatSession
        Threads.
    """

    items: list[ChatSession] = Field(default_factory=list)


class ChatMessage(BaseModel):
    """One persisted chat message.

    Attributes
    ----------
    id : str
        Message identifier.
    session_id : str
        Owning thread.
    turn_id : str or None
        Turn (wallet hold) the message belongs to.
    role : str
        ``user``, ``assistant``, ``tool``, or ``system``.
    content : str or None
        Message text.
    model_id : str or None
        Catalog model id.
    prompt_tokens, completion_tokens, cached_tokens, embedding_tokens : int or None
        Metered token counts.
    billed_usd : float or None
        USD debited for the turn.
    reasoning_effort : str or None
        Level the assistant turn was billed at.
    citations, tool_calls : list of dict or None
        Citation chips and tool call records.
    artifact_ids, job_ids, workflow_run_ids : list of str or None
        Linked resources.
    created_at : str
        ISO-8601 timestamp.
    compute_usage : dict or None
        Hosted utility / prediction calls the turn made (``inference``,
        ``utils``, ``calls``).
    structures : list or None
        Structure views the Assistant attached to the reply.
    """

    id: str
    session_id: str
    turn_id: str | None = None
    role: str
    content: str | None = None
    model_id: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cached_tokens: int | None = None
    embedding_tokens: int | None = None
    billed_usd: float | None = None
    reasoning_effort: str | None = None
    citations: list[dict[str, Any]] | None = None
    tool_calls: list[dict[str, Any]] | None = None
    artifact_ids: list[str] | None = None
    job_ids: list[str] | None = None
    workflow_run_ids: list[str] | None = None
    created_at: str
    compute_usage: dict[str, Any] | None = None
    structures: list[Any] | None = None


class ChatMessageList(BaseModel):
    """History for one thread.

    Attributes
    ----------
    items : list of ChatMessage
        Messages, oldest first.
    """

    items: list[ChatMessage] = Field(default_factory=list)


class ChatEstimate(BaseModel):
    """Server quote for one Assistant turn's wallet hold.

    Attributes
    ----------
    model_id : str
        Catalog model id.
    reasoning_effort : str
        Reasoning level priced.
    tier : int
        Caller subscription tier.
    prompt_tokens : int
        Estimated prompt tokens (message plus history window).
    max_completion_tokens : int
        Completion token ceiling.
    hold_usd : float
        USD the turn would hold.
    cached_prompt_tokens : int
        Part of ``prompt_tokens`` priced at the cache rate.
    """

    model_id: str
    reasoning_effort: str
    tier: int
    prompt_tokens: int
    max_completion_tokens: int
    hold_usd: float
    cached_prompt_tokens: int = 0


class ChatSpendCap(BaseModel):
    """Assistant spend and spend cap of one thread (USD).

    Attributes
    ----------
    spent_usd : float
        Debited turns in this thread.
    held_usd : float
        Holds of turns still in flight.
    cap_usd : float
        Current thread spend cap.
    step_usd : float
        How much one Continue raises the cap.
    raised : bool
        Continue only: whether this request raised the cap.
    choices_usd : list of float
        Caps the user may set for the thread now, ascending.
    compute_charged_usd : float or None
        Compute billed for the thread's jobs and runs (``GET`` only; not
        counted against ``cap_usd``).
    compute_reserved_usd : float or None
        Compute still held for the thread's runs in flight (``GET`` only).
    """

    spent_usd: float
    held_usd: float
    cap_usd: float
    step_usd: float
    raised: bool = False
    choices_usd: list[float] = Field(default_factory=list)
    compute_charged_usd: float | None = None
    compute_reserved_usd: float | None = None


class ChatCitation(BaseModel):
    """Citation chip on a proposal.

    Attributes
    ----------
    title : str or None
        Link title.
    url : str
        Public URL.
    kind : str or None
        ``machine_read`` or ``chembl_licence`` for notices about the plan's
        inputs; ``None`` for an ordinary source.
    """

    title: str | None = None
    url: str
    kind: str | None = None


class ChatRunProposal(BaseModel):
    """Assistant run proposal (plan card) awaiting the user's decision.

    Attributes
    ----------
    id : str
        Proposal identifier.
    session_id : str
        Owning thread.
    turn_id, message_id : str or None
        Turn and message that proposed it.
    kind : str
        ``job`` or ``workflow``.
    status : str
        ``pending``, ``approving``, ``submitted``, ``rejected``, ``expired``,
        or ``failed``.
    summary, display_name : str or None
        Plan text.
    job_type, resource : str or None
        Catalog job type and resource for job proposals.
    estimate_usd : float
        Server estimate; pass it back as ``accepted_estimate_usd`` to approve.
    estimate_breakdown : dict or None
        Per-step estimate for workflows.
    tier : int or None
        Tier the estimate used.
    accepted_estimate_usd, max_run_cost_usd : float or None
        Values recorded at approval.
    citations : list of ChatCitation
        Supporting links.
    failure_code, last_failure_code : str or None
        Failure details.
    job_id, workflow_run_id : str or None
        Enqueued run once submitted.
    expires_at, created_at : str
        ISO-8601 timestamps.
    payload_preview, params_preview, spec_outline : dict or None
        Previews of what would run.
    workflow_spec : dict or None
        Frozen WorkflowSpec (``include_spec=True`` only).
    decided_at : str or None
        When the proposal was approved or dismissed.
    payload, workflow_params : dict or None
        Frozen job payload / workflow launch params (``include_payload``).
    evidence : list of dict
        Measured-accuracy records the plan relied on.
    feedback : dict or None
        The owner's rating or dismissal reason, if given.
    revised_from : dict or None
        Set on a card made with Refresh or Edit on an earlier card.
    typical : dict or None
        Typical cost range from past runs, when recorded.
    structures : list or None
        Structure views attached to the card.
    machine_read_inputs, chembl_inputs, assistant_edit_inputs : bool
        Notices about the plan's inputs (read from an image, ChEMBL data
        under CC BY-SA 3.0, or edited by the Assistant and not confirmed).
    auto_summary_claimed : bool
        Whether the card's one automatic summary has been claimed.
    """

    id: str
    session_id: str
    turn_id: str | None = None
    message_id: str | None = None
    kind: str
    status: str
    summary: str | None = None
    display_name: str | None = None
    job_type: str | None = None
    resource: str | None = None
    estimate_usd: float
    estimate_breakdown: dict[str, Any] | None = None
    tier: int | None = None
    accepted_estimate_usd: float | None = None
    max_run_cost_usd: float | None = None
    citations: list[ChatCitation] = Field(default_factory=list)
    failure_code: str | None = None
    last_failure_code: str | None = None
    job_id: str | None = None
    workflow_run_id: str | None = None
    expires_at: str
    created_at: str
    payload_preview: dict[str, Any] | None = None
    params_preview: dict[str, Any] | None = None
    spec_outline: dict[str, Any] | None = None
    workflow_spec: dict[str, Any] | None = None
    decided_at: str | None = None
    payload: dict[str, Any] | None = None
    workflow_params: dict[str, Any] | None = None
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    feedback: dict[str, Any] | None = None
    revised_from: dict[str, Any] | None = None
    typical: dict[str, Any] | None = None
    structures: list[Any] | None = None
    machine_read_inputs: bool = False
    chembl_inputs: bool = False
    assistant_edit_inputs: bool = False
    auto_summary_claimed: bool = False


class ChatRunProposalList(BaseModel):
    """Proposals for one thread.

    Attributes
    ----------
    items : list of ChatRunProposal
        Plan cards.
    """

    items: list[ChatRunProposal] = Field(default_factory=list)


class ChatTurnResult(BaseModel):
    """Collected outcome of one streamed Assistant turn.

    Attributes
    ----------
    turn_id : str or None
        Turn identifier (from the ``hold`` event).
    content : str
        Concatenated ``token`` deltas.
    hold_usd : float or None
        Wallet hold opened for the turn.
    billed_usd : float or None
        USD debited (from the ``done`` event).
    reasoning_effort : str or None
        Level the turn ran at.
    status : str or None
        ``done`` status when the turn was stopped or settled early.
    tool_calls : list of dict
        ``tool_call`` events (``name``, ``id``).
    citations : list of dict
        Citation events and ``done`` citations.
    proposals : list of dict
        ``proposal`` events (plan cards to approve or reject).
    done : dict or None
        Raw ``done`` payload (spend fields included).
    error : str or None
        Detail from an ``error`` event, if any.
    """

    turn_id: str | None = None
    content: str = ""
    hold_usd: float | None = None
    billed_usd: float | None = None
    reasoning_effort: str | None = None
    status: str | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    proposals: list[dict[str, Any]] = Field(default_factory=list)
    done: dict[str, Any] | None = None
    error: str | None = None


class ChatBranch(BaseModel):
    """A thread forked from this one.

    Attributes
    ----------
    id : str
        Thread id.
    title : str or None
        Thread title.
    created_at : str
        When the fork was made.
    forked_at : str or None
        Time of the reply it was forked at.
    """

    id: str
    title: str | None = None
    created_at: str
    forked_at: str | None = None


class ChatForkParent(BaseModel):
    """The thread this one was forked from.

    Attributes
    ----------
    id : str
        Thread id.
    title : str or None
        Thread title.
    """

    id: str
    title: str | None = None


class ChatSessionLineage(BaseModel):
    """Where a thread was forked from, and the threads forked from it.

    Attributes
    ----------
    forked_from : ChatForkParent or None
        Parent thread; ``None`` for an ordinary thread or once the parent is
        deleted.
    forked_at : str or None
        Time of the reply this thread was forked at.
    branches : list of ChatBranch
        Threads forked from this one, oldest first.
    """

    forked_from: ChatForkParent | None = None
    forked_at: str | None = None
    branches: list[ChatBranch] = Field(default_factory=list)


class ChatBriefItem(BaseModel):
    """One line of a Campaign Brief.

    Attributes
    ----------
    id : str
        Line id (send it back to keep the line on save).
    text : str
        The line.
    source : str
        Who wrote it (e.g. ``user`` or ``assistant``).
    at : str or None
        When it was written.
    """

    id: str
    text: str
    source: str
    at: str | None = None


class ChatBriefSuggestion(BaseModel):
    """A line the Assistant suggested, waiting on the user.

    Attributes
    ----------
    id : str
        Suggestion id for accept / dismiss.
    section : str
        Brief section it would join (``objective``, ``targets``, …).
    text : str
        The suggested line.
    reason : str or None
        Why the Assistant suggested it.
    turn_id : str or None
        Turn that made the suggestion.
    at : str or None
        When it was suggested.
    """

    id: str
    section: str
    text: str
    reason: str | None = None
    turn_id: str | None = None
    at: str | None = None


class ChatBrief(BaseModel):
    """A thread's Campaign Brief.

    Attributes
    ----------
    version : int
        Changes whenever the content does; send it back on save (0 for a
        brief never saved).
    objective, budget : ChatBriefItem or None
        Single-line sections.
    targets, cutoffs, decisions : list of ChatBriefItem
        Multi-line sections (``decisions`` oldest first).
    suggestions : list of ChatBriefSuggestion
        Assistant suggestions waiting on the user.
    note_chars, max_note_chars : int
        Length of the Assistant's note for the brief, and its cap.
    """

    version: int
    objective: ChatBriefItem | None = None
    budget: ChatBriefItem | None = None
    targets: list[ChatBriefItem] = Field(default_factory=list)
    cutoffs: list[ChatBriefItem] = Field(default_factory=list)
    decisions: list[ChatBriefItem] = Field(default_factory=list)
    suggestions: list[ChatBriefSuggestion] = Field(default_factory=list)
    note_chars: int
    max_note_chars: int


class ChatLedgerCandidate(BaseModel):
    """One molecule in a thread's candidate ledger.

    Attributes
    ----------
    id : str
        Candidate id.
    smiles : str
        Canonical SMILES.
    cycle : int
        Design cycle.
    status : str
        ``proposed``, ``tested``, ``advancing``, or ``rejected``.
    metrics : dict
        Scores from finished runs, by metric key.
    runs : int
        How many runs gave it scores.
    note : str or None
        Free-text note.
    edited_by : str
        Who last changed it (``system``, ``assistant``, or ``user``).
    updated_at : str
        Last change.
    """

    id: str
    smiles: str
    cycle: int
    status: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    runs: int
    note: str | None = None
    edited_by: str
    updated_at: str


class ChatLedger(BaseModel):
    """A page of a thread's candidate ledger.

    Attributes
    ----------
    items : list of ChatLedgerCandidate
        Candidates on this page.
    total : int
        Candidates matching the filters.
    ledger_total : int
        Candidates in the whole ledger.
    counts : dict
        Candidates by status, whole ledger.
    cycles : list of int
        Cycles present in the ledger.
    directions : dict
        Which way is better for each score with a known direction.
    limit, offset : int
        Page window.
    """

    items: list[ChatLedgerCandidate] = Field(default_factory=list)
    total: int
    ledger_total: int
    counts: dict[str, Any] = Field(default_factory=dict)
    cycles: list[int] = Field(default_factory=list)
    directions: dict[str, Any] = Field(default_factory=dict)
    limit: int
    offset: int


class ChatLedgerSyncResult(BaseModel):
    """Outcome of reading a thread's finished runs into its ledger.

    Attributes
    ----------
    runs : int
        Finished runs read this call.
    added, updated : int
        Candidates added and updated.
    remaining : int
        Finished runs still to read; call again.
    failed : int
        Runs whose result could not be read now (retried next call).
    skipped : int
        Molecules left out because the ledger is full.
    unreadable : int
        Records with no structure RDKit can read.
    """

    runs: int
    added: int
    updated: int
    remaining: int
    failed: int
    skipped: int
    unreadable: int
