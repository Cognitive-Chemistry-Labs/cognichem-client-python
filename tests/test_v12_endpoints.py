"""Endpoints and options added in 1.2.0 (outside chat and saved models)."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from cognichem_client import AsyncCogniChem, CogniChem
from cognichem_client.errors import PaymentRequiredError, raise_for_problem

BASE = "https://api.test.cognichem.com"
API = f"{BASE}/api/v1"

_TOKENS = {
    "access_token": "jwt-new",
    "refresh_token": "refresh-new",
    "token_type": "bearer",
    "expires_in": 3600,
    "expires_at": 9999999999,
}
_LEGAL = {
    "accepted": False,
    "enforced": True,
    "required": [
        {"document": "terms", "version": "2"},
        {"document": "privacy", "version": "2"},
    ],
    "missing": [{"document": "terms", "version": "2"}],
}
_ARTIFACT = {"id": "art-1", "manifest": {"ports": {}}, "name": "ligand.sdf"}


def _lookup() -> dict[str, object]:
    return {
        "results": [
            {
                "source": "src",
                "operation": "op",
                "status": "found",
                "license": "CC0",
                "data": {},
            }
        ],
        "attribution": "Data from src",
    }


@respx.mock
def test_refresh_posts_json_body_and_stores_token() -> None:
    post = respx.post(f"{API}/auth/refresh").mock(
        return_value=httpx.Response(200, json=_TOKENS)
    )
    deprecated_get = respx.get(f"{API}/auth/refresh")
    check = respx.get(f"{API}/auth/check").mock(
        return_value=httpx.Response(200, json={"message": "ok"})
    )
    client = CogniChem(access_token="jwt-old", base_url=BASE)

    tokens = client.auth.refresh("refresh-old")
    assert tokens.access_token == "jwt-new"
    request = post.calls.last.request
    assert json.loads(request.content) == {"refresh_token": "refresh-old"}
    assert "refresh_token" not in str(request.url)
    assert not deprecated_get.called
    client.auth.check()
    assert check.calls.last.request.headers["Authorization"] == "Bearer jwt-new"


@respx.mock
def test_legal_status_and_accept() -> None:
    status = respx.get(f"{API}/auth/legal").mock(
        return_value=httpx.Response(200, json=_LEGAL)
    )
    accept = respx.post(f"{API}/auth/legal/accept").mock(
        return_value=httpx.Response(
            200, json={**_LEGAL, "accepted": True, "missing": []}
        )
    )
    client = CogniChem(api_key="k", access_token="jwt", base_url=BASE)

    legal = client.auth.legal()
    assert legal.enforced and legal.missing[0].document == "terms"
    assert status.calls.last.request.headers["Authorization"] == "Bearer jwt"
    accepted = client.auth.accept_legal(terms_version="2", privacy_version="2")
    assert accepted.accepted
    assert json.loads(accept.calls.last.request.content) == {
        "terms_version": "2",
        "privacy_version": "2",
    }


@respx.mock
def test_job_digest() -> None:
    route = respx.get(f"{API}/jobs/digest").mock(
        return_value=httpx.Response(
            200,
            json={
                "process_id": "job-1",
                "job_type": "autodockvina",
                "artifact_id": "art-1",
                "dedicated": True,
                "summary": [
                    {
                        "key": "best",
                        "label": "Best score",
                        "value": -9.1,
                        "unit": "kcal/mol",
                    }
                ],
                "tables": [
                    {
                        "key": "poses",
                        "title": "Top poses",
                        "columns": [{"key": "score", "label": "Score"}],
                        "rows": [{"values": {"score": -9.1}, "smiles": "CCO"}],
                        "total": 9,
                        "better": "lower",
                    }
                ],
                "notes": [],
                "verdict": {"status": "pass", "reason": "Ran", "basis": "Exit 0"},
            },
        )
    )
    client = CogniChem(api_key="k", base_url=BASE)
    digest = client.jobs.digest("job-1")
    assert dict(route.calls.last.request.url.params) == {"process_id": "job-1"}
    assert digest.summary[0].value == -9.1
    assert digest.tables[0].rows[0].values["score"] == -9.1
    assert digest.verdict is not None and digest.verdict.status == "pass"


@respx.mock
def test_artifact_search_files_pin_links_impact_bulk_delete() -> None:
    listing = respx.get(f"{API}/artifacts").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {
                        "artifact_id": "art-1",
                        "port": "molecules",
                        "data_kind": "molecule_set",
                        "data_format": "sdf",
                        "pinned_at": "2026-12-15T00:00:00Z",
                        "name": "ligand.sdf",
                    }
                ],
                "total": 1,
            },
        )
    )
    files = respx.get(f"{API}/artifacts/art-1/files").mock(
        return_value=httpx.Response(
            200,
            json={
                "files": [{"path": "poses/1.sdf", "size_bytes": 10}],
                "file_count": 3,
                "total_bytes": 30,
                "truncated": False,
                "prefix": "poses/",
                "matched_count": 1,
            },
        )
    )
    download = respx.get(f"{API}/artifacts/art-1/download").mock(
        return_value=httpx.Response(200, content=b"SDF")
    )
    pin = respx.put(f"{API}/artifacts/art-1/pin").mock(
        return_value=httpx.Response(
            200,
            json={"id": "art-1", "pinned": True, "pinned_at": "t", "pinned_parents": 1},
        )
    )
    unpin = respx.delete(f"{API}/artifacts/art-1/pin").mock(
        return_value=httpx.Response(
            200, json={"id": "art-1", "pinned": False, "expires_at": "later"}
        )
    )
    link = respx.post(f"{API}/artifacts/art-1/download-link").mock(
        return_value=httpx.Response(
            200,
            json={
                "url": "https://dl/x",
                "expires_at": "soon",
                "filename": "result.zip",
                "size_bytes": 5,
            },
        )
    )
    impact = respx.get(f"{API}/artifacts/impact").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {
                        "artifact_id": "art-1",
                        "derived": ["art-2"],
                        "models": [{"id": "mdl-1", "model_type": "mpnn"}],
                    }
                ]
            },
        )
    )
    bulk = respx.post(f"{API}/artifacts/bulk-delete").mock(
        return_value=httpx.Response(
            200,
            json={
                "deleted": ["art-1", "art-2"],
                "not_found": ["art-9"],
                "failed": [{"artifact_id": "art-3", "detail": "busy"}],
            },
        )
    )
    client = CogniChem(api_key="k", base_url=BASE)

    page = client.artifacts.list(q="ligand", source="upload", sort="expiring")
    assert page.total == 1 and page.items[0].pinned_at is not None
    assert dict(listing.calls.last.request.url.params) == {
        "q": "ligand",
        "source": "upload",
        "sort": "expiring",
    }

    listed = client.artifacts.files("art-1", prefix="poses/")
    assert listed.files[0].path == "poses/1.sdf"
    assert dict(files.calls.last.request.url.params) == {"prefix": "poses/"}
    body = client.artifacts.download("art-1", path="poses/1.sdf")
    assert body.content == b"SDF"
    assert dict(download.calls.last.request.url.params) == {"path": "poses/1.sdf"}

    assert client.artifacts.pin("art-1").pinned_parents == 1
    assert pin.called
    assert client.artifacts.unpin("art-1").pinned is False
    assert unpin.called
    assert client.artifacts.download_link("art-1").url == "https://dl/x"
    assert link.called

    report = client.artifacts.impact(["art-1", "art-2"])
    assert report.items[0].models[0].id == "mdl-1"
    assert impact.calls.last.request.url.params.get_list("ids") == ["art-1", "art-2"]

    result = client.artifacts.delete_many(["art-1", "art-9", "art-3"])
    assert result.failed[0].detail == "busy"
    assert json.loads(bulk.calls.last.request.content) == {
        "artifact_ids": ["art-1", "art-9", "art-3"]
    }
    assert "Idempotency-Key" in bulk.calls.last.request.headers


@respx.mock
def test_upload_links_use_token_not_api_key(tmp_path) -> None:  # type: ignore[no-untyped-def]
    create = respx.post(f"{API}/artifact-uploads/links").mock(
        return_value=httpx.Response(
            201,
            json={
                "upload_id": "upl-1",
                "token": "tok",
                "page_url": "https://app/upload#tok",
                "upload_url": f"{API}/artifact-uploads",
                "curl": "curl -T file ...",
                "data_kind": "molecule_set",
                "data_format": "sdf",
                "max_bytes": 1000,
                "expires_at": "soon",
            },
        )
    )
    status = respx.get(f"{API}/artifact-uploads/links/upl-1").mock(
        return_value=httpx.Response(
            200,
            json={"upload_id": "upl-1", "status": "uploaded", "artifact": _ARTIFACT},
        )
    )
    info = respx.get(f"{API}/artifact-uploads/link").mock(
        return_value=httpx.Response(
            200,
            json={
                "data_kind": "molecule_set",
                "data_format": "sdf",
                "max_bytes": 1000,
                "expires_at": "soon",
                "used": False,
            },
        )
    )
    put = respx.put(f"{API}/artifact-uploads").mock(
        return_value=httpx.Response(201, json=_ARTIFACT)
    )
    client = CogniChem(api_key="k", base_url=BASE)

    link = client.artifacts.upload_links.create(
        data_kind="molecule_set", data_format="sdf"
    )
    assert link.token == "tok"
    assert json.loads(create.calls.last.request.content) == {
        "data_kind": "molecule_set",
        "data_format": "sdf",
    }
    assert create.calls.last.request.headers["X-Api-Key"] == "k"
    uploaded = client.artifacts.upload_links.status("upl-1")
    assert uploaded.artifact is not None and uploaded.artifact.id == "art-1"
    assert status.called

    assert client.artifacts.upload_links.info("tok").used is False
    info_headers = info.calls.last.request.headers
    assert info_headers["X-Upload-Token"] == "tok"
    assert "X-Api-Key" not in info_headers and "Authorization" not in info_headers

    path = tmp_path / "ligand.sdf"
    path.write_bytes(b"MOL")
    artifact = client.artifacts.upload_links.upload("tok", path)
    assert artifact.name == "ligand.sdf"
    request = put.calls.last.request
    assert request.content == b"MOL"
    assert request.headers["X-Upload-Token"] == "tok"
    assert request.headers["X-Upload-Filename"] == "ligand.sdf"
    assert "X-Api-Key" not in request.headers

    client.artifacts.upload_links.upload("tok", b"MOL", filename="lígand.sdf")
    assert (
        put.calls.last.request.headers["X-Upload-Filename"] == "UTF-8''l%C3%ADgand.sdf"
    )


@respx.mock
def test_lookup_flags_and_new_sources() -> None:
    chembl = respx.post(f"{API}/lookup/chembl").mock(
        return_value=httpx.Response(200, json=_lookup())
    )
    uniprot = respx.post(f"{API}/lookup/uniprot").mock(
        return_value=httpx.Response(200, json=_lookup())
    )
    crystals = respx.post(f"{API}/lookup/crystals").mock(
        return_value=httpx.Response(200, json=_lookup())
    )
    literature = respx.post(f"{API}/lookup/literature").mock(
        return_value=httpx.Response(200, json=_lookup())
    )
    alphafold = respx.post(f"{API}/lookup/alphafold").mock(
        return_value=httpx.Response(200, json=_lookup())
    )
    client = CogniChem(api_key="k", base_url=BASE)

    client.lookup.chembl(
        "target_activities",
        ["CHEMBL203"],
        include_non_pchembl=True,
        standard_type="IC50",
    )
    assert json.loads(chembl.calls.last.request.content) == {
        "operation": "target_activities",
        "queries": ["CHEMBL203"],
        "include_non_pchembl": True,
        "standard_type": "IC50",
    }
    client.lookup.chembl("molecule", ["aspirin"])
    assert json.loads(chembl.calls.last.request.content) == {
        "operation": "molecule",
        "queries": ["aspirin"],
    }

    client.lookup.uniprot("search", ["EGFR"], reviewed_only=False)
    assert json.loads(uniprot.calls.last.request.content) == {
        "operation": "search",
        "queries": ["EGFR"],
        "reviewed_only": False,
    }
    client.lookup.uniprot("sequence", ["P00533"])
    assert json.loads(uniprot.calls.last.request.content) == {
        "operation": "sequence",
        "queries": ["P00533"],
    }

    client.lookup.crystals("formula", ["GaN"], sources=["cod"], space_group=186)
    assert json.loads(crystals.calls.last.request.content) == {
        "operation": "formula",
        "queries": ["GaN"],
        "sources": ["cod"],
        "space_group": 186,
    }
    client.lookup.literature("search", "kinase inhibitors", limit=3)
    assert json.loads(literature.calls.last.request.content) == {
        "operation": "search",
        "queries": ["kinase inhibitors"],
        "limit": 3,
    }
    result = client.lookup.alphafold(["P00533"])
    assert result.attribution == "Data from src"
    assert json.loads(alphafold.calls.last.request.content) == {
        "operation": "entry",
        "queries": ["P00533"],
    }


@respx.mock
def test_templates_family_and_index() -> None:
    templates = respx.get(f"{API}/workflows/templates").mock(
        return_value=httpx.Response(
            200,
            json={
                "templates": [
                    {
                        "id": "dock",
                        "name": "SMILES → dock",
                        "summary": "s",
                        "complexity": "basic",
                        "title": "Dock a ligand",
                        "family": "docking",
                    }
                ]
            },
        )
    )
    index = respx.get(f"{API}/workflows/templates/index").mock(
        return_value=httpx.Response(
            200,
            json={
                "templates": [
                    {
                        "id": "dock",
                        "title": "Dock a ligand",
                        "family": "docking",
                        "job_types": ["conformer-ensemble", "autodockvina"],
                    }
                ]
            },
        )
    )
    client = CogniChem(api_key="k", base_url=BASE)

    summaries = client.workflows.templates(family="docking")
    assert summaries[0].family == "docking" and summaries[0].title == "Dock a ligand"
    assert dict(templates.calls.last.request.url.params) == {"family": "docking"}
    entries = client.workflows.template_index()
    assert entries[0].job_types[-1] == "autodockvina"
    assert index.calls.last.request.url.params == httpx.QueryParams()


@respx.mock
def test_api_key_caps_and_clearing_limits() -> None:
    key = {
        "id": "550e8400-e29b-41d4-a716-446655440000",
        "name": "CI",
        "created_at": "2026-12-01T00:00:00Z",
        "kind": "api_key",
        "inference_monthly_cap": 500,
        "inference_used": 12,
    }
    create = respx.post(f"{API}/auth/api-keys").mock(
        return_value=httpx.Response(201, json={**key, "api_key": "secret"})
    )
    patch = respx.patch(f"{API}/auth/api-keys/{key['id']}").mock(
        return_value=httpx.Response(200, json=key)
    )
    client = CogniChem(access_token="jwt", base_url=BASE)

    created = client.api_keys.create(
        "CI", inference_monthly_cap=500, utils_monthly_cap=1000
    )
    assert created.inference_monthly_cap == 500 and created.inference_used == 12
    assert json.loads(create.calls.last.request.content) == {
        "name": "CI",
        "inference_monthly_cap": 500,
        "utils_monthly_cap": 1000,
    }

    client.api_keys.update(key["id"], utils_monthly_cap=None, spend_ceiling_usd=25.0)
    assert json.loads(patch.calls.last.request.content) == {
        "spend_ceiling_usd": 25.0,
        "utils_monthly_cap": None,
    }
    client.api_keys.update(key["id"], name="CI-2")
    assert json.loads(patch.calls.last.request.content) == {"name": "CI-2"}
    with pytest.raises(ValueError):
        client.api_keys.update(key["id"])


def test_problem_hint_help_url_and_shortfall() -> None:
    with pytest.raises(PaymentRequiredError) as excinfo:
        raise_for_problem(
            402,
            {
                "type": "https://api.cognichem.com/api/v1/problems/insufficient-funds",
                "title": "Insufficient funds",
                "detail": "Wallet balance is too low",
                "hint": "Add funds, then submit again.",
                "help_url": "https://cognichem.com/billing",
                "shortfall_usd": 4.25,
            },
        )
    err = excinfo.value
    assert err.code == "insufficient-funds"
    assert err.hint == "Add funds, then submit again."
    assert err.help_url == "https://cognichem.com/billing"
    assert err.shortfall_usd == 4.25

    with pytest.raises(PaymentRequiredError) as plain:
        raise_for_problem(402, {"detail": "no", "shortfall_usd": True})
    assert plain.value.hint is None and plain.value.shortfall_usd is None


@respx.mock
async def test_async_refresh_digest_and_pin() -> None:
    post = respx.post(f"{API}/auth/refresh").mock(
        return_value=httpx.Response(200, json=_TOKENS)
    )
    respx.get(f"{API}/jobs/digest").mock(
        return_value=httpx.Response(
            200,
            json={
                "process_id": "job-1",
                "job_type": "gnina",
                "artifact_id": "art-1",
                "dedicated": False,
            },
        )
    )
    respx.put(f"{API}/artifacts/art-1/pin").mock(
        return_value=httpx.Response(200, json={"id": "art-1", "pinned": True})
    )
    client = AsyncCogniChem(access_token="jwt", base_url=BASE)

    await client.auth.refresh("r")
    assert json.loads(post.calls.last.request.content) == {"refresh_token": "r"}
    assert (await client.jobs.digest("job-1")).dedicated is False
    assert (await client.artifacts.pin("art-1")).pinned
