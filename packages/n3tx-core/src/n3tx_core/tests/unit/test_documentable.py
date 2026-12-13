"""Exercise the local Python DOCUMENT contract without files or agents."""

import pytest

from n3tx_core import (
    DocumentableMixin, ProtoModel, Ref, SQLiteStorage, config,
    register_model, registered_models,
)
from n3tx_core.authorize import AccessDenied, OWNER


@pytest.fixture
def records(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "API_URL", "https://app.test")

    class Host(ProtoModel):
        __tablename__ = "document_hosts"
        __storable__ = True
        __documentable__ = True
        __access__ = {"update": OWNER}
        user_owner: int

    class Paper(ProtoModel):
        __tablename__ = "papers"
        __storable__ = True
        __access__ = {"read": OWNER}
        user_owner: int

    storage = SQLiteStorage(str(tmp_path / "documents.db"), pool_size=1)
    for model in (Host, Paper):
        monkeypatch.setitem(registered_models, model.__tablename__, model)
        register_model(model, storage)
    yield Host, Paper
    while not storage._pool.empty():
        storage._pool.get_nowait().close()


def test_saved_records_and_refs_share_a_private_link(records):
    Host, Paper = records
    assert issubclass(Host, DocumentableMixin)
    assert not hasattr(Paper, "DOCUMENT")
    assert Host.schema()["properties"]["documents"]["readOnly"]
    user = {"user_id": 1}
    host = Host.create(Host(user_owner=1))
    stale = Host.get(host.id)
    first = Paper.create(Paper(user_owner=1))
    other = Paper.create(Paper(user_owner=1))
    assert host.DOCUMENT(first, user=user) == Ref(first)
    stale.DOCUMENT(Ref(other), user=user)
    host.DOCUMENT(Ref(first), user=user)
    saved = Host.get(host.id)
    assert saved.documents == [Ref(first), Ref(other)]
    assert Host(user_owner=1).documents == []
    assert "documents" not in saved.model_response()
    with pytest.raises(ValueError):
        host.update({"documents": []})
    with pytest.raises(ValueError):
        Host.create(Host(user_owner=1, documents=[Ref(first)]))


def test_document_reloads_both_sides_and_rejects_foreign_refs(records):
    Host, Paper = records
    host = Host.create(Host(user_owner=1))
    paper = Paper.create(Paper(user_owner=2))
    paper.user_owner = 1
    for ident in (1, 2):
        with pytest.raises(AccessDenied):
            host.DOCUMENT(paper, user={"user_id": ident})
    for caller in (None, {}, {"user_id": True}, {"user_id": -1}):
        with pytest.raises(PermissionError):
            host.DOCUMENT(paper, user=caller)
    for doc in (
        "https://foreign.test/Paper/1", "https://app.test/Paper/01",
        "https://app.test/Paper/99", "https://app.test/Unknown/1",
        Paper(user_owner=1), "not a reference",
    ):
        with pytest.raises(ValueError):
            host.DOCUMENT(doc, user={"user_id": 1})
    with pytest.raises(ValueError):
        Host(user_owner=1).DOCUMENT(paper, user={"user_id": 1})
    assert Host.get(host.id).documents == []
