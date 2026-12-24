"""test_sqlite_storage — exercise native CRUD through pytest fixtures.

storage(tmp_db) supplies SQLiteStorage to synthetic models for reference,
migration and failed-write checks. Use only disposable databases, no network.
Run pytest -q test_sqlite_storage.py::TestCRUDFlow for write recovery."""

import os
import sqlite3
import pytest
from typing import ClassVar, Optional
from unittest.mock import patch

from pydantic import Field, BaseModel, AnyHttpUrl

from n3tx_core import config
from n3tx_core.storage.sqlite_storage import SQLiteStorage
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.models.ref import Ref
from n3tx_core.utils.populate import PopulateSpec
from n3tx_core.widgets import UrlField

# 0. Prepare disposable storage and synthetic model fixtures.
pytestmark = pytest.mark.unit


@pytest.fixture
def tmp_db(tmp_path):
    """Create a temporary database file."""
    db_path = str(tmp_path / 'test.db')
    return db_path


@pytest.fixture
def storage(tmp_db):
    """Create a SQLiteStorage connected to a temp DB."""
    return SQLiteStorage(database=tmp_db)


def _make_model(tablename, storage_backend):
    """Helper to create a simple storable model and set up its table."""

    class M(ProtoModel):
        """Store a synthetic name and numeric value."""

        __tablename__: ClassVar[str] = tablename
        __storable__: ClassVar[bool] = True
        name: str = Field(default='')
        value: int = Field(default=0)
    M.set_storage(storage_backend)
    storage_backend.create_table(M)
    return M


class FakeReferenceResolver:
    """Resolve synthetic references and record calls without network I/O."""

    def __init__(self, responses):
        """Retain canned responses and initialize the call history."""
        self.responses = responses
        self.calls = []

    def resolve(self, ref, *, target_cls=None, user=None, context=None):
        """Record a resolution request and return its canned response."""
        self.calls.append((ref, target_cls, context))
        return self.responses.get(ref)


class TestSQLiteStorageInit:
    """Check database selection at construction."""
    # 1. Check storage construction and ordinary CRUD behavior.

    def test_init_default(self):
        """Accept the in-memory database selector."""
        s = SQLiteStorage(database=':memory:')
        assert s.database == ':memory:'

    def test_init_custom_path(self, tmp_db):
        """Retain an explicit database file path."""
        s = SQLiteStorage(database=tmp_db)
        assert s.database == tmp_db


