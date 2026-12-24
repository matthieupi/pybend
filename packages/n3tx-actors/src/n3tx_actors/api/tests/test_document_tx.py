"""test_document_tx — verify private DOCUMENT dispatch via pytest and Matrix.

The documents fixture registers synthetic actors on disposable SQLite.
await request_document(documents, data=None, *, meta=None, model=None)
returns a correlated TX, defaulting to the saved host and owner 1.
No server, provider or application database is required.
Run from the N3TX root with pytest -q -k document_tx on the actor tests."""

import pytest

from n3tx_actors.api.network_api import NetworkAPI, create_api_routes
from n3tx_actors.models.actor_model import ActorModel
from n3tx_actors.tx import TX
from n3tx_core import (
    DocumentableMixin, ProtoModel, Ref, SQLiteStorage, config,
    register_model, registered_models,
)
from n3tx_core.authorize import ANYONE, OWNER
from n3tx_core.utils.descriptors import fullmethod

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


@pytest.fixture
def documents(fresh_matrix, tmp_path, monkeypatch):
    """Register isolated SQLite records and an application policy override."""
    # 0. Reuse native Matrix isolation and canonical local registration.
    monkeypatch.setattr(config, "API_URL", "https://document.test")

    class RestrictedModel(ActorModel, auto_register=False):
        """Enforce an inherited application restriction before dispatch."""

        @fullmethod
        async def handler(target, tx):
            """Reject restricted requests before the injected capability."""
            if tx.meta.get("restricted"):
                await target.send(tx.error("Restricted", 403))
                return
            await super().handler(tx)

    class DocumentHost(RestrictedModel, auto_register=False):
        """Keep application denial in addition to native document policy."""

        __tablename__ = "tx_document_hosts"
        __storable__ = True
        __documentable__ = True
        __access__ = {"update": OWNER}
        user_owner: int
        blocked: bool = False

        def DOCUMENT(self, doc: Ref | ProtoModel, user: dict = None) -> Ref:
            """Deny blocked hosts before delegating both native checks."""
            if self.blocked:
                raise PermissionError("Application denied documentation")
            return super().DOCUMENT(doc, user=user)

    class DocumentSource(ActorModel, auto_register=False):
        """Supply a readable record without opting into documentation."""

        __tablename__ = "tx_document_sources"
        __storable__ = True
        __access__ = {"read": OWNER}
        user_owner: int

    storage = SQLiteStorage(str(tmp_path / "document-tx.db"), pool_size=1)
    try:
        for model in (DocumentHost, DocumentSource):
            monkeypatch.setitem(registered_models, model.__tablename__, model)
            register_model(model, storage)
            fresh_matrix.register(model)
        host = DocumentHost.create(DocumentHost(user_owner=1))
        source = DocumentSource.create(DocumentSource(user_owner=1))
        yield fresh_matrix, DocumentHost, DocumentSource, host, source
    finally:
        while not storage._pool.empty():
            storage._pool.get_nowait().close()


async def request_document(documents, data=None, *, meta=None, model=None):
    """Send the TX and require an addressed, correlated reply."""
    root, Host, _, host, source = documents
    tx = TX(
        "DOCUMENT", root.addr, (model or Host).__tablename__,
        data if data is not None else {
            "id": host.id, "doc": str(Ref(source)),
        },
        meta if meta is not None else {"user": {"user_id": 1}},
    )
    reply = await root.request(tx, timeout=1)
    assert reply.meta.get("req") == tx.uuid
    assert reply.source.split("/")[0] == tx.target
    assert reply.target == tx.source
    return reply


