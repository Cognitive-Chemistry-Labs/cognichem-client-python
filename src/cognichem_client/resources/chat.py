"""CogniChem Assistant chat resource clients under ``/chat`` (JWT only)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from typing import Any, Literal

from cognichem_client._http import AsyncHttpClient, HttpClient, ensure_idempotency_key
from cognichem_client.constants import (
    DEFAULT_ASSISTANT_MODEL_ID,
    ROUTES,
    ReasoningEffort,
)
from cognichem_client.errors import CogniChemError
from cognichem_client.types import (
    ChatBrief,
    ChatEstimate,
    ChatLedger,
    ChatLedgerCandidate,
    ChatLedgerSyncResult,
    ChatMessageList,
    ChatRunProposal,
    ChatRunProposalList,
    ChatSession,
    ChatSessionLineage,
    ChatSessionList,
    ChatSpendCap,
    ChatTurnResult,
    ServerSentEvent,
)

LedgerStatus = Literal["proposed", "tested", "advancing", "rejected"]
LedgerOrder = Literal["best", "worst", "asc", "desc"]
ProposalRating = Literal["useful", "not_useful"]
RejectReason = Literal[
    "wrong_tool", "wrong_inputs", "too_expensive", "not_now", "other"
]
BriefLine = str | Mapping[str, Any]

# Turns end within the server's 180 s deadline, but tool rounds can leave
# the stream quiet for a while; allow longer than the default read timeout.
_TURN_READ_TIMEOUT = 240.0


def _turn_body(
    message: str,
    reasoning_effort: ReasoningEffort | None,
    artifact_ids: Sequence[str],
    model_id: str,
    *,
    regenerate: bool = False,
) -> dict[str, Any]:
    """Build a turn / estimate body.

    Parameters
    ----------
    message : str
        User message.
    reasoning_effort : str or None
        Reasoning level.
    artifact_ids : sequence of str
        Attached artifacts.
    model_id : str
        Catalog model id.
    regenerate : bool, optional
        Answer the thread's last user message again.

    Returns
    -------
    dict
        JSON body.
    """
    body: dict[str, Any] = {
        "message": message,
        "model_id": model_id,
        "artifact_ids": list(artifact_ids),
    }
    if reasoning_effort is not None:
        body["reasoning_effort"] = reasoning_effort
    if regenerate:
        body["regenerate"] = True
    return body


class _TurnCollector:
    """Fold turn events into a :class:`ChatTurnResult`."""

    def __init__(self) -> None:
        """Start an empty result."""
        self._result = ChatTurnResult()
        self._parts: list[str] = []

    def add(self, event: ServerSentEvent) -> None:
        """Apply one event.

        Parameters
        ----------
        event : ServerSentEvent
            Turn event.
        """
        data = event.data if isinstance(event.data, dict) else {}
        result = self._result
        if event.event == "hold":
            result.turn_id = data.get("turn_id")
            result.hold_usd = data.get("hold_usd")
            result.reasoning_effort = data.get("reasoning_effort")
        elif event.event == "token":
            self._parts.append(str(data.get("delta") or ""))
        elif event.event == "tool_call":
            result.tool_calls.append(data)
        elif event.event == "citation":
            result.citations.append(data)
        elif event.event == "proposal":
            result.proposals.append(data)
        elif event.event == "done":
            result.done = data
            result.turn_id = data.get("turn_id") or result.turn_id
            result.billed_usd = data.get("billed_usd")
            result.status = data.get("status")
            if isinstance(data.get("citations"), list):
                result.citations = list(data["citations"])
        elif event.event == "error":
            result.error = str(data.get("detail") or event.data)

    def finish(self) -> ChatTurnResult:
        """Return the collected result.

        Returns
        -------
        ChatTurnResult
            Collected turn.

        Raises
        ------
        CogniChemError
            If the stream carried an ``error`` event.
        """
        self._result.content = "".join(self._parts)
        if self._result.error is not None:
            raise CogniChemError(
                self._result.error,
                detail=self._result.error,
                code="assistant-turn-error",
                body=self._result.model_dump(),
            )
        return self._result


class ChatSessionsResource:
    """Synchronous Assistant thread endpoints under ``/chat/sessions``.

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

    def list(self) -> ChatSessionList:
        """List the caller's Assistant threads.

        Returns
        -------
        ChatSessionList
            Threads.
        """
        data = self._http.request("GET", ROUTES["chat_sessions"], prefer_bearer=True)
        return ChatSessionList.model_validate(data)

    def create(self, title: str | None = None) -> ChatSession:
        """Create an Assistant thread.

        Parameters
        ----------
        title : str or None, optional
            Thread title (up to 200 characters).

        Returns
        -------
        ChatSession
            The new thread.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_sessions"],
            json={"title": title},
            prefer_bearer=True,
        )
        return ChatSession.model_validate(data)

    def get(self, session_id: str) -> ChatSession:
        """Fetch one Assistant thread.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatSession
            The thread.
        """
        data = self._http.request(
            "GET",
            ROUTES["chat_session"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatSession.model_validate(data)

    def update(
        self,
        session_id: str,
        *,
        title: str | None = None,
        allow_structure_search: bool | None = None,
        auto_summarize: bool | None = None,
    ) -> ChatSession:
        """Rename a thread or change its structure-search / summary settings.

        Parameters
        ----------
        session_id : str
            Session identifier.
        title : str or None, optional
            New title.
        allow_structure_search : bool or None, optional
            Let the Assistant send SMILES to external databases for
            similarity / substructure search in this thread.
        auto_summarize : bool or None, optional
            Summarize each finished plan card in the thread once,
            automatically.

        Returns
        -------
        ChatSession
            The updated thread.

        Raises
        ------
        ValueError
            If no field is given.
        """
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        if allow_structure_search is not None:
            body["allow_structure_search"] = allow_structure_search
        if auto_summarize is not None:
            body["auto_summarize"] = auto_summarize
        if not body:
            raise ValueError(
                "Provide title, allow_structure_search and/or auto_summarize"
            )
        data = self._http.request(
            "PATCH",
            ROUTES["chat_session"].format(session_id=session_id),
            json=body,
            prefer_bearer=True,
        )
        return ChatSession.model_validate(data)

    def delete(self, session_id: str) -> None:
        """Delete a thread with its messages.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        None
            The API answers 204 No Content.
        """
        self._http.request(
            "DELETE",
            ROUTES["chat_session"].format(session_id=session_id),
            prefer_bearer=True,
        )

    def messages(self, session_id: str) -> ChatMessageList:
        """Return a thread's message history.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatMessageList
            Messages, oldest first.
        """
        data = self._http.request(
            "GET",
            ROUTES["chat_messages"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatMessageList.model_validate(data)

    def fork(
        self,
        session_id: str,
        message_id: str,
        *,
        title: str | None = None,
        idempotency_key: str | None = None,
    ) -> ChatSession:
        """Start a new thread from one of this thread's Assistant replies.

        The new thread gets the conversation up to and including that reply,
        the plan cards approved in it, and the Campaign Brief.

        Parameters
        ----------
        session_id : str
            Session identifier.
        message_id : str
            The Assistant reply to fork at.
        title : str or None, optional
            Title of the new thread (default: the old title plus " (fork)").
        idempotency_key : str or None, optional
            Idempotency key for safe retries (generated when omitted).

        Returns
        -------
        ChatSession
            The new thread.
        """
        body: dict[str, Any] = {"message_id": message_id}
        if title is not None:
            body["title"] = title
        data = self._http.request(
            "POST",
            ROUTES["chat_session_fork"].format(session_id=session_id),
            json=body,
            idempotency_key=ensure_idempotency_key(idempotency_key),
            prefer_bearer=True,
        )
        return ChatSession.model_validate(data)

    def lineage(self, session_id: str) -> ChatSessionLineage:
        """Return the thread this one was forked from, and its forks.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatSessionLineage
            Parent thread, fork time, and branches.
        """
        data = self._http.request(
            "GET",
            ROUTES["chat_session_lineage"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatSessionLineage.model_validate(data)


class ChatProposalsResource:
    """Synchronous Assistant run proposal (plan card) endpoints.

    The Assistant only proposes jobs and workflow runs; nothing runs until
    you approve the proposal at its server estimate.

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

    def list(
        self, session_id: str, *, include_payload: bool = False
    ) -> ChatRunProposalList:
        """List the proposals in a thread.

        Parameters
        ----------
        session_id : str
            Session identifier.
        include_payload : bool, optional
            Include each approved card's frozen submit body (``payload`` or
            ``workflow_spec`` and ``workflow_params``), to export a thread's
            runs in one request.

        Returns
        -------
        ChatRunProposalList
            Plan cards.
        """
        data = self._http.request(
            "GET",
            ROUTES["chat_proposals"].format(session_id=session_id),
            params={"include_payload": "true"} if include_payload else None,
            prefer_bearer=True,
        )
        return ChatRunProposalList.model_validate(data)

    def get(
        self,
        session_id: str,
        proposal_id: str,
        *,
        include_spec: bool = False,
        include_payload: bool = False,
    ) -> ChatRunProposal:
        """Fetch one proposal.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.
        include_spec : bool, optional
            Include the frozen WorkflowSpec (``workflow_spec``).
        include_payload : bool, optional
            Include exactly what Approve submits (``payload``, or
            ``workflow_spec`` and ``workflow_params``).

        Returns
        -------
        ChatRunProposal
            The plan card.
        """
        data = self._http.request(
            "GET",
            ROUTES["chat_proposal"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            params={
                k: "true"
                for k, on in (
                    ("include_spec", include_spec),
                    ("include_payload", include_payload),
                )
                if on
            }
            or None,
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    def approve(
        self,
        session_id: str,
        proposal_id: str,
        accepted_estimate_usd: float,
        *,
        max_run_cost_usd: float | None = None,
        idempotency_key: str | None = None,
    ) -> ChatRunProposal:
        """Approve a proposal: re-validate, re-estimate, then enqueue the run.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.
        accepted_estimate_usd : float
            The ``estimate_usd`` you reviewed. If the server estimate has
            risen, nothing runs and a
            :class:`~cognichem_client.errors.ConflictError` with code
            ``estimate-changed`` carries the new ``proposal`` in ``body``.
        max_run_cost_usd : float or None, optional
            Workflow spend cap (defaults to the estimate total).
        idempotency_key : str or None, optional
            Idempotency key (required by the API; generated when omitted).

        Returns
        -------
        ChatRunProposal
            The proposal with ``job_id`` or ``workflow_run_id`` once submitted.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_proposal_approve"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            json={
                "accepted_estimate_usd": accepted_estimate_usd,
                "max_run_cost_usd": max_run_cost_usd,
            },
            idempotency_key=ensure_idempotency_key(idempotency_key),
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    def reject(self, session_id: str, proposal_id: str) -> ChatRunProposal:
        """Dismiss a pending proposal (no spend).

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.

        Returns
        -------
        ChatRunProposal
            The rejected proposal.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_proposal_reject"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    def revise(
        self,
        session_id: str,
        proposal_id: str,
        *,
        payload: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
        resource: str | None = None,
    ) -> ChatRunProposal:
        """Refresh a timed-out card, or edit its inputs, as a new pending card.

        With no arguments the card is refreshed (re-checked and re-priced).

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.
        payload : mapping or None, optional
            Job cards: the full payload to run instead.
        params : mapping or None, optional
            Workflow cards: the full launch params instead.
        resource : str or None, optional
            Job cards: the resource tier.

        Returns
        -------
        ChatRunProposal
            The new pending card (``revised_from`` names the earlier one).
        """
        body: dict[str, Any] = {}
        if payload is not None:
            body["payload"] = dict(payload)
        if params is not None:
            body["params"] = dict(params)
        if resource is not None:
            body["resource"] = resource
        data = self._http.request(
            "POST",
            ROUTES["chat_proposal_revise"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            json=body,
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    def feedback(
        self,
        session_id: str,
        proposal_id: str,
        *,
        rating: ProposalRating | None = None,
        reject_reason: RejectReason | None = None,
        note: str | None = None,
    ) -> ChatRunProposal:
        """Rate a submitted card's result, or say why a card was dismissed.

        Replaces any earlier feedback on the card.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.
        rating : {"useful", "not_useful"} or None, optional
            Only for a submitted card.
        reject_reason : str or None, optional
            Only for a dismissed card: ``wrong_tool``, ``wrong_inputs``,
            ``too_expensive``, ``not_now``, or ``other``.
        note : str or None, optional
            Optional note (up to 1,000 characters).

        Returns
        -------
        ChatRunProposal
            The card, with ``feedback``.
        """
        body = {
            k: v
            for k, v in {
                "rating": rating,
                "reject_reason": reject_reason,
                "note": note,
            }.items()
            if v is not None
        }
        data = self._http.request(
            "PUT",
            ROUTES["chat_proposal_feedback"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            json=body,
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    def claim_auto_summary(self, session_id: str, proposal_id: str) -> ChatRunProposal:
        """Claim a finished card's one automatic summary.

        Used with the thread's ``auto_summarize`` setting: claim, then send
        the summary turn; release the claim if that turn never starts.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.

        Returns
        -------
        ChatRunProposal
            The card, with ``auto_summary_claimed``.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_proposal_auto_summary"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    def release_auto_summary(
        self, session_id: str, proposal_id: str
    ) -> ChatRunProposal:
        """Give back a claimed automatic summary whose turn never started.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.

        Returns
        -------
        ChatRunProposal
            The card, with the claim released.
        """
        data = self._http.request(
            "DELETE",
            ROUTES["chat_proposal_auto_summary"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)


def _brief_lines(lines: Sequence[BriefLine]) -> list[dict[str, Any]]:
    """Normalize brief lines to ``{"text", "id"?}`` dicts.

    Parameters
    ----------
    lines : sequence of str or mapping
        Plain text (a new line) or ``{"text": ..., "id": ...}`` (an existing
        line, kept by id).

    Returns
    -------
    list of dict
        Lines for the request body.
    """
    out: list[dict[str, Any]] = []
    for line in lines:
        if isinstance(line, str):
            out.append({"text": line})
        else:
            item = {"text": line["text"]}
            if line.get("id"):
                item["id"] = line["id"]
            out.append(item)
    return out


class ChatBriefResource:
    """Synchronous Campaign Brief endpoints (``client.chat.brief``).

    A thread's brief holds its objective, targets, cutoffs, budget, and
    decisions, plus Assistant suggestions waiting on the user. JWT only.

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

    def get(self, session_id: str) -> ChatBrief:
        """Return a thread's Campaign Brief.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatBrief
            The brief and waiting suggestions.
        """
        data = self._http.request(
            "GET",
            ROUTES["chat_brief"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatBrief.model_validate(data)

    def save(
        self,
        session_id: str,
        *,
        version: int,
        objective: str | None = None,
        budget: str | None = None,
        targets: Sequence[BriefLine] = (),
        cutoffs: Sequence[BriefLine] = (),
        decisions: Sequence[BriefLine] = (),
    ) -> ChatBrief:
        """Save the whole brief as edited.

        ``version`` must be the one loaded; a brief changed since returns 409
        ``brief-conflict`` with the current brief in ``err.body``.

        Parameters
        ----------
        session_id : str
            Session identifier.
        version : int
            The ``version`` from :meth:`get`.
        objective, budget : str or None, optional
            Single-line sections (``None`` clears them).
        targets, cutoffs, decisions : sequence of str or mapping, optional
            Lines as text, or ``{"text", "id"}`` to keep an existing line.

        Returns
        -------
        ChatBrief
            The saved brief.
        """
        body: dict[str, Any] = {
            "version": version,
            "objective": objective,
            "budget": budget,
            "targets": _brief_lines(targets),
            "cutoffs": _brief_lines(cutoffs),
            "decisions": _brief_lines(decisions),
        }
        data = self._http.request(
            "PUT",
            ROUTES["chat_brief"].format(session_id=session_id),
            json=body,
            prefer_bearer=True,
        )
        return ChatBrief.model_validate(data)

    def accept_suggestion(self, session_id: str, suggestion_id: str) -> ChatBrief:
        """Add an Assistant suggestion to the brief.

        Parameters
        ----------
        session_id : str
            Session identifier.
        suggestion_id : str
            Suggestion identifier.

        Returns
        -------
        ChatBrief
            The brief with the suggestion added.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_brief_suggestion_accept"].format(
                session_id=session_id, suggestion_id=suggestion_id
            ),
            prefer_bearer=True,
        )
        return ChatBrief.model_validate(data)

    def dismiss_suggestion(self, session_id: str, suggestion_id: str) -> ChatBrief:
        """Dismiss an Assistant suggestion (it may not be offered again).

        Parameters
        ----------
        session_id : str
            Session identifier.
        suggestion_id : str
            Suggestion identifier.

        Returns
        -------
        ChatBrief
            The brief without the suggestion.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_brief_suggestion_dismiss"].format(
                session_id=session_id, suggestion_id=suggestion_id
            ),
            prefer_bearer=True,
        )
        return ChatBrief.model_validate(data)


class ChatLedgerResource:
    """Synchronous candidate ledger endpoints (``client.chat.ledger``).

    A thread's ledger has one row per molecule with the scores its finished
    runs gave it, a cycle, a status, and a note. JWT only.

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

    def list(
        self,
        session_id: str,
        *,
        status: LedgerStatus | None = None,
        cycle: int | None = None,
        sort_by: str | None = None,
        order: LedgerOrder | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ChatLedger:
        """List a thread's candidate ledger.

        Parameters
        ----------
        session_id : str
            Session identifier.
        status : str or None, optional
            Only ``proposed``, ``tested``, ``advancing``, or ``rejected``.
        cycle : int or None, optional
            Only this cycle.
        sort_by : str or None, optional
            Metric key to rank by (e.g. ``qed``).
        order : {"best", "worst", "asc", "desc"} or None, optional
            ``best`` / ``worst`` follow the metric's own direction.
        limit, offset : int or None, optional
            Page window.

        Returns
        -------
        ChatLedger
            A page of candidates with ledger totals.
        """
        params = {
            "status": status,
            "cycle": cycle,
            "sort_by": sort_by,
            "order": order,
            "limit": limit,
            "offset": offset,
        }
        data = self._http.request(
            "GET",
            ROUTES["chat_ledger"].format(session_id=session_id),
            params={k: v for k, v in params.items() if v is not None} or None,
            prefer_bearer=True,
        )
        return ChatLedger.model_validate(data)

    def sync(self, session_id: str) -> ChatLedgerSyncResult:
        """Read the thread's finished runs that are not in the ledger yet.

        Reads up to 10 runs per call; call again while ``remaining`` > 0.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatLedgerSyncResult
            Runs read and candidates added or updated.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_ledger_sync"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatLedgerSyncResult.model_validate(data)

    def update(
        self,
        session_id: str,
        candidate_id: str,
        *,
        cycle: int | None = None,
        status: LedgerStatus | None = None,
        note: str | None = None,
    ) -> ChatLedgerCandidate:
        """Change a candidate's cycle, status, or note.

        Only the fields given change; ``note=""`` clears the note.

        Parameters
        ----------
        session_id : str
            Session identifier.
        candidate_id : str
            Candidate identifier.
        cycle : int or None, optional
            New cycle.
        status : str or None, optional
            New status.
        note : str or None, optional
            New note (up to 300 characters).

        Returns
        -------
        ChatLedgerCandidate
            The updated candidate.
        """
        body = {
            k: v
            for k, v in {"cycle": cycle, "status": status, "note": note}.items()
            if v is not None
        }
        data = self._http.request(
            "PATCH",
            ROUTES["chat_ledger_candidate"].format(
                session_id=session_id, candidate_id=candidate_id
            ),
            json=body,
            prefer_bearer=True,
        )
        return ChatLedgerCandidate.model_validate(data)


class ChatResource:
    """Synchronous CogniChem Assistant chat endpoints under ``/chat``.

    Chat is JWT-only: sign in with ``client.auth.login_email`` (or pass
    ``access_token``) first. Each turn holds wallet funds at your tier's
    token rate, debits the metered tokens, and releases the rest.

    Parameters
    ----------
    http : HttpClient
        Shared HTTP transport.

    Attributes
    ----------
    sessions : ChatSessionsResource
        Thread endpoints.
    proposals : ChatProposalsResource
        Run proposal endpoints.
    brief : ChatBriefResource
        Campaign Brief endpoints.
    ledger : ChatLedgerResource
        Candidate ledger endpoints.
    """

    def __init__(self, http: HttpClient) -> None:
        """Attach the shared HTTP transport and nested resources.

        Parameters
        ----------
        http : HttpClient
            Shared HTTP transport.
        """
        self._http = http
        self.sessions = ChatSessionsResource(http)
        self.proposals = ChatProposalsResource(http)
        self.brief = ChatBriefResource(http)
        self.ledger = ChatLedgerResource(http)

    def estimate(
        self,
        session_id: str,
        message: str,
        *,
        reasoning_effort: ReasoningEffort | None = None,
        artifact_ids: Sequence[str] = (),
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
    ) -> ChatEstimate:
        """Quote the wallet hold for a turn without starting it.

        Parameters
        ----------
        session_id : str
            Session identifier.
        message : str
            User message (up to 16,000 characters).
        reasoning_effort : {"low", "medium", "high"} or None, optional
            Reasoning level (catalog default ``low``).
        artifact_ids : sequence of str, optional
            Artifacts to attach.
        model_id : str, optional
            Catalog model id.

        Returns
        -------
        ChatEstimate
            Hold in USD and the token assumptions.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_estimate"].format(session_id=session_id),
            json=_turn_body(message, reasoning_effort, artifact_ids, model_id),
            prefer_bearer=True,
        )
        return ChatEstimate.model_validate(data)

    def estimate_new(
        self,
        message: str,
        *,
        reasoning_effort: ReasoningEffort | None = None,
        artifact_ids: Sequence[str] = (),
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
    ) -> ChatEstimate:
        """Quote the wallet hold for the first turn of a thread not yet made.

        Parameters
        ----------
        message : str
            User message (up to 16,000 characters).
        reasoning_effort : {"low", "medium", "high"} or None, optional
            Reasoning level (catalog default ``low``).
        artifact_ids : sequence of str, optional
            Artifacts the message would attach.
        model_id : str, optional
            Catalog model id.

        Returns
        -------
        ChatEstimate
            Hold in USD and the token assumptions.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_estimate_new_thread"],
            json=_turn_body(message, reasoning_effort, artifact_ids, model_id),
            prefer_bearer=True,
        )
        return ChatEstimate.model_validate(data)

    def stream(
        self,
        session_id: str,
        message: str,
        *,
        reasoning_effort: ReasoningEffort | None = None,
        artifact_ids: Sequence[str] = (),
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
        regenerate: bool = False,
    ) -> Iterator[ServerSentEvent]:
        """Start a turn and yield its server-sent events as they arrive.

        Events: ``hold`` (``turn_id``, ``hold_usd``), ``token`` (``delta``),
        ``tool_call``, ``citation``, ``proposal``, ``done`` (``billed_usd``,
        spend fields), and ``error`` (``detail``).

        Parameters
        ----------
        session_id : str
            Session identifier.
        message : str
            User message (up to 16,000 characters).
        reasoning_effort : {"low", "medium", "high"} or None, optional
            Reasoning level (catalog default ``low``).
        artifact_ids : sequence of str, optional
            Artifacts to attach (bound as ``$artifact`` in proposals).
        model_id : str, optional
            Catalog model id.
        regenerate : bool, optional
            Answer the thread's last user message again; ``message`` must
            equal it (409 otherwise).

        Yields
        ------
        ServerSentEvent
            Turn events in order.

        Raises
        ------
        PaymentRequiredError
            If the wallet cannot cover the hold.
        ConflictError
            If the thread is at its spend cap (code ``session-spend-cap``;
            call :meth:`continue_spend_cap` to raise it).
        """
        return self._http.stream_events(
            "POST",
            ROUTES["chat_turns"].format(session_id=session_id),
            json=_turn_body(
                message, reasoning_effort, artifact_ids, model_id, regenerate=regenerate
            ),
            prefer_bearer=True,
            timeout=_TURN_READ_TIMEOUT,
        )

    def send(
        self,
        session_id: str,
        message: str,
        *,
        reasoning_effort: ReasoningEffort | None = None,
        artifact_ids: Sequence[str] = (),
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
        regenerate: bool = False,
    ) -> ChatTurnResult:
        """Run one turn to completion and return the collected reply.

        Parameters
        ----------
        session_id : str
            Session identifier.
        message : str
            User message (up to 16,000 characters).
        reasoning_effort : {"low", "medium", "high"} or None, optional
            Reasoning level (catalog default ``low``).
        artifact_ids : sequence of str, optional
            Artifacts to attach.
        model_id : str, optional
            Catalog model id.
        regenerate : bool, optional
            Answer the thread's last user message again.

        Returns
        -------
        ChatTurnResult
            Reply text, spend, tool calls, citations, and proposals.

        Raises
        ------
        CogniChemError
            If the stream ends with an ``error`` event (code
            ``assistant-turn-error``), or on HTTP errors as in :meth:`stream`.
        """
        collector = _TurnCollector()
        for event in self.stream(
            session_id,
            message,
            reasoning_effort=reasoning_effort,
            artifact_ids=artifact_ids,
            model_id=model_id,
            regenerate=regenerate,
        ):
            collector.add(event)
        return collector.finish()

    def stop(self, session_id: str, turn_id: str) -> dict[str, str]:
        """Interrupt an in-flight turn; metered tokens bill, the rest releases.

        Parameters
        ----------
        session_id : str
            Session identifier.
        turn_id : str
            Turn identifier (from the ``hold`` event).

        Returns
        -------
        dict
            ``{"status": "stopping", "turn_id": ...}``.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_turn_stop"].format(session_id=session_id, turn_id=turn_id),
            prefer_bearer=True,
        )
        assert isinstance(data, dict)
        return data

    def spend_cap(
        self, session_id: str, *, model_id: str = DEFAULT_ASSISTANT_MODEL_ID
    ) -> ChatSpendCap:
        """Return a thread's Assistant spend and spend cap.

        Parameters
        ----------
        session_id : str
            Session identifier.
        model_id : str, optional
            Catalog model id.

        Returns
        -------
        ChatSpendCap
            Spent, held, cap, and step (USD).
        """
        data = self._http.request(
            "GET",
            ROUTES["chat_spend_cap"].format(session_id=session_id),
            params={"model_id": model_id},
            prefer_bearer=True,
        )
        return ChatSpendCap.model_validate(data)

    def set_spend_cap(self, session_id: str, cap_usd: float) -> ChatSpendCap:
        """Set a thread's spend cap to one of the offered choices.

        Up or down, but only to a value in :meth:`spend_cap`'s
        ``choices_usd`` (above what the thread has used); any other amount
        is refused. Setting the same cap again is a no-op.

        Parameters
        ----------
        session_id : str
            Session identifier.
        cap_usd : float
            One of ``choices_usd``.

        Returns
        -------
        ChatSpendCap
            Spent, held, cap, and the choices now available (USD).
        """
        data = self._http.request(
            "PUT",
            ROUTES["chat_spend_cap"].format(session_id=session_id),
            json={"cap_usd": cap_usd},
            prefer_bearer=True,
        )
        return ChatSpendCap.model_validate(data)

    def continue_spend_cap(
        self,
        session_id: str,
        current_cap_usd: float,
        *,
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
    ) -> ChatSpendCap:
        """Raise a thread's spend cap by one step (the user's Continue).

        Parameters
        ----------
        session_id : str
            Session identifier.
        current_cap_usd : float
            The cap you saw. If it has already moved, nothing changes and
            ``raised`` is false.
        model_id : str, optional
            Catalog model id.

        Returns
        -------
        ChatSpendCap
            State after the request.
        """
        data = self._http.request(
            "POST",
            ROUTES["chat_spend_cap_continue"].format(session_id=session_id),
            json={"current_cap_usd": current_cap_usd, "model_id": model_id},
            prefer_bearer=True,
        )
        return ChatSpendCap.model_validate(data)


class AsyncChatSessionsResource:
    """Asynchronous Assistant thread endpoints under ``/chat/sessions``.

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

    async def list(self) -> ChatSessionList:
        """List the caller's Assistant threads.

        Returns
        -------
        ChatSessionList
            Threads.
        """
        data = await self._http.request(
            "GET", ROUTES["chat_sessions"], prefer_bearer=True
        )
        return ChatSessionList.model_validate(data)

    async def create(self, title: str | None = None) -> ChatSession:
        """Create an Assistant thread.

        Parameters
        ----------
        title : str or None, optional
            Thread title (up to 200 characters).

        Returns
        -------
        ChatSession
            The new thread.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_sessions"],
            json={"title": title},
            prefer_bearer=True,
        )
        return ChatSession.model_validate(data)

    async def get(self, session_id: str) -> ChatSession:
        """Fetch one Assistant thread.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatSession
            The thread.
        """
        data = await self._http.request(
            "GET",
            ROUTES["chat_session"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatSession.model_validate(data)

    async def update(
        self,
        session_id: str,
        *,
        title: str | None = None,
        allow_structure_search: bool | None = None,
        auto_summarize: bool | None = None,
    ) -> ChatSession:
        """Rename a thread or change its structure-search / summary settings.

        Parameters
        ----------
        session_id : str
            Session identifier.
        title : str or None, optional
            New title.
        allow_structure_search : bool or None, optional
            Let the Assistant send SMILES to external databases for
            similarity / substructure search in this thread.
        auto_summarize : bool or None, optional
            Summarize each finished plan card in the thread once,
            automatically.

        Returns
        -------
        ChatSession
            The updated thread.

        Raises
        ------
        ValueError
            If no field is given.
        """
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        if allow_structure_search is not None:
            body["allow_structure_search"] = allow_structure_search
        if auto_summarize is not None:
            body["auto_summarize"] = auto_summarize
        if not body:
            raise ValueError(
                "Provide title, allow_structure_search and/or auto_summarize"
            )
        data = await self._http.request(
            "PATCH",
            ROUTES["chat_session"].format(session_id=session_id),
            json=body,
            prefer_bearer=True,
        )
        return ChatSession.model_validate(data)

    async def delete(self, session_id: str) -> None:
        """Delete a thread with its messages.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        None
            The API answers 204 No Content.
        """
        await self._http.request(
            "DELETE",
            ROUTES["chat_session"].format(session_id=session_id),
            prefer_bearer=True,
        )

    async def messages(self, session_id: str) -> ChatMessageList:
        """Return a thread's message history.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatMessageList
            Messages, oldest first.
        """
        data = await self._http.request(
            "GET",
            ROUTES["chat_messages"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatMessageList.model_validate(data)

    async def fork(
        self,
        session_id: str,
        message_id: str,
        *,
        title: str | None = None,
        idempotency_key: str | None = None,
    ) -> ChatSession:
        """Start a new thread from one of this thread's Assistant replies.

        The new thread gets the conversation up to and including that reply,
        the plan cards approved in it, and the Campaign Brief.

        Parameters
        ----------
        session_id : str
            Session identifier.
        message_id : str
            The Assistant reply to fork at.
        title : str or None, optional
            Title of the new thread (default: the old title plus " (fork)").
        idempotency_key : str or None, optional
            Idempotency key for safe retries (generated when omitted).

        Returns
        -------
        ChatSession
            The new thread.
        """
        body: dict[str, Any] = {"message_id": message_id}
        if title is not None:
            body["title"] = title
        data = await self._http.request(
            "POST",
            ROUTES["chat_session_fork"].format(session_id=session_id),
            json=body,
            idempotency_key=ensure_idempotency_key(idempotency_key),
            prefer_bearer=True,
        )
        return ChatSession.model_validate(data)

    async def lineage(self, session_id: str) -> ChatSessionLineage:
        """Return the thread this one was forked from, and its forks.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatSessionLineage
            Parent thread, fork time, and branches.
        """
        data = await self._http.request(
            "GET",
            ROUTES["chat_session_lineage"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatSessionLineage.model_validate(data)


class AsyncChatProposalsResource:
    """Asynchronous Assistant run proposal (plan card) endpoints.

    The Assistant only proposes jobs and workflow runs; nothing runs until
    you approve the proposal at its server estimate.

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

    async def list(
        self, session_id: str, *, include_payload: bool = False
    ) -> ChatRunProposalList:
        """List the proposals in a thread.

        Parameters
        ----------
        session_id : str
            Session identifier.
        include_payload : bool, optional
            Include each approved card's frozen submit body (``payload`` or
            ``workflow_spec`` and ``workflow_params``), to export a thread's
            runs in one request.

        Returns
        -------
        ChatRunProposalList
            Plan cards.
        """
        data = await self._http.request(
            "GET",
            ROUTES["chat_proposals"].format(session_id=session_id),
            params={"include_payload": "true"} if include_payload else None,
            prefer_bearer=True,
        )
        return ChatRunProposalList.model_validate(data)

    async def get(
        self,
        session_id: str,
        proposal_id: str,
        *,
        include_spec: bool = False,
        include_payload: bool = False,
    ) -> ChatRunProposal:
        """Fetch one proposal.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.
        include_spec : bool, optional
            Include the frozen WorkflowSpec (``workflow_spec``).
        include_payload : bool, optional
            Include exactly what Approve submits (``payload``, or
            ``workflow_spec`` and ``workflow_params``).

        Returns
        -------
        ChatRunProposal
            The plan card.
        """
        data = await self._http.request(
            "GET",
            ROUTES["chat_proposal"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            params={
                k: "true"
                for k, on in (
                    ("include_spec", include_spec),
                    ("include_payload", include_payload),
                )
                if on
            }
            or None,
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    async def approve(
        self,
        session_id: str,
        proposal_id: str,
        accepted_estimate_usd: float,
        *,
        max_run_cost_usd: float | None = None,
        idempotency_key: str | None = None,
    ) -> ChatRunProposal:
        """Approve a proposal: re-validate, re-estimate, then enqueue the run.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.
        accepted_estimate_usd : float
            The ``estimate_usd`` you reviewed. If the server estimate has
            risen, nothing runs and a
            :class:`~cognichem_client.errors.ConflictError` with code
            ``estimate-changed`` carries the new ``proposal`` in ``body``.
        max_run_cost_usd : float or None, optional
            Workflow spend cap (defaults to the estimate total).
        idempotency_key : str or None, optional
            Idempotency key (required by the API; generated when omitted).

        Returns
        -------
        ChatRunProposal
            The proposal with ``job_id`` or ``workflow_run_id`` once submitted.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_proposal_approve"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            json={
                "accepted_estimate_usd": accepted_estimate_usd,
                "max_run_cost_usd": max_run_cost_usd,
            },
            idempotency_key=ensure_idempotency_key(idempotency_key),
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    async def reject(self, session_id: str, proposal_id: str) -> ChatRunProposal:
        """Dismiss a pending proposal (no spend).

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.

        Returns
        -------
        ChatRunProposal
            The rejected proposal.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_proposal_reject"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    async def revise(
        self,
        session_id: str,
        proposal_id: str,
        *,
        payload: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
        resource: str | None = None,
    ) -> ChatRunProposal:
        """Refresh a timed-out card, or edit its inputs, as a new pending card.

        With no arguments the card is refreshed (re-checked and re-priced).

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.
        payload : mapping or None, optional
            Job cards: the full payload to run instead.
        params : mapping or None, optional
            Workflow cards: the full launch params instead.
        resource : str or None, optional
            Job cards: the resource tier.

        Returns
        -------
        ChatRunProposal
            The new pending card (``revised_from`` names the earlier one).
        """
        body: dict[str, Any] = {}
        if payload is not None:
            body["payload"] = dict(payload)
        if params is not None:
            body["params"] = dict(params)
        if resource is not None:
            body["resource"] = resource
        data = await self._http.request(
            "POST",
            ROUTES["chat_proposal_revise"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            json=body,
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    async def feedback(
        self,
        session_id: str,
        proposal_id: str,
        *,
        rating: ProposalRating | None = None,
        reject_reason: RejectReason | None = None,
        note: str | None = None,
    ) -> ChatRunProposal:
        """Rate a submitted card's result, or say why a card was dismissed.

        Replaces any earlier feedback on the card.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.
        rating : {"useful", "not_useful"} or None, optional
            Only for a submitted card.
        reject_reason : str or None, optional
            Only for a dismissed card: ``wrong_tool``, ``wrong_inputs``,
            ``too_expensive``, ``not_now``, or ``other``.
        note : str or None, optional
            Optional note (up to 1,000 characters).

        Returns
        -------
        ChatRunProposal
            The card, with ``feedback``.
        """
        body = {
            k: v
            for k, v in {
                "rating": rating,
                "reject_reason": reject_reason,
                "note": note,
            }.items()
            if v is not None
        }
        data = await self._http.request(
            "PUT",
            ROUTES["chat_proposal_feedback"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            json=body,
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    async def claim_auto_summary(
        self, session_id: str, proposal_id: str
    ) -> ChatRunProposal:
        """Claim a finished card's one automatic summary.

        Used with the thread's ``auto_summarize`` setting: claim, then send
        the summary turn; release the claim if that turn never starts.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.

        Returns
        -------
        ChatRunProposal
            The card, with ``auto_summary_claimed``.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_proposal_auto_summary"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)

    async def release_auto_summary(
        self, session_id: str, proposal_id: str
    ) -> ChatRunProposal:
        """Give back a claimed automatic summary whose turn never started.

        Parameters
        ----------
        session_id : str
            Session identifier.
        proposal_id : str
            Proposal identifier.

        Returns
        -------
        ChatRunProposal
            The card, with the claim released.
        """
        data = await self._http.request(
            "DELETE",
            ROUTES["chat_proposal_auto_summary"].format(
                session_id=session_id, proposal_id=proposal_id
            ),
            prefer_bearer=True,
        )
        return ChatRunProposal.model_validate(data)


class AsyncChatBriefResource:
    """Asynchronous Campaign Brief endpoints (``client.chat.brief``).

    A thread's brief holds its objective, targets, cutoffs, budget, and
    decisions, plus Assistant suggestions waiting on the user. JWT only.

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

    async def get(self, session_id: str) -> ChatBrief:
        """Return a thread's Campaign Brief.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatBrief
            The brief and waiting suggestions.
        """
        data = await self._http.request(
            "GET",
            ROUTES["chat_brief"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatBrief.model_validate(data)

    async def save(
        self,
        session_id: str,
        *,
        version: int,
        objective: str | None = None,
        budget: str | None = None,
        targets: Sequence[BriefLine] = (),
        cutoffs: Sequence[BriefLine] = (),
        decisions: Sequence[BriefLine] = (),
    ) -> ChatBrief:
        """Save the whole brief as edited.

        ``version`` must be the one loaded; a brief changed since returns 409
        ``brief-conflict`` with the current brief in ``err.body``.

        Parameters
        ----------
        session_id : str
            Session identifier.
        version : int
            The ``version`` from :meth:`get`.
        objective, budget : str or None, optional
            Single-line sections (``None`` clears them).
        targets, cutoffs, decisions : sequence of str or mapping, optional
            Lines as text, or ``{"text", "id"}`` to keep an existing line.

        Returns
        -------
        ChatBrief
            The saved brief.
        """
        body: dict[str, Any] = {
            "version": version,
            "objective": objective,
            "budget": budget,
            "targets": _brief_lines(targets),
            "cutoffs": _brief_lines(cutoffs),
            "decisions": _brief_lines(decisions),
        }
        data = await self._http.request(
            "PUT",
            ROUTES["chat_brief"].format(session_id=session_id),
            json=body,
            prefer_bearer=True,
        )
        return ChatBrief.model_validate(data)

    async def accept_suggestion(self, session_id: str, suggestion_id: str) -> ChatBrief:
        """Add an Assistant suggestion to the brief.

        Parameters
        ----------
        session_id : str
            Session identifier.
        suggestion_id : str
            Suggestion identifier.

        Returns
        -------
        ChatBrief
            The brief with the suggestion added.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_brief_suggestion_accept"].format(
                session_id=session_id, suggestion_id=suggestion_id
            ),
            prefer_bearer=True,
        )
        return ChatBrief.model_validate(data)

    async def dismiss_suggestion(
        self, session_id: str, suggestion_id: str
    ) -> ChatBrief:
        """Dismiss an Assistant suggestion (it may not be offered again).

        Parameters
        ----------
        session_id : str
            Session identifier.
        suggestion_id : str
            Suggestion identifier.

        Returns
        -------
        ChatBrief
            The brief without the suggestion.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_brief_suggestion_dismiss"].format(
                session_id=session_id, suggestion_id=suggestion_id
            ),
            prefer_bearer=True,
        )
        return ChatBrief.model_validate(data)


class AsyncChatLedgerResource:
    """Asynchronous candidate ledger endpoints (``client.chat.ledger``).

    A thread's ledger has one row per molecule with the scores its finished
    runs gave it, a cycle, a status, and a note. JWT only.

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

    async def list(
        self,
        session_id: str,
        *,
        status: LedgerStatus | None = None,
        cycle: int | None = None,
        sort_by: str | None = None,
        order: LedgerOrder | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ChatLedger:
        """List a thread's candidate ledger.

        Parameters
        ----------
        session_id : str
            Session identifier.
        status : str or None, optional
            Only ``proposed``, ``tested``, ``advancing``, or ``rejected``.
        cycle : int or None, optional
            Only this cycle.
        sort_by : str or None, optional
            Metric key to rank by (e.g. ``qed``).
        order : {"best", "worst", "asc", "desc"} or None, optional
            ``best`` / ``worst`` follow the metric's own direction.
        limit, offset : int or None, optional
            Page window.

        Returns
        -------
        ChatLedger
            A page of candidates with ledger totals.
        """
        params = {
            "status": status,
            "cycle": cycle,
            "sort_by": sort_by,
            "order": order,
            "limit": limit,
            "offset": offset,
        }
        data = await self._http.request(
            "GET",
            ROUTES["chat_ledger"].format(session_id=session_id),
            params={k: v for k, v in params.items() if v is not None} or None,
            prefer_bearer=True,
        )
        return ChatLedger.model_validate(data)

    async def sync(self, session_id: str) -> ChatLedgerSyncResult:
        """Read the thread's finished runs that are not in the ledger yet.

        Reads up to 10 runs per call; call again while ``remaining`` > 0.

        Parameters
        ----------
        session_id : str
            Session identifier.

        Returns
        -------
        ChatLedgerSyncResult
            Runs read and candidates added or updated.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_ledger_sync"].format(session_id=session_id),
            prefer_bearer=True,
        )
        return ChatLedgerSyncResult.model_validate(data)

    async def update(
        self,
        session_id: str,
        candidate_id: str,
        *,
        cycle: int | None = None,
        status: LedgerStatus | None = None,
        note: str | None = None,
    ) -> ChatLedgerCandidate:
        """Change a candidate's cycle, status, or note.

        Only the fields given change; ``note=""`` clears the note.

        Parameters
        ----------
        session_id : str
            Session identifier.
        candidate_id : str
            Candidate identifier.
        cycle : int or None, optional
            New cycle.
        status : str or None, optional
            New status.
        note : str or None, optional
            New note (up to 300 characters).

        Returns
        -------
        ChatLedgerCandidate
            The updated candidate.
        """
        body = {
            k: v
            for k, v in {"cycle": cycle, "status": status, "note": note}.items()
            if v is not None
        }
        data = await self._http.request(
            "PATCH",
            ROUTES["chat_ledger_candidate"].format(
                session_id=session_id, candidate_id=candidate_id
            ),
            json=body,
            prefer_bearer=True,
        )
        return ChatLedgerCandidate.model_validate(data)


class AsyncChatResource:
    """Asynchronous CogniChem Assistant chat endpoints under ``/chat``.

    Chat is JWT-only: sign in with ``client.auth.login_email`` (or pass
    ``access_token``) first. Each turn holds wallet funds at your tier's
    token rate, debits the metered tokens, and releases the rest.

    Parameters
    ----------
    http : AsyncHttpClient
        Shared async HTTP transport.

    Attributes
    ----------
    sessions : AsyncChatSessionsResource
        Thread endpoints.
    proposals : AsyncChatProposalsResource
        Run proposal endpoints.
    brief : AsyncChatBriefResource
        Campaign Brief endpoints.
    ledger : AsyncChatLedgerResource
        Candidate ledger endpoints.
    """

    def __init__(self, http: AsyncHttpClient) -> None:
        """Attach the shared async HTTP transport and nested resources.

        Parameters
        ----------
        http : AsyncHttpClient
            Shared async HTTP transport.
        """
        self._http = http
        self.sessions = AsyncChatSessionsResource(http)
        self.proposals = AsyncChatProposalsResource(http)
        self.brief = AsyncChatBriefResource(http)
        self.ledger = AsyncChatLedgerResource(http)

    async def estimate(
        self,
        session_id: str,
        message: str,
        *,
        reasoning_effort: ReasoningEffort | None = None,
        artifact_ids: Sequence[str] = (),
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
    ) -> ChatEstimate:
        """Quote the wallet hold for a turn without starting it.

        Parameters
        ----------
        session_id : str
            Session identifier.
        message : str
            User message (up to 16,000 characters).
        reasoning_effort : {"low", "medium", "high"} or None, optional
            Reasoning level (catalog default ``low``).
        artifact_ids : sequence of str, optional
            Artifacts to attach.
        model_id : str, optional
            Catalog model id.

        Returns
        -------
        ChatEstimate
            Hold in USD and the token assumptions.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_estimate"].format(session_id=session_id),
            json=_turn_body(message, reasoning_effort, artifact_ids, model_id),
            prefer_bearer=True,
        )
        return ChatEstimate.model_validate(data)

    async def estimate_new(
        self,
        message: str,
        *,
        reasoning_effort: ReasoningEffort | None = None,
        artifact_ids: Sequence[str] = (),
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
    ) -> ChatEstimate:
        """Quote the wallet hold for the first turn of a thread not yet made.

        Parameters
        ----------
        message : str
            User message (up to 16,000 characters).
        reasoning_effort : {"low", "medium", "high"} or None, optional
            Reasoning level (catalog default ``low``).
        artifact_ids : sequence of str, optional
            Artifacts the message would attach.
        model_id : str, optional
            Catalog model id.

        Returns
        -------
        ChatEstimate
            Hold in USD and the token assumptions.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_estimate_new_thread"],
            json=_turn_body(message, reasoning_effort, artifact_ids, model_id),
            prefer_bearer=True,
        )
        return ChatEstimate.model_validate(data)

    def stream(
        self,
        session_id: str,
        message: str,
        *,
        reasoning_effort: ReasoningEffort | None = None,
        artifact_ids: Sequence[str] = (),
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
        regenerate: bool = False,
    ) -> AsyncIterator[ServerSentEvent]:
        """Start a turn and yield its server-sent events as they arrive.

        Events: ``hold`` (``turn_id``, ``hold_usd``), ``token`` (``delta``),
        ``tool_call``, ``citation``, ``proposal``, ``done`` (``billed_usd``,
        spend fields), and ``error`` (``detail``).

        Parameters
        ----------
        session_id : str
            Session identifier.
        message : str
            User message (up to 16,000 characters).
        reasoning_effort : {"low", "medium", "high"} or None, optional
            Reasoning level (catalog default ``low``).
        artifact_ids : sequence of str, optional
            Artifacts to attach (bound as ``$artifact`` in proposals).
        model_id : str, optional
            Catalog model id.
        regenerate : bool, optional
            Answer the thread's last user message again; ``message`` must
            equal it (409 otherwise).

        Yields
        ------
        ServerSentEvent
            Turn events in order.

        Raises
        ------
        PaymentRequiredError
            If the wallet cannot cover the hold.
        ConflictError
            If the thread is at its spend cap (code ``session-spend-cap``;
            call :meth:`continue_spend_cap` to raise it).
        """
        return self._http.stream_events(
            "POST",
            ROUTES["chat_turns"].format(session_id=session_id),
            json=_turn_body(
                message, reasoning_effort, artifact_ids, model_id, regenerate=regenerate
            ),
            prefer_bearer=True,
            timeout=_TURN_READ_TIMEOUT,
        )

    async def send(
        self,
        session_id: str,
        message: str,
        *,
        reasoning_effort: ReasoningEffort | None = None,
        artifact_ids: Sequence[str] = (),
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
        regenerate: bool = False,
    ) -> ChatTurnResult:
        """Run one turn to completion and return the collected reply.

        Parameters
        ----------
        session_id : str
            Session identifier.
        message : str
            User message (up to 16,000 characters).
        reasoning_effort : {"low", "medium", "high"} or None, optional
            Reasoning level (catalog default ``low``).
        artifact_ids : sequence of str, optional
            Artifacts to attach.
        model_id : str, optional
            Catalog model id.
        regenerate : bool, optional
            Answer the thread's last user message again.

        Returns
        -------
        ChatTurnResult
            Reply text, spend, tool calls, citations, and proposals.

        Raises
        ------
        CogniChemError
            If the stream ends with an ``error`` event (code
            ``assistant-turn-error``), or on HTTP errors as in :meth:`stream`.
        """
        collector = _TurnCollector()
        async for event in self.stream(
            session_id,
            message,
            reasoning_effort=reasoning_effort,
            artifact_ids=artifact_ids,
            model_id=model_id,
            regenerate=regenerate,
        ):
            collector.add(event)
        return collector.finish()

    async def stop(self, session_id: str, turn_id: str) -> dict[str, str]:
        """Interrupt an in-flight turn; metered tokens bill, the rest releases.

        Parameters
        ----------
        session_id : str
            Session identifier.
        turn_id : str
            Turn identifier (from the ``hold`` event).

        Returns
        -------
        dict
            ``{"status": "stopping", "turn_id": ...}``.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_turn_stop"].format(session_id=session_id, turn_id=turn_id),
            prefer_bearer=True,
        )
        assert isinstance(data, dict)
        return data

    async def spend_cap(
        self, session_id: str, *, model_id: str = DEFAULT_ASSISTANT_MODEL_ID
    ) -> ChatSpendCap:
        """Return a thread's Assistant spend and spend cap.

        Parameters
        ----------
        session_id : str
            Session identifier.
        model_id : str, optional
            Catalog model id.

        Returns
        -------
        ChatSpendCap
            Spent, held, cap, and step (USD).
        """
        data = await self._http.request(
            "GET",
            ROUTES["chat_spend_cap"].format(session_id=session_id),
            params={"model_id": model_id},
            prefer_bearer=True,
        )
        return ChatSpendCap.model_validate(data)

    async def set_spend_cap(self, session_id: str, cap_usd: float) -> ChatSpendCap:
        """Set a thread's spend cap to one of the offered choices.

        Up or down, but only to a value in :meth:`spend_cap`'s
        ``choices_usd`` (above what the thread has used); any other amount
        is refused. Setting the same cap again is a no-op.

        Parameters
        ----------
        session_id : str
            Session identifier.
        cap_usd : float
            One of ``choices_usd``.

        Returns
        -------
        ChatSpendCap
            Spent, held, cap, and the choices now available (USD).
        """
        data = await self._http.request(
            "PUT",
            ROUTES["chat_spend_cap"].format(session_id=session_id),
            json={"cap_usd": cap_usd},
            prefer_bearer=True,
        )
        return ChatSpendCap.model_validate(data)

    async def continue_spend_cap(
        self,
        session_id: str,
        current_cap_usd: float,
        *,
        model_id: str = DEFAULT_ASSISTANT_MODEL_ID,
    ) -> ChatSpendCap:
        """Raise a thread's spend cap by one step (the user's Continue).

        Parameters
        ----------
        session_id : str
            Session identifier.
        current_cap_usd : float
            The cap you saw. If it has already moved, nothing changes and
            ``raised`` is false.
        model_id : str, optional
            Catalog model id.

        Returns
        -------
        ChatSpendCap
            State after the request.
        """
        data = await self._http.request(
            "POST",
            ROUTES["chat_spend_cap_continue"].format(session_id=session_id),
            json={"current_cap_usd": current_cap_usd, "model_id": model_id},
            prefer_bearer=True,
        )
        return ChatSpendCap.model_validate(data)