class TestCreate:
    """Check insertion and persistence of native and reference fields."""

    def test_simple_create(self, storage, tmp_db):
        """Return the inserted row with its assigned identity."""
        M = _make_model('test_create1', storage)
        result = storage.create(M, {'name': 'hello', 'value': 42})
        assert result.id == 1
        assert result.name == 'hello'
        assert result.value == 42

    def test_auto_increment_id(self, storage, tmp_db):
        """Assign consecutive identities to successive inserts."""
        M = _make_model('test_create2', storage)
        r1 = storage.create(M, {'name': 'first', 'value': 1})
        r2 = storage.create(M, {'name': 'second', 'value': 2})
        assert r2.id == r1.id + 1

    def test_empty_fields(self, storage, tmp_db):
        """Persist empty strings and zero values."""
        M = _make_model('test_create3', storage)
        result = storage.create(M, {'name': '', 'value': 0})
        assert result.id == 1

    def test_ref_stores_and_returns_absolute_url(self, storage, tmp_db):
        """Preserve a scalar reference URL on insert and read."""

        class File(ProtoModel):
            """Identify the scalar reference target."""

            __tablename__: ClassVar[str] = 'test_ref_files'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Job(ProtoModel):
            """Store a nullable scalar file reference."""

            __tablename__: ClassVar[str] = 'test_ref_jobs'
            __storable__: ClassVar[bool] = True
            file: Ref[File] | None = Field(default=None)

        File.set_storage(storage)
        Job.set_storage(storage)
        storage.create_table(File)
        storage.create_table(Job)

        ref = 'http://storage:7100/File/file-12'
        created = storage.create(Job, {'file': ref})
        assert created.file == ref

        row = sqlite3.connect(tmp_db).execute(
            'SELECT file FROM test_ref_jobs',
        ).fetchone()
        assert row[0] == ref

        fetched = storage.get(Job, created.id)
        assert fetched.file == ref

    def test_ref_list_stores_json_absolute_urls(self, storage, tmp_db):
        """Persist reference lists as JSON arrays of absolute URLs."""

        class File(ProtoModel):
            """Identify the reference-list target."""

            __tablename__: ClassVar[str] = 'test_ref_list_files'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Job(ProtoModel):
            """Store a list of file references."""

            __tablename__: ClassVar[str] = 'test_ref_list_jobs'
            __storable__: ClassVar[bool] = True
            files: list[Ref[File]] = Field(default=[])

        File.set_storage(storage)
        Job.set_storage(storage)
        storage.create_table(File)
        storage.create_table(Job)

        refs = ['http://storage:7100/File/file-12']
        created = storage.create(Job, {'files': refs})
        assert created.files == refs

        row = sqlite3.connect(tmp_db).execute(
            'SELECT files FROM test_ref_list_jobs',
        ).fetchone()
        assert row[0] == '["http://storage:7100/File/file-12"]'

        fetched = storage.get(Job, created.id)
        assert fetched.files == refs

    def test_explicit_ref_accepts_unconfigured_absolute_url(
        self, storage, tmp_db,
    ):
        """Accept an explicit external URL without a configured resolver."""

        class File(ProtoModel):
            """Identify the external reference target."""

            __tablename__: ClassVar[str] = 'test_external_ref_files'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Job(ProtoModel):
            """Store an external file reference."""

            __tablename__: ClassVar[str] = 'test_external_ref_jobs'
            __storable__: ClassVar[bool] = True
            file: Ref[File] | None = Field(default=None)

        File.set_storage(storage)
        Job.set_storage(storage)
        storage.create_table(File)
        storage.create_table(Job)

        ref = 'https://external.example.com/File/file-1'
        assert storage.create(Job, {'file': ref}).file == ref

    def test_ref_list_populate_without_resolver_preserves_parent_read(
        self, storage, tmp_db,
    ):
        """Keep the parent readable when remote population is unavailable."""

        class File(ProtoModel):
            """Identify a remote target with no resolver."""

            __tablename__: ClassVar[str] = 'test_ref_list_no_resolver_files'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Job(ProtoModel):
            """Store references whose population may fail."""

            __tablename__: ClassVar[str] = 'test_ref_list_no_resolver_jobs'
            __storable__: ClassVar[bool] = True
            files: list[Ref[File]] = Field(default=[])

        File.set_storage(storage)
        Job.set_storage(storage)
        storage.create_table(File)
        storage.create_table(Job)

        ref = 'http://storage:7100/File/12'
        created = storage.create(Job, {'files': [ref]})
        fetched = storage.get(
            Job,
            created.id,
            populate=PopulateSpec(fields={'files': PopulateSpec()}),
        )
        populated = fetched.__dict__['_populated']['files']
        assert populated['refs'] == [ref]
        assert populated['data'] == []
        assert populated['errors'][0]['ref'] == ref

    def test_ref_list_populate_uses_injected_resolver(self, storage, tmp_db):
        """Populate a reference list through the configured resolver."""

        class File(ProtoModel):
            """Identify the resolved reference-list target."""

            __tablename__: ClassVar[str] = 'test_ref_list_resolver_files'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Job(ProtoModel):
            """Store the reference list to populate."""

            __tablename__: ClassVar[str] = 'test_ref_list_resolver_jobs'
            __storable__: ClassVar[bool] = True
            files: list[Ref[File]] = Field(default=[])

        ref = 'http://storage:7100/File/12'
        resolver = FakeReferenceResolver({
            ref: {'$id': ref, 'name': 'remote-file'},
        })
        storage.set_reference_resolver(resolver)
        File.set_storage(storage)
        Job.set_storage(storage)
        storage.create_table(File)
        storage.create_table(Job)

        try:
            created = storage.create(Job, {'files': [ref]})
            fetched = storage.get(
                Job,
                created.id,
                populate=PopulateSpec(fields={'files': PopulateSpec()}),
            )
            populated = fetched.__dict__['_populated']['files']
            assert populated['data'] == [{'$id': ref, 'name': 'remote-file'}]
            assert populated['errors'] == []
            assert resolver.calls[0][0] == ref
        finally:
            storage.set_reference_resolver(None)

    def test_single_remote_ref_populate_uses_injected_resolver(
        self, storage, tmp_db,
    ):
        """Populate a scalar remote reference with the injected resolver."""

        class File(ProtoModel):
            """Identify the resolved scalar target."""

            __tablename__: ClassVar[str] = 'test_single_ref_resolver_files'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Job(ProtoModel):
            """Store the scalar reference to populate."""

            __tablename__: ClassVar[str] = 'test_single_ref_resolver_jobs'
            __storable__: ClassVar[bool] = True
            file: Ref[File] | None = Field(default=None)

        ref = 'http://storage:7100/File/12'
        resolver = FakeReferenceResolver({
            ref: {'$id': ref, 'name': 'remote-file'},
        })
        storage.set_reference_resolver(resolver)
        File.set_storage(storage)
        Job.set_storage(storage)
        storage.create_table(File)
        storage.create_table(Job)

        try:
            created = storage.create(Job, {'file': ref})
            fetched = storage.get(
                Job,
                created.id,
                populate=PopulateSpec(fields={'file': PopulateSpec()}),
            )
            assert fetched.__dict__['_populated']['file'] == {
                '$id': ref,
                'name': 'remote-file',
            }
        finally:
            storage.set_reference_resolver(None)


