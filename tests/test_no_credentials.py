"""Clients built without credentials (1.2.1): public routes work, others 401."""

from __future__ import annotations

import httpx
import pytest
import respx

from cognichem_client import AsyncCogniChem, CogniChem
from cognichem_client._http import _BaseHttp
from cognichem_client.constants import DEFAULT_BASE_URL
from cognichem_client.errors import AuthenticationError

BASE = "https://api.test.cognichem.com"
API = f"{BASE}/api/v1"

_ENV_VARS = ("COGNICHEM_API_KEY", "COGNICHEM_ACCESS_TOKEN", "COGNICHEM_BASE_URL")
_AUTH_HEADERS = ("X-Api-Key", "Authorization")
_TOKENS = {
    "access_token": "jwt-access",
    "refresh_token": "jwt-refresh",
    "token_type": "bearer",
    "expires_in": 3600,
    "expires_at": 9999999999,
}
_UNAUTHORIZED = {
    "type": "/api/v1/problems/http-401",
    "title": "Unauthorized",
    "status": 401,
    "detail": "Not authenticated",
}
_LINK_INFO = {
    "data_kind": "molecule_set",
    "data_format": "sdf",
    "max_bytes": 1000,
    "expires_at": "soon",
    "used": False,
}
_ARTIFACT = {"id": "art-1", "manifest": {"ports": {}}, "name": "ligand.sdf"}


def _assert_no_auth(request: httpx.Request) -> None:
    for name in _AUTH_HEADERS:
        assert name not in request.headers, name


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _ENV_VARS:
        monkeypatch.delenv(name, raising=False)


# --- construction -----------------------------------------------------------


def test_construct_without_credentials() -> None:
    client = CogniChem()
    assert client._http.api_key is None
    assert client._http.access_token is None
    assert client._http.base_url == DEFAULT_BASE_URL


def test_from_env_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    client = CogniChem.from_env()
    assert client._http.api_key is None
    assert client._http.access_token is None


def test_from_env_empty_vars_count_as_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in _ENV_VARS:
        monkeypatch.setenv(name, "")
    client = CogniChem.from_env()
    assert client._http.api_key is None
    assert client._http.access_token is None
    assert client._http.base_url == DEFAULT_BASE_URL


async def test_async_construct_without_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_env(monkeypatch)
    for client in (AsyncCogniChem(), AsyncCogniChem.from_env()):
        assert client._http.api_key is None
        assert client._http.access_token is None
        await client.aclose()


# --- header precedence (unchanged) ------------------------------------------


@pytest.mark.parametrize(
    ("api_key", "access_token", "prefer_bearer", "expected"),
    [
        (None, None, False, {}),
        (None, None, True, {}),
        ("k", None, False, {"X-Api-Key": "k"}),
        ("k", None, True, {"X-Api-Key": "k"}),
        (None, "t", False, {"Authorization": "Bearer t"}),
        (None, "t", True, {"Authorization": "Bearer t"}),
        ("k", "t", False, {"X-Api-Key": "k"}),
        ("k", "t", True, {"Authorization": "Bearer t"}),
    ],
)
def test_auth_header_precedence(
    api_key: str | None,
    access_token: str | None,
    prefer_bearer: bool,
    expected: dict[str, str],
) -> None:
    http = _BaseHttp(api_key=api_key, access_token=access_token)
    headers = http._headers(content_type=None, prefer_bearer=prefer_bearer)
    assert headers == expected


# --- sync --------------------------------------------------------------------


@respx.mock
def test_login_email_then_bearer() -> None:
    login = respx.post(f"{API}/auth/login-email").mock(
        return_value=httpx.Response(200, json=_TOKENS)
    )
    check = respx.get(f"{API}/auth/check").mock(
        return_value=httpx.Response(200, json={"message": "You are authenticated!"})
    )
    client = CogniChem(base_url=BASE)

    tokens = client.auth.login_email("user@example.com", "secret")

    assert tokens.access_token == "jwt-access"
    _assert_no_auth(login.calls.last.request)
    assert client._http.access_token == "jwt-access"
    assert client.auth.check().message == "You are authenticated!"
    request = check.calls.last.request
    assert request.headers["Authorization"] == "Bearer jwt-access"
    assert "X-Api-Key" not in request.headers


@respx.mock
def test_refresh_without_credentials_stores_token() -> None:
    refresh = respx.post(f"{API}/auth/refresh").mock(
        return_value=httpx.Response(200, json=_TOKENS)
    )
    wallet = respx.get(f"{API}/wallet").mock(
        return_value=httpx.Response(200, json={"balance": 5.0, "active_reserved": 0})
    )
    client = CogniChem(base_url=BASE)

    client.auth.refresh("jwt-refresh")

    _assert_no_auth(refresh.calls.last.request)
    assert client.wallet.balance().balance == 5.0
    assert wallet.calls.last.request.headers["Authorization"] == "Bearer jwt-access"


