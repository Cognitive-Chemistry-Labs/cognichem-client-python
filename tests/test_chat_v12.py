"""Assistant chat calls added in 1.2.0."""

from __future__ import annotations

import json

import httpx
import respx

from cognichem_client import AsyncCogniChem, CogniChem

BASE = "https://api.test.cognichem.com"
API = f"{BASE}/api/v1"

SESSION = {
    "id": "s-1",
    "title": "Docking",
    "created_at": "2026-12-01T00:00:00Z",
    "updated_at": "2026-12-01T00:00:00Z",
    "auto_summarize": True,
}
PROPOSAL = {
    "id": "p-1",
    "session_id": "s-1",
    "kind": "job",
    "status": "pending",
    "estimate_usd": 0.12,
    "expires_at": "2026-12-02T00:00:00Z",
    "created_at": "2026-12-01T00:00:00Z",
}
ESTIMATE = {
    "model_id": "cognichem-assistant",
    "reasoning_effort": "low",
    "tier": 1,
    "prompt_tokens": 100,
    "max_completion_tokens": 50,
    "hold_usd": 0.02,
    "cached_prompt_tokens": 40,
}
BRIEF = {
    "version": 3,
    "objective": {"id": "b-1", "text": "Find EGFR binders", "source": "user"},
    "targets": [{"id": "b-2", "text": "EGFR", "source": "assistant"}],
    "suggestions": [
        {"id": "sg-1", "section": "cutoffs", "text": "Vina < -9", "reason": "r"}
    ],
    "note_chars": 120,
    "max_note_chars": 2000,
}
CANDIDATE = {
    "id": "c-1",
    "smiles": "CCO",
    "cycle": 1,
    "status": "tested",
    "metrics": {"vina": -9.2},
    "runs": 2,
    "edited_by": "user",
    "updated_at": "2026-12-01T00:00:00Z",
}
TURN = (
    'event: hold\ndata: {"turn_id": "t-2", "hold_usd": 0.02}\n\n'
    'event: token\ndata: {"delta": "Again."}\n\n'
    'event: done\ndata: {"turn_id": "t-2", "billed_usd": 0.01}\n\n'
)


@respx.mock
def test_sessions_fork_lineage_and_auto_summarize() -> None:
    patch = respx.patch(f"{API}/chat/sessions/s-1").mock(
        return_value=httpx.Response(200, json=SESSION)
    )
    fork = respx.post(f"{API}/chat/sessions/s-1/fork").mock(
        return_value=httpx.Response(201, json={**SESSION, "id": "s-2"})
    )
    lineage = respx.get(f"{API}/chat/sessions/s-2/lineage").mock(
        return_value=httpx.Response(
            200,
            json={
                "forked_from": {"id": "s-1", "title": "Docking"},
                "forked_at": "2026-12-01T00:00:00Z",
                "branches": [],
            },
        )
    )
    estimate_new = respx.post(f"{API}/chat/estimate").mock(
        return_value=httpx.Response(200, json=ESTIMATE)
    )
    client = CogniChem(api_key="k", access_token="jwt", base_url=BASE)

    assert client.chat.sessions.update("s-1", auto_summarize=True).auto_summarize
    assert json.loads(patch.calls.last.request.content) == {"auto_summarize": True}

    forked = client.chat.sessions.fork("s-1", "m-9", title="Branch")
    assert forked.id == "s-2"
    request = fork.calls.last.request
    assert json.loads(request.content) == {"message_id": "m-9", "title": "Branch"}
    assert "Idempotency-Key" in request.headers
    assert request.headers["Authorization"] == "Bearer jwt"

    parent = client.chat.sessions.lineage("s-2").forked_from
    assert parent is not None and parent.id == "s-1"
    assert lineage.called

    quote = client.chat.estimate_new("Dock aspirin", reasoning_effort="low")
    assert quote.cached_prompt_tokens == 40
    assert json.loads(estimate_new.calls.last.request.content) == {
        "message": "Dock aspirin",
        "model_id": "cognichem-assistant",
        "artifact_ids": [],
        "reasoning_effort": "low",
    }