async def test_document_binds_selected_host_and_persists_once(documents):
    """An opted-in override receives the saved host and trusted caller."""
    # 0. A second host catches accidental first-row or class binding.
    _, Host, Source, original, source = documents
    selected = Host.create(Host(user_owner=1))
    second = Source.create(Source(user_owner=1))
    assert issubclass(Host, DocumentableMixin)
    assert not hasattr(Source, "DOCUMENT")
    # 1. Link two sources and repeat the first through fresh TX requests.
    for record in (source, second, source):
        ref = Ref(record)
        reply = await request_document(
            documents, {"id": selected.id, "doc": str(ref)},
        )
        assert not reply.is_error, reply.data
        assert reply.data == {"ref": str(ref)}
    # 2. Re-read persisted state rather than trusting an in-memory instance.
    saved = Host.get(selected.id)
    assert saved.documents == [Ref(source), Ref(second)]
    assert Host.get(original.id).documents == []
    assert "documents" not in saved.model_response()


@pytest.mark.parametrize("denial", [
    "application", "host", "source", "explicit-document",
])
async def test_document_denials_leave_no_link(documents, monkeypatch, denial):
    """Application, host and source checks independently forbid mutation."""
    _, Host, Source, host, source = documents
    if denial == "application":
        Host.update(host.id, {"blocked": True})
    elif denial == "source":
        Source.update(source.id, {"user_owner": 2})
    else:
        Host.update(host.id, {"user_owner": 2})
        if denial == "explicit-document":
            monkeypatch.setattr(
                Host, "__access__", {"update": ANYONE, "DOCUMENT": OWNER},
            )
    # 1. The envelope caller must pass every independently owned check.
    reply = await request_document(documents)
    assert reply.is_error
    assert reply.data["code"] == 403
    assert Host.get(host.id).documents == []


@pytest.mark.parametrize("meta", [
    {}, {"user": None}, {"user": {}}, {"user": {"user_id": True}},
    {"user": {"user_id": 0}}, {"user": {"user_id": -1}},
    {"user": {"user_id": "1"}}, {"user": "not-an-identity"},
])
async def test_document_requires_valid_metadata_caller(documents, meta):
    """Unlike legacy internal CRUD, DOCUMENT has no missing-user bypass."""
    _, Host, _, host, _ = documents
    reply = await request_document(documents, meta=meta)
    assert reply.is_error
    assert reply.data["code"] == 403
    assert Host.get(host.id).documents == []


@pytest.mark.parametrize("meta", [{}, {"user": {"user_id": 1}}])
async def test_document_rejects_body_identity(documents, meta):
    """An extra body user is invalid even when metadata already authorizes."""
    _, Host, _, host, source = documents
    reply = await request_document(documents, {
        "id": host.id, "doc": str(Ref(source)), "user": {"user_id": 1},
    }, meta=meta)
    assert reply.is_error
    assert Host.get(host.id).documents == []


@pytest.mark.parametrize("patch", [
    {"id": None}, {"id": 0}, {"id": -1}, {"id": True}, {"id": "1"},
    {"id": 1.5}, {"id": 2**63}, {"id": 999},
    {"doc": "https://foreign.test/DocumentSource/1"},
    {"doc": "https://document.test/DocumentSource/01"},
    {"doc": "https://document.test/DocumentSource/999"},
    {"doc": "https://document.test/Unknown/1"},
    {"doc": "not-a-reference"}, {"doc": None},
])
async def test_document_rejects_invalid_targets_and_refs(documents, patch):
    """Malformed identities cannot be coerced into a valid local mutation."""
    _, Host, _, host, source = documents
    data = {"id": host.id, "doc": str(Ref(source)), **patch}
    reply = await request_document(documents, data)
    assert reply.is_error
    assert Host.get(host.id).documents == []


@pytest.mark.parametrize("missing", ["id", "doc"])
async def test_document_requires_both_body_fields(documents, missing):
    """Missing input returns a correlated error without a partial link."""
    _, Host, _, host, source = documents
    data = {"id": host.id, "doc": str(Ref(source))}
    del data[missing]
    reply = await request_document(documents, data)
    assert reply.is_error
    assert Host.get(host.id).documents == []


