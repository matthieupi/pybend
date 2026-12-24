"""test_generate — verify stock extraction policy via pytest fixtures.

generation(fresh_matrix, memory_storage) yields (Prospect, calls) with
synthetic inference and no CREATE. client(generation, monkeypatch) yields
a direct HTTP client. Submit text or objects to GENERATE over Python, HTTP
or Matrix; inspect the answer, denial and recorded calls without providers.
Run: python -m pytest -q src/n3tx_agents/tests/test_generate.py"""

import json

import pytest
from fastapi.testclient import TestClient

from n3tx_actors import TX
from n3tx_actors.models.actor_model import ActorModel
from n3tx_core import config
from n3tx_core.api.backend import FastAPIBackend
from n3tx_core.api.routes_fastapi import router
from n3tx_core.authorize import (
    ANYONE, AUTHENTICATED, NEVER, auth, create_token,
)
from n3tx_core.models.ref import public_id_url
from n3tx_core.utils.registrar import register_model


def expected_prompt(cls, instructions=""):
    """Keep the exact extraction text and instruction boundary under test."""
    # 0. Reproduce the native extraction contract.
    return (
        f"{cls.ctx()}\n\n"
        "Extract one Prospect from the supplied data.\n"
        "If tools can provide external missing information "
        "(search the web, adjacent records, etc) use them appropriately\n"
        "Never invent information. Return null if insufficient.\n"
        f"{instructions}"
    )


@pytest.fixture
def generation(fresh_matrix, memory_storage):
    """Allow inference but deny CREATE on the disposable model."""
    # 0. Declare a provider-free target with isolated inference evidence.
    calls = []

    class Prospect(ActorModel, auto_register=False):
        """Synthetic extraction target."""

        __tablename__ = "prospects"
        __storable__ = True
        __agent__ = True
        __access__ = {"AGENTIC": AUTHENTICATED, "create": NEVER}
        name: str

        @classmethod
        async def run(cls, **kwargs):
            """Treat an empty object as insufficient evidence."""
            # 0. Record admitted inference without calling a provider.
            calls.append(kwargs)
            answer = None if kwargs["task"] == "{}" else cls(name="Ada")
            return {"answer": answer}
    # 1. Register disposable state and forbid implicit persistence.
    register_model(Prospect, storage=memory_storage)
    fresh_matrix.register(Prospect)
    yield Prospect, calls
    assert Prospect.list() == []


@pytest.fixture
def client(generation, monkeypatch):
    """Expose the disposable model through generated direct routes."""
    # 0. Isolate authentication and generated routing.
    monkeypatch.setattr(config, "DEBUG", False)
    monkeypatch.setattr(
        auth, "_jwt_secret", "synthetic-generate-test-secret-only"
    )
    monkeypatch.setattr(router, "routes", [])
    backend = FastAPIBackend(name="Generate", version="1", description="Test")
    backend.register_routes({})
    with TestClient(backend.app) as http:
        yield http


@pytest.mark.asyncio
async def test_generate_python(generation):
    """Return the typed answer or None without requiring CREATE."""
    # 0. Exercise typed and insufficient-evidence results.
    model, _ = generation
    user = {"user_id": 7, "role": "user"}
    answer = await model.GENERATE("Ada", user=user)
    assert isinstance(answer, model)
    assert answer.name == "Ada"
    assert await model.GENERATE({}, user=user) is None


def test_generate_http_schema_and_defaults(client, generation):
    """Check schema, caller injection and omitted HTTP options."""
    # 0. Inspect the generated action contract.
    model, calls = generation
    method = client.get("/Prospect").json()["methods"]["GENERATE"]
    assert method["route"] == "/generate"
    assert set(method["parameters"]) == {
        "data", "instructions", "tools", "scope",
    }
    assert method["parameters"]["scope"]["type"] == "string"
    assert method["required"] == ["data"]
    model_type, empty = method["returns"]["anyOf"]
    assert model_type["$ref"] == "#/$defs/Prospect"
    assert empty == {"type": "null"}
    # 1. Reject anonymous and incomplete requests before inference.
    path = "/prospects/generate"
    headers = {"x-access-token": create_token(7, "ada@example.test", "user")}
    body = {"data": "Ada", "user": {"user_id": 99}}
    assert client.post(path, json=body).status_code == 403
    assert client.post(path, headers=headers, json={}).status_code == 400
    assert not calls
    # 2. Preserve default options and authenticated caller injection.
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Ada"
    call, = calls
    assert call["user"]["user_id"] == 7
    assert call["task"] in ("Ada", json.dumps("Ada"))
    assert call["scope"] is None
    assert call["tools"] == []
    assert call["prompt"] == expected_prompt(model)

    response = client.post(path, headers=headers, json={"data": {}})
    assert response.status_code == 200, response.text
    assert response.json() is None


