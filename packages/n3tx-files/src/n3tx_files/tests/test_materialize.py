"""Check that typed File inputs resolve stored records under caller policy."""

from typing import ClassVar

import pytest

from n3tx_actors.models.actor_model import ActorModel
from n3tx_core.authorize import ANYONE
from n3tx_core.models.ref import public_id_url
from n3tx_core.utils.decorators import expose_route
from n3tx_core.utils.erroring import MethodError
from n3tx_core.utils.materialize import materialize_arg
from n3tx_files import File

from .scopes import Parent, auth, file_client


class FileConsumer(ActorModel, auto_register=False):
    """A public action whose File input must authorize itself."""

    __tablename__: ClassVar[str] = "file_consumers"
    __storable__: ClassVar[bool] = False
    __access__: ClassVar[dict] = {"*": ANYONE}

    @expose_route("/consume", methods=["POST"], access=ANYONE)
    async def consume(file: File) -> dict:
        """Return the identity and filename seen by the callee."""
        return {"id": file.id, "filename": file.filename}

    @expose_route("/echo", methods=["POST"])
    async def echo(value: str) -> dict:
        """Return an ordinary string without resolving it."""
        return {"value": value}


def _create_file(filename="audio.wav"):
    """Save private metadata under the first caller's parent."""
    # 0. Give the actor and HTTP parsers a real parent to authorize.
    parent = Parent(user_owner=1).save()
    # 1. Persist a record whose metadata differs from the forged inputs.
    return File.create(
        File(
            scope=public_id_url(parent),
            filename=filename,
            content_type="audio/wav",
            size=5,
            sha256="abc",
            storage_key="ab/abc",
            user_owner=1,
        )
    )


def test_direct_route_materializes_file_typed_argument(tmp_path):
    """A direct action accepts a reader's canonical File URL."""
    # 0. Register the typed consumer and its scoped input.
    client = file_client(tmp_path, FileConsumer)
    file = _create_file()
    # 1. Deliver the URL with a trusted reader identity.
    response = client.post(
        "/file_consumers/consume",
        json={"file": file.model_response()["$id"]},
        headers=auth(1),
    )

    assert response.status_code == 200
    assert response.json() == {"id": file.id, "filename": "audio.wav"}


def test_actor_route_materializes_file_typed_argument(tmp_path):
    """Actor dispatch can reauthorize an already materialized File."""
    # 0. Register the same consumer behind actor routing.
    client = file_client(tmp_path, FileConsumer, routing="actor")
    file = _create_file("actor-audio.wav")
    # 1. Preserve the caller through HTTP parsing and TX dispatch.
    response = client.post(
        "/file_consumers/consume",
        json={"file": file.model_response()["$id"]},
        headers=auth(1),
    )

    assert response.status_code == 200
    assert response.json() == {"id": file.id, "filename": "actor-audio.wav"}


@pytest.mark.parametrize("routing", ["direct", "actor"])
def test_typed_file_reloads_and_authorizes_input(tmp_path, routing):
    """A supplied dictionary cannot override stored metadata or authority."""
    # 0. Claim another caller's parent and a fake name for a private file.
    client = file_client(tmp_path, FileConsumer, routing=routing)
    file = _create_file()
    other = Parent(user_owner=2).save()
    forged = {
        **file.model_response(),
        "filename": "fake.wav",
        "scope": public_id_url(other),
        "user_owner": 2,
        "public": True,
    }
    url = "/file_consumers/consume"
    # 1. The parent reader gets only the stored record.
    result = client.post(url, json={"file": forged}, headers=auth(1))
    assert result.status_code == 200, result.text
    assert result.json() == {"id": file.id, "filename": "audio.wav"}
    # 2. Neither representation nor a body identity can grant access.
    for value in (forged["$id"], forged):
        body = {"file": value, "user": {"user_id": 1}}
        for caller in ({}, auth(2)):
            denied = client.post(url, json=body, headers=caller)
            assert denied.status_code in (401, 403)


@pytest.mark.parametrize("routing", ["direct", "actor"])
def test_typed_file_requires_canonical_identity(tmp_path, routing):
    """Numeric IDs and invalid or nonexistent references are insufficient."""
    # 0. Begin with a full valid record but no canonical identity.
    client = file_client(tmp_path, FileConsumer, routing=routing)
    data = _create_file().model_dump()
    # 1. None of these drafts may be trusted as an inline File.
    for value in (
        data,
        {**data, "$id": "/File/1"},
        {**data, "$id": "https://remote.invalid/File/1"},
        {**data, "$id": public_id_url(999, target_cls=File)},
    ):
        response = client.post(
            "/file_consumers/consume", json={"file": value}, headers=auth(1),
        )
        assert 400 <= response.status_code < 500, value


@pytest.mark.asyncio
async def test_typed_file_instance_reloads_before_access(tmp_path):
    """In-process File instances are also untrusted snapshots."""
    # 0. Replace fields locally without changing the stored record.
    file_client(tmp_path)
    file = _create_file()
    other = Parent(user_owner=2).save()
    forged = file.model_copy(update={
        "scope": public_id_url(other),
        "storage_key": "forged",
        "user_owner": 2,
    })
    # 1. Reload the trusted key and scope for a reader only.
    stored = await materialize_arg(forged, File, user={"user_id": 1})
    assert stored.scope == file.scope
    assert stored.storage_key == file.storage_key
    with pytest.raises(MethodError) as exc:
        await materialize_arg(forged, File, user={"user_id": 2})
    assert exc.value.status_code == 403


def test_plain_string_argument_is_not_materialized(tmp_path):
    """Only an exact File annotation opts a parameter into resolution."""
    client = file_client(tmp_path, FileConsumer)
    response = client.post(
        "/file_consumers/echo", json={"value": "/File/123"}, headers=auth(1),
    )

    assert response.status_code == 200
    assert response.json() == {"value": "/File/123"}


# Changelog
# - 2026-12-13: Verify scoped URL, mapping and instance materialization.