class TestList:
    """Check filtering and pagination of stored rows."""

    def test_empty_table(self, storage, tmp_db):
        """Return an empty list when no rows exist."""
        M = _make_model('test_list1', storage)
        result = storage.list(M)
        assert result == []

    def test_returns_all(self, storage, tmp_db):
        """Return every row when no filter or limit is supplied."""
        M = _make_model('test_list2', storage)
        storage.create(M, {'name': 'a', 'value': 1})
        storage.create(M, {'name': 'b', 'value': 2})
        result = storage.list(M)
        assert len(result) == 2

    def test_with_filter(self, storage, tmp_db):
        """Apply a parameterized SQL filter to the result set."""
        M = _make_model('test_list3', storage)
        storage.create(M, {'name': 'a', 'value': 1})
        storage.create(M, {'name': 'b', 'value': 2})
        result = storage.list(M, sql_filter=("name = ?", ["a"]))
        assert len(result) == 1
        assert result[0].name == 'a'

    def test_pagination(self, storage, tmp_db):
        """Return a bounded page with total and continuation metadata."""
        M = _make_model('test_list4', storage)
        for i in range(5):
            storage.create(M, {'name': f'item_{i}', 'value': i})
        result = storage.list(M, limit=2, offset=0)
        assert isinstance(result, dict)
        assert len(result['data']) == 2
        assert result['meta']['total'] == 5
        assert result['meta']['has_more'] is True

    def test_pagination_offset(self, storage, tmp_db):
        """Apply the offset and report the final partial page."""
        M = _make_model('test_list5', storage)
        for i in range(5):
            storage.create(M, {'name': f'item_{i}', 'value': i})
        result = storage.list(M, limit=3, offset=3)
        assert len(result['data']) == 2
        assert result['meta']['has_more'] is False

    def test_no_pagination(self, storage, tmp_db):
        """Return an ordinary list when pagination is omitted."""
        M = _make_model('test_list6', storage)
        storage.create(M, {'name': 'a', 'value': 1})
        result = storage.list(M)
        assert isinstance(result, list)
        assert len(result) == 1