@pytest.mark.asyncio
async def test_generate_tx_defaults(fresh_matrix, generation):
    """Require data but allow omitted TX options."""
    # 0. Reject incomplete commands without invoking inference.
    model, calls = generation
    meta = {"user": {"user_id": 7, "role": "user"}}
    missing = await fresh_matrix.request(
        TX("GENERATE", "test", model.addr, {}, meta)
    )
    assert missing.is_error
    assert not calls
    # 1. Preserve omitted options and insufficient-evidence replies.
    body = {"data": "Ada"}
    reply = await fresh_matrix.request(
        TX("GENERATE", "test", model.addr, body, meta)
    )
    assert not reply.is_error, reply.data
    assert reply.data["name"] == "Ada"
    call, = calls
    assert call["scope"] is None
    assert call["tools"] == []
    assert call["prompt"] == expected_prompt(model)

    reply = await fresh_matrix.request(
        TX("GENERATE", "test", model.addr, {"data": {}}, meta)
    )
    assert not reply.is_error, reply.data
    assert reply.data == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("transport", ["http", "tx"])
@pytest.mark.parametrize(
    ("access", "authenticated", "allowed"),
    [
        pytest.param({"*": NEVER}, True, False, id="wildcard-deny"),
        pytest.param(
            {"*": NEVER, "GENERATE": AUTHENTICATED},
            True, True, id="exact-allow",
        ),
        pytest.param({"*": ANYONE}, True, True, id="wildcard-allow"),
        pytest.param({"*": ANYONE}, False, False, id="anonymous-deny"),
    ],
)
async def test_generate_model_access(
    transport, access, authenticated, allowed, client, generation, monkeypatch,
):
    """Honor model action policy without relaxing required caller identity."""
    # 0. Keep AGENTIC admitted so only GENERATE policy controls this boundary.
    model, calls = generation
    monkeypatch.setattr(
        model, "__access__",
        {"AGENTIC": ANYONE, "create": NEVER, **access},
    )
    user = {"user_id": 7, "role": "user"} if authenticated else {}
    body = {"data": "Ada", "user": {"user_id": 99, "role": "admin"}}
    # 1. Attempt the same action through trusted transport caller injection.
    if transport == "http":
        headers = {}
        if authenticated:
            token = create_token(7, "ada@example.test", "user")
            headers["x-access-token"] = token
        response = client.post(
            "/prospects/generate", headers=headers, json=body,
        )
        assert response.status_code == (200 if allowed else 403), response.text
        result = response.json()
    else:
        reply = await model.root().request(
            TX("GENERATE", "test", model.addr, body, {"user": user}),
        )
        assert reply.is_error is not allowed, reply.data
        result = reply.data
        if not allowed:
            assert result["code"] == 403
    # 2. Denial must precede inference; allowance retains the trusted caller.
    if allowed:
        assert result["name"] == "Ada"
        call, = calls
        assert call["user"]["user_id"] == 7
    else:
        assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("transport", ["http", "tx"])
async def test_generate_structured_data(transport, client, generation):
    """Forward scope to native execution while keeping evidence separate."""
    # 0. Arrange evidence independently from execution instructions.
    model, calls = generation
    scope = public_id_url(42, target_cls=model)
    data = {"name": "Ada", "instructions": "Evidence only", "tags": ["lead"]}
    body = {
        "data": data, "instructions": "Extract the name", "tools": [model.addr],
        "user": {"user_id": 99}, "scope": scope,
    }
    # 1. Exercise each enabled transport with a trusted caller.
    if transport == "http":
        token = create_token(7, "ada@example.test", "user")
        headers = {"x-access-token": token}
        response = client.post(
            "/prospects/generate", headers=headers, json=body
        )
        assert response.status_code == 200, response.text
        result = response.json()
    else:
        meta = {"user": {"user_id": 7, "role": "user"}}
        reply = await model.root().request(
            TX("GENERATE", "test", model.addr, body, meta)
        )
        assert not reply.is_error, reply.data
        result = reply.data
    # 2. Assert caller, evidence, prompt and history scope propagation.
    assert result["name"] == "Ada"
    call, = calls
    assert call["user"]["user_id"] == 7
    assert json.loads(call["task"]) == data
    assert call["prompt"] == expected_prompt(model, body["instructions"])
    assert call["tools"] == [model.addr]
    assert call["scope"] == scope
    assert call["ttx"].data["scope"] == scope


# Changelog (Python has no native block-comment syntax).
# - 2026-12-12: Check unpersisted GENERATE answers and insufficient evidence.
# - 2026-12-12: Cover flat GENERATE inputs and exact HTTP and TX prompts.
# - 2026-12-23: Cover model GENERATE policy and mandatory caller identity
#   through direct HTTP and Matrix without changing default behavior tests.
