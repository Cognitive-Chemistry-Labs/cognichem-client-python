from __future__ import annotations

import json

import httpx
import pytest
import respx

from cognichem_client import AsyncCogniChem, CogniChem
from cognichem_client.errors import NotFoundError

BASE = "https://api.test.cognichem.com"
API = f"{BASE}/api/v1"


def _ref(model_id: str, name: str, visibility: str = "private") -> dict[str, object]:
    return {
        "model_id": model_id,
        "model_type": "mpnn",
        "name": name,
        "status": "ready",
        "visibility": visibility,
        "task": "regression",
        "unit": "kcal/mol",
    }


def _detail(model_id: str, name: str) -> dict[str, object]:
    return {
        **_ref(model_id, name),
        "state": "finished",
        "description": "Solvation",
        "tags": ["freesolv"],
        "config": {"epochs": 50},
        "history": [{"epoch": 1, "loss": 0.5}],
        "metrics_summary": {
            "test/r2": 0.9,
            "featurize_time": 1.5,
            "total_time": 20.0,
            "invalid_molecules": ["X"],
            "model_card": {"endpoint": "dG"},
        },
        "created_at": "2026-12-01T00:00:00Z",
    }


@respx.mock
def test_models_crud_and_public() -> None:
    listing = respx.get(f"{API}/user-models").mock(
        return_value=httpx.Response(
            200,
            json={
                "models": [{**_ref("mdl-1", "mine"), "tags": ["a"]}],
                "quota": {"used": 1, "limit": 10, "tier": 2},
            },
        )
    )
    get = respx.get(f"{API}/user-models/mdl-1").mock(
        return_value=httpx.Response(200, json=_detail("mdl-1", "mine"))
    )
    patch = respx.patch(f"{API}/user-models/mdl-1").mock(
        return_value=httpx.Response(200, json=_detail("mdl-1", "renamed"))
    )
    delete = respx.delete(f"{API}/user-models/mdl-1").mock(
        return_value=httpx.Response(200, json={"message": "Model deleted"})
    )
    publish = respx.post(f"{API}/user-models/mdl-1/publish").mock(
        return_value=httpx.Response(
            200,
            json={
                "dry_run": True,
                "source_model_id": "mdl-1",
                "public_model_id": None,
                "public_name": "Solvation",
                "model_type": "mpnn",
                "size_bytes": 1024,
            },
        )
    )
    public = respx.get(f"{API}/public-models").mock(
        return_value=httpx.Response(
            200, json={"models": [_ref("mdl-p", "Solvation", "public")]}
        )
    )
    public_get = respx.get(f"{API}/public-models/mdl-p").mock(
        return_value=httpx.Response(
            200,
            json={
                **_ref("mdl-p", "Solvation", "public"),
                "fold_metrics": {"test/r2": 0.88},
                "model_card": None,
            },
        )
    )
    retire = respx.post(f"{API}/public-models/mdl-p/retire").mock(
        return_value=httpx.Response(
            200,
            json={
                "model_id": "mdl-p",
                "model_type": "mpnn",
                "name": "Solvation",
                "retired_at": "2026-12-15T00:00:00Z",
            },
        )
    )
    client = CogniChem(api_key="k", base_url=BASE)

    models = client.models.list(model_type="mpnn", include_failed=True)
    assert models.models[0].model_id == "mdl-1"
    assert models.quota is not None and models.quota.limit == 10
    assert dict(listing.calls.last.request.url.params) == {
        "model_type": "mpnn",
        "include_failed": "true",
    }
    client.models.list()
    assert listing.calls.last.request.url.params == httpx.QueryParams()

    detail = client.models.get("mdl-1")
    assert detail.state == "finished" and detail.metrics_summary["test/r2"] == 0.9
    assert get.called

    updated = client.models.update("mdl-1", name="renamed", tags=[])
    assert updated.name == "renamed"
    assert json.loads(patch.calls.last.request.content) == {
        "name": "renamed",
        "tags": [],
    }

    assert client.models.delete("mdl-1").message == "Model deleted"
    assert delete.called

    preview = client.models.publish(
        "mdl-1", public_name="Solvation", description="FreeSolv (CC BY 4.0)"
    )
    assert preview.dry_run and preview.public_model_id is None
    assert json.loads(publish.calls.last.request.content) == {
        "public_name": "Solvation",
        "description": "FreeSolv (CC BY 4.0)",
        "attribution_confirmed": False,
        "dry_run": True,
    }
    assert "Idempotency-Key" in publish.calls.last.request.headers

    assert client.models.public.list(model_type="mpnn").models[0].name == "Solvation"
    assert dict(public.calls.last.request.url.params) == {"model_type": "mpnn"}
    assert client.models.public.get("mdl-p").fold_metrics["test/r2"] == 0.88
    assert public_get.called
    retired = client.models.public.retire("mdl-p", reason="superseded")
    assert retired.retired_at.startswith("2026-12-15")
    assert json.loads(retire.calls.last.request.content) == {"reason": "superseded"}