async def test_document_obeys_inbox_interceptor(documents):
    """Native inbox rejection stops DOCUMENT before application dispatch."""
    _, Host, _, host, _ = documents
    seen = []

    @Host.use(on="inbox")
    def deny_document(tx):
        """Reject the operation at the existing actor interception point."""
        seen.append(tx.name)
        return tx.error("Synthetic ingress denial", code=403)

    reply = await request_document(documents)
    assert seen == ["DOCUMENT"]
    assert reply.is_error
    assert reply.data["code"] == 403
    assert Host.get(host.id).documents == []


async def test_non_documentable_target_returns_correlated_error(documents):
    """Storage and actor registration alone never enable DOCUMENT."""
    _, Host, Source, host, source = documents
    reply = await request_document(
        documents, {"id": source.id, "doc": str(Ref(host))}, model=Source,
    )
    assert reply.is_error
    assert not hasattr(Source.get(source.id), "documents")
    assert Host.get(host.id).documents == []


async def test_document_is_not_a_reserved_actor_operation(
    documents, monkeypatch,
):
    """Unrelated actors retain their own named message semantics."""
    _, _, Source, _, _ = documents
    monkeypatch.setattr(
        Source, "DOCUMENT", lambda data, tx: {"received": tx.name},
        raising=False,
    )
    reply = await request_document(documents, model=Source, meta={})
    assert not reply.is_error
    assert reply.data == {"received": "DOCUMENT"}


async def test_document_respects_inherited_handler(documents):
    """Injected capabilities cannot bypass a base model's restriction."""
    _, Host, _, host, _ = documents
    reply = await request_document(
        documents, meta={"user": {"user_id": 1}, "restricted": True},
    )
    assert reply.is_error and reply.data["code"] == 403
    assert Host.get(host.id).documents == []


async def test_document_requires_registered_host(documents, monkeypatch):
    """Matrix routing alone does not establish a registered storage host."""
    _, Host, _, host, _ = documents
    monkeypatch.delitem(registered_models, Host.__tablename__)
    reply = await request_document(documents)
    assert reply.is_error and reply.data["code"] == 403
    assert Host.get(host.id).documents == []


async def test_document_rejects_bound_instance_target(documents):
    """An instance at the table address cannot dispatch class-only DOCUMENT."""
    root, Host, _, host, _ = documents
    # 0. Replace the class route so dispatch reaches the actual instance guard.
    root.register(Host(addr=Host.__tablename__, user_owner=1))
    # 1. Keep valid body fields and caller to isolate the bound-target refusal.
    reply = await request_document(documents)
    assert reply.is_error
    assert Host.get(host.id).documents == []


@pytest.mark.parametrize("bound", [False, True])
async def test_document_capability_delegates_get(documents, bound):
    """Both receiver bindings must retain ordinary class CRUD."""
    root, Host, _, host, _ = documents
    if bound:
        root.register(Host(addr=Host.__tablename__, user_owner=2))
    tx = TX(
        "GET", root.addr, Host.__tablename__, {"id": host.id},
        {"user": {"user_id": 1}},
    )
    reply = await root.request(tx, timeout=1)
    assert reply.meta.get("req") == tx.uuid
    assert not reply.is_error, reply.data
    assert reply.data == Host.get(host.id).model_response()


async def test_document_is_absent_from_public_discovery(documents):
    """Internal dispatch adds neither a schema action nor an HTTP route."""
    # 0. Inspect native schema TX and generated routes, without a server.
    root, Host, _, _, _ = documents
    tx = TX("schema", root.addr, Host.__tablename__)
    reply = await root.request(tx, timeout=1)
    assert reply.meta.get("req") == tx.uuid
    assert not reply.is_error, reply.data
    assert all(
        name.lower() != "document" for name in reply.data.get("methods", {})
    )
    router = create_api_routes(NetworkAPI(), {Host.__tablename__: Host})
    assert not any(
        "document" in route.path.lower().split("/")
        for route in router.routes
    )
    assert not hasattr(Host.DOCUMENT, "__endpoint__")


# Changelog
# - 2026-12-23: Cover private DOCUMENT TX policy, binding and persistence.
# - 2026-12-23: Check routed source prefixes and bound-instance denial.
# - 2026-12-24: Cover capability isolation and inherited dispatch restrictions.