@respx.mock
def test_brief_and_ledger() -> None:
    get = respx.get(f"{API}/chat/sessions/s-1/brief").mock(
        return_value=httpx.Response(200, json=BRIEF)
    )
    put = respx.put(f"{API}/chat/sessions/s-1/brief").mock(
        return_value=httpx.Response(200, json={**BRIEF, "version": 4})
    )
    accept = respx.post(f"{API}/chat/sessions/s-1/brief/suggestions/sg-1/accept").mock(
        return_value=httpx.Response(200, json=BRIEF)
    )
    dismiss = respx.post(
        f"{API}/chat/sessions/s-1/brief/suggestions/sg-1/dismiss"
    ).mock(return_value=httpx.Response(200, json=BRIEF))
    ledger = respx.get(f"{API}/chat/sessions/s-1/ledger").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [CANDIDATE],
                "total": 1,
                "ledger_total": 5,
                "counts": {"tested": 1},
                "cycles": [1],
                "directions": {"vina": "lower"},
                "limit": 20,
                "offset": 0,
            },
        )
    )
    sync = respx.post(f"{API}/chat/sessions/s-1/ledger/sync").mock(
        return_value=httpx.Response(
            200,
            json={
                "runs": 2,
                "added": 3,
                "updated": 1,
                "remaining": 0,
                "failed": 0,
                "skipped": 0,
                "unreadable": 0,
            },
        )
    )
    candidate = respx.patch(f"{API}/chat/sessions/s-1/ledger/candidates/c-1").mock(
        return_value=httpx.Response(200, json={**CANDIDATE, "status": "advancing"})
    )
    client = CogniChem(access_token="jwt", base_url=BASE)

    brief = client.chat.brief.get("s-1")
    assert brief.version == 3 and brief.suggestions[0].section == "cutoffs"
    assert get.called
    saved = client.chat.brief.save(
        "s-1",
        version=3,
        objective="Find EGFR binders",
        targets=[{"id": "b-2", "text": "EGFR"}, "HER2"],
    )
    assert saved.version == 4
    assert json.loads(put.calls.last.request.content) == {
        "version": 3,
        "objective": "Find EGFR binders",
        "budget": None,
        "targets": [{"text": "EGFR", "id": "b-2"}, {"text": "HER2"}],
        "cutoffs": [],
        "decisions": [],
    }
    client.chat.brief.accept_suggestion("s-1", "sg-1")
    client.chat.brief.dismiss_suggestion("s-1", "sg-1")
    assert accept.called and dismiss.called

    page = client.chat.ledger.list("s-1", status="tested", sort_by="vina", order="best")
    assert page.items[0].metrics["vina"] == -9.2 and page.ledger_total == 5
    assert dict(ledger.calls.last.request.url.params) == {
        "status": "tested",
        "sort_by": "vina",
        "order": "best",
    }
    assert client.chat.ledger.sync("s-1").added == 3
    assert sync.called
    moved = client.chat.ledger.update("s-1", "c-1", status="advancing", note="")
    assert moved.status == "advancing"
    assert json.loads(candidate.calls.last.request.content) == {
        "status": "advancing",
        "note": "",
    }