class TestGet:
    """Check member reads and ordered local child hydration."""

    def test_existing_record(self, storage, tmp_db):
        """Read the stored values for an existing identity."""
        M = _make_model('test_get1', storage)
        created = storage.create(M, {'name': 'hello', 'value': 42})
        result = storage.get(M, created.id)
        assert result.name == 'hello'
        assert result.value == 42

    def test_nonexistent(self, storage, tmp_db):
        """Return None when the requested identity is absent."""
        M = _make_model('test_get2', storage)
        result = storage.get(M, 999)
        assert result is None

    def test_as_dict(self, storage, tmp_db):
        """Return raw stored data when dictionary output is requested."""
        M = _make_model('test_get3', storage)
        created = storage.create(M, {'name': 'test', 'value': 10})
        result = storage.get(M, created.id, as_dict=True)
        assert isinstance(result, dict)
        assert result['name'] == 'test'

    def test_model_list_field_hydrates_ordered_children(self, storage, tmp_db):
        """Hydrate saved child models in their persisted list order."""

        class Child(ProtoModel):
            """Represent a saved child in an ordered list."""

            __tablename__: ClassVar[str] = 'test_model_list_children'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Parent(ProtoModel):
            """Store the ordered local child collection."""

            __tablename__: ClassVar[str] = 'test_model_list_parents'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')
            children: list[Child] = Field(default=[])

        Child.set_storage(storage)
        Parent.set_storage(storage)
        storage.create_table(Child)
        storage.create_table(Parent)

        first = storage.create(Child, {'name': 'first'})
        second = storage.create(Child, {'name': 'second'})
        parent = storage.create(Parent, {
            'name': 'parent',
            'children': [second, first],
        })

        row = sqlite3.connect(tmp_db).execute(
            'SELECT children FROM test_model_list_parents WHERE id = ?',
            (parent.id,),
        ).fetchone()
        assert row[0] == f'[{second.id}, {first.id}]'

        fetched = storage.get(Parent, parent.id)
        assert [child.id for child in fetched.children] == [second.id, first.id]
        assert [child.name for child in fetched.children] == ['second', 'first']
        assert all(isinstance(child, Child) for child in fetched.children)

    def test_model_list_field_preserves_inline_child_payloads(
        self, storage, tmp_db,
    ):
        """Keep inline child values when constructing an unsaved parent."""

        class Child(ProtoModel):
            """Represent an inline child payload."""

            __tablename__: ClassVar[str] = 'test_model_list_inline_children'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Parent(ProtoModel):
            """Accept inline children without saving them."""

            __tablename__: ClassVar[str] = 'test_model_list_inline_parents'
            __storable__: ClassVar[bool] = True
            children: list[Child] = Field(default=[])

        parent = Parent(children=[{'name': 'inline'}])

        assert len(parent.children) == 1
        assert isinstance(parent.children[0], Child)
        assert parent.children[0].name == 'inline'

    def test_model_list_field_skips_missing_children_and_preserves_order(
        self, storage, tmp_db,
    ):
        """Skip absent child rows without reordering surviving children."""

        class Child(ProtoModel):
            """Represent a potentially missing local child."""

            __tablename__: ClassVar[str] = 'test_model_list_missing_children'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Parent(ProtoModel):
            """Store child IDs including an absent row."""

            __tablename__: ClassVar[str] = 'test_model_list_missing_parents'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')
            children: list[Child] = Field(default=[])

        Child.set_storage(storage)
        Parent.set_storage(storage)
        storage.create_table(Child)
        storage.create_table(Parent)

        first = storage.create(Child, {'name': 'first'})
        second = storage.create(Child, {'name': 'second'})
        parent = storage.create(Parent, {
            'name': 'parent',
            'children': [second.id, 9999, first.id],
        })

        fetched = storage.get(Parent, parent.id)
        assert [child.id for child in fetched.children] == [second.id, first.id]

    def test_model_list_field_rejects_non_local_refs(self, storage, tmp_db):
        """Reject remote references in a local model collection."""

        class Child(ProtoModel):
            """Identify the required local child type."""

            __tablename__: ClassVar[str] = 'test_model_list_reject_children'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')

        class Parent(ProtoModel):
            """Require local child collection values."""

            __tablename__: ClassVar[str] = 'test_model_list_reject_parents'
            __storable__: ClassVar[bool] = True
            children: list[Child] = Field(default=[])

        Child.set_storage(storage)
        Parent.set_storage(storage)
        storage.create_table(Child)
        storage.create_table(Parent)

        with pytest.raises(
            ValueError, match='Invalid non-local relationship value',
        ):
            storage.create(Parent, {'children': ['n3tx://remote/Child/1']})

        with pytest.raises(
            ValueError, match='Invalid non-local relationship value',
        ):
            storage.create(
                Parent, {'children': ['https://example.com/Child/1']},
            )


class TestUpdate:
    """Check supplied-field updates and empty-patch rejection."""

    def test_partial_update(self, storage, tmp_db):
        """Update supplied fields while preserving omitted values."""
        M = _make_model('test_update1', storage)
        created = storage.create(M, {'name': 'original', 'value': 1})
        storage.update(M, created.id, {'name': 'updated'})
        result = storage.get(M, created.id)
        assert result.name == 'updated'
        assert result.value == 1  # unchanged

    def test_empty_data_raises(self, storage, tmp_db):
        """Reject an update without any valid supplied fields."""
        M = _make_model('test_update2', storage)
        created = storage.create(M, {'name': 'test', 'value': 1})
        with pytest.raises(ValueError, match="No valid fields"):
            storage.update(M, created.id, {})