@respx.mock
def test_mpnn_shims_use_generic_routes_and_warn() -> None:
    old_public = respx.get(f"{API}/public-models/mpnn")
    old_user = respx.get(f"{API}/user-models/mpnn")
    old_delete = respx.delete(f"{API}/user-models/mpnn")
    respx.get(f"{API}/public-models").mock(
        return_value=httpx.Response(
            200,
            json={
                "models": [
                    _ref("mdl-b", "Zeta", "public"),
                    _ref("mdl-a", "Alpha", "public"),
                ]
            },
        )
    )
    respx.get(f"{API}/user-models").mock(
        return_value=httpx.Response(200, json={"models": [_ref("mdl-1", "mine")]})
    )
    respx.get(f"{API}/user-models/mdl-1").mock(
        return_value=httpx.Response(200, json=_detail("mdl-1", "mine"))
    )
    delete = respx.delete(f"{API}/user-models/mdl-1").mock(
        return_value=httpx.Response(200, json={"message": "deleted"})
    )
    client = CogniChem(api_key="k", base_url=BASE)
    mpnn = client.inference.models.mpnn

    with pytest.warns(DeprecationWarning, match="client.models"):
        public = mpnn.public()
    assert public["model_names"] == ["Alpha", "Zeta"]
    assert public["models"][0]["model_id"] == "mdl-b"

    with pytest.warns(DeprecationWarning):
        mine = mpnn.user()
    assert mine["model_names"] == ["mine"]

    with pytest.warns(DeprecationWarning):
        info = mpnn.user("mine")["model_info"]
    assert info["id"] == "mdl-1" and info["state"] == "finished"
    assert info["featurize_time"] == 1.5 and info["total_time"] == 20.0
    assert info["invalid_molecules"] == ["X"]
    assert info["model_card"] == {"endpoint": "dG"}
    assert info["summary"] == {"test/r2": 0.9}

    with pytest.warns(DeprecationWarning):
        assert mpnn.delete("mine").message == "deleted"
    assert delete.called

    with pytest.warns(DeprecationWarning), pytest.raises(NotFoundError):
        mpnn.user("missing")

    assert not (old_public.called or old_user.called or old_delete.called)


def _svg(svg: str | None = "<svg/>", error: str | None = None) -> dict[str, object]:
    return {"svg": svg, "error": error}


_PROPERTIES = {
    "formula": "C2H6O",
    "mw": 46.07,
    "monoisotopic_mass": 46.04,
    "clogp": -0.0014,
    "tpsa": 20.23,
    "hbd": 1,
    "hba": 1,
    "rotatable_bonds": 0,
    "aromatic_rings": 0,
    "heavy_atoms": 3,
    "formal_charge": 0,
    "qed": 0.41,
    "lipinski": {"pass": True, "violations": []},
    "veber": {"pass": True, "violations": []},
    "alerts": {"pains": [], "brenk": []},
    "stereo": {
        "stereocenters": {"defined": 0, "undefined": 0},
        "double_bonds": {"defined": 0, "undefined": 0},
    },
    "inchi_key": "LFQSCWFLJHTTHZ-UHFFFAOYSA-N",
    "ms": {
        "adducts": [{"adduct": "[M+H]+", "charge": 1, "mz": 47.05}],
        "isotopes": [{"mass": 46.04, "relative": 100.0}],
    },
}


@respx.mock
def test_molecules_depict_and_describe() -> None:
    depict = respx.post(f"{API}/depict").mock(
        return_value=httpx.Response(
            200, json={"items": [_svg(), _svg(None, "unparseable")]}
        )
    )
    reactions = respx.post(f"{API}/depict/reactions").mock(
        return_value=httpx.Response(200, json={"items": [_svg()]})
    )
    explanation = respx.post(f"{API}/depict/explanations").mock(
        return_value=httpx.Response(
            200,
            json={
                "svg": "<svg/>",
                "palette": {"negative": "#00f", "neutral": "#ccc", "positive": "#f80"},
                "minimum": -0.2,
                "maximum": 0.5,
                "limit": 0.5,
            },
        )
    )
    describe = respx.post(f"{API}/describe").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {"properties": _PROPERTIES},
                    {"properties": None, "error": "unparseable"},
                ]
            },
        )
    )
    client = CogniChem(api_key="k", base_url=BASE)

    drawn = client.molecules.depict(["CCO", "x"], theme="dark", width=200)
    assert drawn.items[0].svg == "<svg/>" and drawn.items[1].error == "unparseable"
    assert json.loads(depict.calls.last.request.content) == {
        "smiles": ["CCO", "x"],
        "width": 200,
        "theme": "dark",
    }

    client.molecules.depict_reactions("CC>>CCO")
    assert json.loads(reactions.calls.last.request.content) == {
        "reactions": ["CC>>CCO"]
    }

    figure = client.molecules.depict_explanation("CCO", [0.1, -0.2, 0.5])
    assert figure.limit == 0.5 and figure.palette.positive == "#f80"
    assert json.loads(explanation.calls.last.request.content) == {
        "input_data": "CCO",
        "input_format": "smiles",
        "atom_values": [0.1, -0.2, 0.5],
        "annotate_values": False,
    }

    described = client.molecules.describe(["CCO", "x"])
    props = described.items[0].properties
    assert props is not None
    assert props.lipinski.passes and props.formula == "C2H6O"
    assert props.ms is not None and props.ms.adducts[0].mz == 47.05
    assert described.items[1].error == "unparseable"
    assert json.loads(describe.calls.last.request.content) == {"smiles": ["CCO", "x"]}


@respx.mock
async def test_async_models_and_molecules() -> None:
    respx.get(f"{API}/user-models").mock(
        return_value=httpx.Response(200, json={"models": [_ref("mdl-1", "mine")]})
    )
    respx.delete(f"{API}/user-models/mdl-1").mock(
        return_value=httpx.Response(200, json={"message": "deleted"})
    )
    respx.post(f"{API}/describe").mock(
        return_value=httpx.Response(200, json={"items": [{"properties": _PROPERTIES}]})
    )
    client = AsyncCogniChem(api_key="k", base_url=BASE)

    models = await client.models.list()
    assert models.models[0].name == "mine"
    with pytest.warns(DeprecationWarning):
        result = await client.inference.models.mpnn.delete("mine")
    assert result.message == "deleted"
    described = await client.molecules.describe("CCO")
    assert described.items[0].properties is not None