@respx.mock
def test_proposals_revise_feedback_payload_and_auto_summary() -> None:
    listing = respx.get(f"{API}/chat/sessions/s-1/proposals").mock(
        return_value=httpx.Response(200, json={"items": [PROPOSAL]})
    )
    get = respx.get(f"{API}/chat/sessions/s-1/proposals/p-1").mock(
        return_value=httpx.Response(
            200, json={**PROPOSAL, "payload": {"smiles": "CCO"}}
        )
    )
    revise = respx.post(f"{API}/chat/sessions/s-1/proposals/p-1/revise").mock(
        return_value=httpx.Response(
            200,
            json={**PROPOSAL, "id": "p-2", "revised_from": {"proposal_id": "p-1"}},
        )
    )
    feedback = respx.put(f"{API}/chat/sessions/s-1/proposals/p-1/feedback").mock(
        return_value=httpx.Response(
            200, json={**PROPOSAL, "feedback": {"rating": "useful"}}
        )
    )
    claim = respx.post(f"{API}/chat/sessions/s-1/proposals/p-1/auto-summary").mock(
        return_value=httpx.Response(
            200, json={**PROPOSAL, "auto_summary_claimed": True}
        )
    )
    release = respx.delete(f"{API}/chat/sessions/s-1/proposals/p-1/auto-summary").mock(
        return_value=httpx.Response(200, json=PROPOSAL)
    )
    client = CogniChem(access_token="jwt", base_url=BASE)

    client.chat.proposals.list("s-1", include_payload=True)
    assert dict(listing.calls.last.request.url.params) == {"include_payload": "true"}
    client.chat.proposals.list("s-1")
    assert listing.calls.last.request.url.params == httpx.QueryParams()
    card = client.chat.proposals.get("s-1", "p-1", include_payload=True)
    assert card.payload == {"smiles": "CCO"}
    assert dict(get.calls.last.request.url.params) == {"include_payload": "true"}

    new_card = client.chat.proposals.revise(
        "s-1", "p-1", payload={"smiles": "CCN"}, resource="cpu"
    )
    assert new_card.id == "p-2" and new_card.revised_from is not None
    assert json.loads(revise.calls.last.request.content) == {
        "payload": {"smiles": "CCN"},
        "resource": "cpu",
    }
    client.chat.proposals.revise("s-1", "p-1")
    assert json.loads(revise.calls.last.request.content) == {}

    rated = client.chat.proposals.feedback("s-1", "p-1", rating="useful")
    assert rated.feedback == {"rating": "useful"}
    assert json.loads(feedback.calls.last.request.content) == {"rating": "useful"}

    assert client.chat.proposals.claim_auto_summary("s-1", "p-1").auto_summary_claimed
    assert claim.called
    client.chat.proposals.release_auto_summary("s-1", "p-1")
    assert release.called


@respx.mock
def test_set_spend_cap() -> None:
    route = respx.put(f"{API}/chat/sessions/s-1/spend-cap").mock(
        return_value=httpx.Response(
            200,
            json={
                "spent_usd": 0.5,
                "held_usd": 0.0,
                "cap_usd": 5.0,
                "step_usd": 1.0,
                "choices_usd": [1.0, 2.0, 5.0],
            },
        )
    )
    client = CogniChem(access_token="jwt", base_url=BASE)
    cap = client.chat.set_spend_cap("s-1", 5.0)
    assert cap.cap_usd == 5.0 and cap.choices_usd == [1.0, 2.0, 5.0]
    assert json.loads(route.calls.last.request.content) == {"cap_usd": 5.0}


@respx.mock
def test_send_regenerate() -> None:
    route = respx.post(f"{API}/chat/sessions/s-1/turns").mock(
        return_value=httpx.Response(
            200, content=TURN, headers={"Content-Type": "text/event-stream"}
        )
    )
    client = CogniChem(access_token="jwt", base_url=BASE)
    result = client.chat.send("s-1", "Dock aspirin", regenerate=True)
    assert result.content == "Again."
    assert json.loads(route.calls.last.request.content)["regenerate"] is True
    client.chat.send("s-1", "Dock aspirin")
    assert "regenerate" not in json.loads(route.calls.last.request.content)


@respx.mock
async def test_async_brief_ledger_and_fork() -> None:
    respx.get(f"{API}/chat/sessions/s-1/brief").mock(
        return_value=httpx.Response(200, json=BRIEF)
    )
    respx.post(f"{API}/chat/sessions/s-1/ledger/sync").mock(
        return_value=httpx.Response(
            200,
            json={
                "runs": 0,
                "added": 0,
                "updated": 0,
                "remaining": 0,
                "failed": 0,
                "skipped": 0,
                "unreadable": 0,
            },
        )
    )
    respx.post(f"{API}/chat/sessions/s-1/fork").mock(
        return_value=httpx.Response(201, json={**SESSION, "id": "s-2"})
    )
    respx.post(f"{API}/chat/estimate").mock(
        return_value=httpx.Response(200, json=ESTIMATE)
    )
    async with AsyncCogniChem(access_token="jwt", base_url=BASE) as client:
        assert (await client.chat.brief.get("s-1")).version == 3
        assert (await client.chat.ledger.sync("s-1")).remaining == 0
        assert (await client.chat.sessions.fork("s-1", "m-1")).id == "s-2"
        assert (await client.chat.estimate_new("hi")).hold_usd == 0.02