class TestDelete:
    """Check deletion of existing and absent identities."""

    def test_delete_existing(self, storage, tmp_db):
        """Remove the requested stored row."""
        M = _make_model('test_delete1', storage)
        created = storage.create(M, {'name': 'test', 'value': 1})
        storage.delete(M, created.id)
        result = storage.get(M, created.id)
        assert result is None

    def test_delete_nonexistent(self, storage, tmp_db):
        """Allow deletion of an identity that does not exist."""
        M = _make_model('test_delete2', storage)
        # Should not raise
        storage.delete(M, 999)


class TestCreateTable:
    """Check table creation from model declarations."""
    # 2. Check schema creation and migration.

    def test_creates_table(self, storage, tmp_db):
        """Create the model's declared table in SQLite."""
        M = _make_model('test_ct1', storage)
        conn = sqlite3.connect(tmp_db)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name='test_ct1'"
        )
        result = cursor.fetchone()
        conn.close()
        assert result is not None

    def test_has_id_column(self, storage, tmp_db):
        """Include the identity column in a new table."""
        M = _make_model('test_ct2', storage)
        conn = sqlite3.connect(tmp_db)
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(test_ct2)")
        columns = {row[1] for row in cursor.fetchall()}
        conn.close()
        assert 'id' in columns

    def test_has_model_columns(self, storage, tmp_db):
        """Include each declared persistent model field."""
        M = _make_model('test_ct3', storage)
        conn = sqlite3.connect(tmp_db)
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(test_ct3)")
        columns = {row[1] for row in cursor.fetchall()}
        conn.close()
        assert 'name' in columns
        assert 'value' in columns


class TestMigrateTable:
    """Check additive migration of a registered model table."""

    def test_adds_missing_column(self, storage, tmp_db):
        """Add a newly declared field to the existing table."""
        # Create a model and table
        M = _make_model('test_mt1', storage)
        # Extend model with a new field
        class M2(ProtoModel):
            """Extend the stored model with one additional column."""

            __tablename__: ClassVar[str] = 'test_mt1'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')
            value: int = Field(default=0)
            extra: str = Field(default='')
        M2.set_storage(storage)
        storage.migrate_table(M2)

        conn = sqlite3.connect(tmp_db)
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(test_mt1)")
        columns = {row[1] for row in cursor.fetchall()}
        conn.close()
        assert 'extra' in columns