@respx.mock
def test_authenticated_route_without_credentials_raises_401() -> None:
    wallet = respx.get(f"{API}/wallet").mock(
        return_value=httpx.Response(401, json=_UNAUTHORIZED)
    )
    client = CogniChem(base_url=BASE)

    with pytest.raises(AuthenticationError, match="Not authenticated"):
        client.wallet.balance()

    _assert_no_auth(wallet.calls.last.request)


@respx.mock
def test_health_without_credentials() -> None:
    health = respx.get(f"{BASE}/health").mock(
        return_value=httpx.Response(200, json={"status": "ok"})
    )
    client = CogniChem(base_url=BASE)

    assert client.health().status == "ok"
    _assert_no_auth(health.calls.last.request)


@respx.mock
def test_upload_links_without_credentials() -> None:
    info = respx.get(f"{API}/artifact-uploads/link").mock(
        return_value=httpx.Response(200, json=_LINK_INFO)
    )
    put = respx.put(f"{API}/artifact-uploads").mock(
        return_value=httpx.Response(201, json=_ARTIFACT)
    )
    client = CogniChem(base_url=BASE)

    assert client.artifacts.upload_links.info("tok").used is False
    artifact = client.artifacts.upload_links.upload(
        "tok", b"MOL", filename="ligand.sdf"
    )

    assert artifact.id == "art-1"
    for route in (info, put):
        request = route.calls.last.request
        assert request.headers["X-Upload-Token"] == "tok"
        _assert_no_auth(request)
    assert put.calls.last.request.content == b"MOL"


# --- async -------------------------------------------------------------------


@respx.mock
async def test_async_login_email_then_bearer() -> None:
    login = respx.post(f"{API}/auth/login-email").mock(
        return_value=httpx.Response(200, json=_TOKENS)
    )
    check = respx.get(f"{API}/auth/check").mock(
        return_value=httpx.Response(200, json={"message": "You are authenticated!"})
    )
    async with AsyncCogniChem(base_url=BASE) as client:
        tokens = await client.auth.login_email("user@example.com", "secret")
        assert tokens.access_token == "jwt-access"
        assert (await client.auth.check()).message == "You are authenticated!"

    _assert_no_auth(login.calls.last.request)
    request = check.calls.last.request
    assert request.headers["Authorization"] == "Bearer jwt-access"
    assert "X-Api-Key" not in request.headers


@respx.mock
async def test_async_refresh_without_credentials_stores_token() -> None:
    refresh = respx.post(f"{API}/auth/refresh").mock(
        return_value=httpx.Response(200, json=_TOKENS)
    )
    wallet = respx.get(f"{API}/wallet").mock(
        return_value=httpx.Response(200, json={"balance": 5.0, "active_reserved": 0})
    )
    async with AsyncCogniChem(base_url=BASE) as client:
        await client.auth.refresh("jwt-refresh")
        assert (await client.wallet.balance()).balance == 5.0

    _assert_no_auth(refresh.calls.last.request)
    assert wallet.calls.last.request.headers["Authorization"] == "Bearer jwt-access"


@respx.mock
async def test_async_authenticated_route_without_credentials_raises_401() -> None:
    wallet = respx.get(f"{API}/wallet").mock(
        return_value=httpx.Response(401, json=_UNAUTHORIZED)
    )
    async with AsyncCogniChem(base_url=BASE) as client:
        with pytest.raises(AuthenticationError, match="Not authenticated"):
            await client.wallet.balance()

    _assert_no_auth(wallet.calls.last.request)


@respx.mock
async def test_async_upload_links_without_credentials() -> None:
    info = respx.get(f"{API}/artifact-uploads/link").mock(
        return_value=httpx.Response(200, json=_LINK_INFO)
    )
    put = respx.put(f"{API}/artifact-uploads").mock(
        return_value=httpx.Response(201, json=_ARTIFACT)
    )
    async with AsyncCogniChem(base_url=BASE) as client:
        assert (await client.artifacts.upload_links.info("tok")).used is False
        artifact = await client.artifacts.upload_links.upload(
            "tok", b"MOL", filename="ligand.sdf"
        )

    assert artifact.id == "art-1"
    for route in (info, put):
        request = route.calls.last.request
        assert request.headers["X-Upload-Token"] == "tok"
        _assert_no_auth(request)
    assert put.calls.last.request.content == b"MOL"