class TestCRUDFlow:
    """Check ordinary CRUD persistence and failed-write recovery."""
    # 3. Check write recovery and non-native field coercion.

    def test_failed_update_rolls_back_and_releases_connection(
        self, storage, tmp_db,
    ):
        """Roll back a failed statement before reusing its pooled lease."""
        # 0. FAIL preserves the SQL update unless the write is rolled back.
        M = _make_model('test_rollback', storage)
        original = storage.create(M, {'name': 'original', 'value': 1})
        reader = SQLiteStorage(database=tmp_db)
        with storage._connection() as conn, conn:
            conn.execute("""
                CREATE TRIGGER fail_update AFTER UPDATE ON test_rollback
                WHEN NEW.name = 'changed'
                BEGIN
                    SELECT RAISE(FAIL, 'synthetic update failure');
                END
            """)
        # 1. An ordinary failed update must leave no unfinished lease.
        with pytest.raises(RuntimeError, match='synthetic update failure'):
            storage.update(M, original.id, {'name': 'changed'})
        assert storage._pool.qsize() == 1
        with storage._connection() as conn:
            assert not conn.in_transaction
        assert storage.get(M, original.id).name == 'original'
        assert reader.get(M, original.id).name == 'original'
        # 2. A later successful write must commit for an independent reader.
        storage.update(M, original.id, {'name': 'recovered'})
        assert reader.get(M, original.id).name == 'recovered'

    def test_transaction_reads_pending_refs_and_commits_together(self, storage, tmp_db):
        Target = _make_model('test_targets', storage)

        class Link(ProtoModel):
            __tablename__: ClassVar[str] = 'test_links'
            __storable__: ClassVar[bool] = True
            target: Ref[Target]

        Link.set_storage(storage)
        storage.create_table(Link)
        reader = SQLiteStorage(database=tmp_db)
        with storage._transaction():
            target = Target.create(Target(name='pending', value=1))
            ref = f'http://storage:7100/{Target.__name__}/{target.id}'
            link = Link.create(Link(target=ref))
            assert Link.get(link.id).target == ref
            assert [row.target for row in Link.list()] == [ref]
            assert reader.get(Target, target.id) is None
            assert reader.list(Link) == []

        assert reader.get(Target, target.id).name == 'pending'
        assert reader.get(Link, link.id).target == ref

    def test_transaction_rolls_back_late_failure_and_releases_connection(self, storage, tmp_db):
        M = _make_model('test_rollback', storage)
        original = M.create(M(name='original', value=1))
        removed = M.create(M(name='keep', value=2))
        with pytest.raises(RuntimeError, match='late failure'):
            with storage._transaction():
                created = M.create(M(name='new', value=3))
                M.update(original.id, {'name': 'changed'})
                M.delete(removed.id)
                assert M.get(original.id).name == 'changed'
                assert M.get(removed.id) is None
                raise RuntimeError('late failure')

        assert storage._pool.qsize() == 1
        with storage._connection() as conn:
            assert not conn.in_transaction
        assert M.get(created.id) is None
        assert M.get(original.id).name == 'original'
        assert M.get(removed.id).name == 'keep'
        M.update(original.id, {'name': 'recovered'})
        assert SQLiteStorage(database=tmp_db).get(M, original.id).name == 'recovered'

    def test_full_flow(self, storage, tmp_db):
        """Persist each ordinary CRUD operation independently."""
        M = _make_model('test_crud', storage)
        # Create
        created = storage.create(M, {'name': 'test', 'value': 1})
        assert created.id >= 1
        # Read
        fetched = storage.get(M, created.id)
        assert fetched.name == 'test'
        # Update
        storage.update(M, created.id, {'value': 99})
        updated = storage.get(M, created.id)
        assert updated.value == 99
        # Delete
        storage.delete(M, created.id)
        assert storage.get(M, created.id) is None
        # List
        assert storage.list(M) == []


class TestPydanticTypeCoercion:
    """Coerce non-native Pydantic values before binding SQLite parameters."""

    def test_create_with_anyhttpurl(self, storage, tmp_db):
        """Store an AnyHttpUrl field as SQLite text."""

        class M(ProtoModel):
            """Store a URL field for the insert coercion check."""

            __tablename__: ClassVar[str] = 'tc_create'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')
            url: UrlField = Field(default=None)
        M.set_storage(storage)
        storage.create_table(M)

        result = storage.create(M, {
            'name': 'test',
            'url': AnyHttpUrl('https://example.com/placeholder'),
        })
        assert result.id == 1
        fetched = storage.get(M, result.id)
        assert 'example.com' in str(fetched.url)

    def test_update_with_anyhttpurl(self, storage, tmp_db):
        """Update an AnyHttpUrl field without a SQLite binding error."""

        class M(ProtoModel):
            """Store a URL field for the update coercion check."""

            __tablename__: ClassVar[str] = 'tc_update'
            __storable__: ClassVar[bool] = True
            name: str = Field(default='')
            url: UrlField = Field(default=None)
        M.set_storage(storage)
        storage.create_table(M)

        created = storage.create(M, {
            'name': 'test',
            'url': AnyHttpUrl('https://example.com/old'),
        })
        storage.update(M, created.id, {
            'url': AnyHttpUrl('https://example.com/new'),
        })
        updated = storage.get(M, created.id)
        assert 'new' in str(updated.url)

    def test_roundtrip_preserves_url(self, storage, tmp_db):
        """URL value should survive create → get roundtrip."""

        class M(ProtoModel):
            """Store a URL field for the round-trip check."""

            __tablename__: ClassVar[str] = 'tc_round'
            __storable__: ClassVar[bool] = True
            url: UrlField = Field(default=None)
        M.set_storage(storage)
        storage.create_table(M)

        original_url = 'https://example.com/grants/12345'
        created = storage.create(M, {'url': AnyHttpUrl(original_url)})
        fetched = storage.get(M, created.id)
        assert str(fetched.url) == original_url


# Changelog
# - 2026-12-23: Replace private transaction tests with failed CRUD recovery.
# - 2026-12-23: Complete test documentation and wrap long source lines.
