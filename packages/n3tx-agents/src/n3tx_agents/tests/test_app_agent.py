"""test_app_agent — check bootstrap and provisioning through pytest.

The factory and builder select tables and persist synthetic profiles.
bootstrap_state supplies disposable SQLite and restores shared bindings.
No provider requests are permitted.
From the N3TX root with a prepared interpreter:
    python -m pytest --pyargs n3tx_agents.tests.test_app_agent -q"""

import os
import subprocess
import sys

import pytest
from pydantic import Field

from n3tx_actors.models.actor_model import ActorModel
from n3tx_core import config
from n3tx_core.api.routes_fastapi import router
from n3tx_core.app import create_app, N3TXApp
from n3tx_core.authorize import auth
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.utils.registrar import register_model, registered_models
from n3tx_agents.actor import AgentActor
from n3tx_agents.app_agent import provision_app_agent
from n3tx_agents.tool_model import AgentTool
from n3tx_threads import Message, Note, NoteMixin, Thread, TTX

pytestmark = pytest.mark.unit


class GrantTool(ActorModel, auto_register=False):
    """Declare a synthetic tool target without import-time actor routing."""

    __tablename__ = 'grants'
    __storable__ = False
    name: str = Field(default='grants')


class SourceTool(ActorModel, auto_register=False):
    """Declare a second synthetic provisioning target."""

    __tablename__ = 'sources'
    __storable__ = False
    name: str = Field(default='sources')


class WebToolProvider(ActorModel, auto_register=False):
    """Declare the replacement target used during reconciliation."""

    __tablename__ = 'web_tools'
    __storable__ = False
    name: str = Field(default='web_tools')


class Notebook(NoteMixin, ActorModel, auto_register=False):
    """Select native host Notes independently of execution history."""

    __tablename__ = "bootstrap_notebooks"
    __storable__ = True


@pytest.fixture(autouse=True)
def bootstrap_state(memory_storage, monkeypatch):
    """Isolate app routes, auth and storage alongside shared registries."""
    # 0. Preserve bindings that real app construction mutates process-wide.
    saved_routes = list(router.routes)
    saved_auth = (auth._jwt_secret, auth._jwt_expiry_hours)
    monkeypatch.setattr(config, "DEBUG", False)
    for model in (AgentActor, AgentTool, Notebook, TTX, Note, Thread, Message):
        monkeypatch.setattr(
            model, "storage", getattr(model, "storage", None), raising=False,
        )
    monkeypatch.setattr(AgentActor, "_subscribers", [])
    router.routes[:] = []
    try:
        yield memory_storage
    finally:
        # 1. Shared fixtures restore registries/caches and close owned storage.
        router.routes[:] = saved_routes
        auth._jwt_secret, auth._jwt_expiry_hours = saved_auth


def _register_agent_models(storage):
    """Bind synthetic tool targets and native configuration to one database."""
    # 0. Register only the declarations needed by direct provisioning tests.
    register_model(GrantTool, storage=storage)
    register_model(SourceTool, storage=storage)
    register_model(WebToolProvider, storage=storage)
    register_model(AgentTool, storage=storage)
    register_model(AgentActor, storage=storage)


def _assistant_config(tools=None):
    """Return synthetic offline assistant configuration for selected tools."""
    return {
        'key': 'assistant',
        'name': 'Assistant',
        'prompt': 'Help with grants.',
        'llm': 'test',
        'constraints': {'max_iterations': 5},
        'tools': tools or [
            {'target': 'grants', 'description': 'Grant CRUD'},
            {'target': 'sources', 'description': 'Source listing'},
        ],
        'featured': True,
    }


def test_package_imports_do_not_register_storage(tmp_path):
    """Fresh optional-package imports leave model registration inactive."""
    # 0. Use a fresh interpreter so collection-time imports cannot mask effects.
    script = (
        "from n3tx_core.utils.registrar import registered_models\n"
        "assert not registered_models\n"
        "import n3tx_threads\n"
        "assert not registered_models\n"
        "import n3tx_agents\n"
        "assert not registered_models\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path, capture_output=True,
        text=True, timeout=30,
        env={
            **os.environ, "N3TX_DEBUG": "false",
            "N3TX_SQLITE_DB": str(tmp_path / "imports.sqlite3"),
        },
    )
    # 1. Importing declarations neither registers models nor opens SQLite.
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / "imports.sqlite3").exists()


def test_imported_packages_do_not_activate_unselected_models(bootstrap_state):
    """An unrelated app stays empty even when optional packages are imported."""
    # 0. Collection has already imported agents and threads; select no models.
    app = create_app(models=[], storage=bootstrap_state, ssr=False)
    # 1. Package availability must not leak infrastructure into this app.
    assert registered_models == {}
    paths = app.openapi()["paths"]
    assert not {"/ttx", "/notes", "/threads", "/messages"} & paths.keys()


@pytest.mark.parametrize("capability", ["__agent__", "__thread_roots__"])
@pytest.mark.parametrize("explicit_ttx", [False, True])
def test_raw_execution_flags_select_only_ttx(
    bootstrap_state, capability, explicit_ttx,
):
    """Raw execution flags select TTX without injected mixins."""

    class ExecutionHost(ProtoModel):
        """Select a raw execution flag only after model declaration."""

        __tablename__ = "execution_hosts"

    # 0. Avoid injected agent/capture behavior while selecting the raw contract.
    setattr(ExecutionHost, capability, True)
    builder = N3TXApp(storage=bootstrap_state, ssr=False).model(ExecutionHost)
    if explicit_ttx:
        builder.model(TTX)
    app = builder.build()
    # 1. The final registry contains exactly one canonical execution model.
    assert registered_models == {
        "execution_hosts": ExecutionHost, "ttx": TTX,
    }
    assert TTX.storage is bootstrap_state
    assert TTX.list() == []
    paths = app.openapi()["paths"]
    assert "/ttx" in paths
    assert not {"/notes", "/threads", "/messages"} & paths.keys()


def test_notes_and_agent_select_independent_infrastructure(bootstrap_state):
    """A mixed app adds Note and TTX without enabling User DM models."""
    # 0. Select real host Notes and a concrete native agent declaration.
    app = create_app(
        models=[Notebook, AgentActor], storage=bootstrap_state, ssr=False,
    )
    # 1. Each selected capability retains its own storage and public routes.
    assert registered_models == {
        "bootstrap_notebooks": Notebook, "agents": AgentActor,
        "notes": Note, "ttx": TTX,
    }
    assert Note.storage is TTX.storage is bootstrap_state
    assert Note.list() == TTX.list() == []
    paths = app.openapi()["paths"]
    assert {"/notes", "/ttx"} <= paths.keys()
    assert not {"/threads", "/messages"} & paths.keys()


def test_empty_app_agent_selects_ttx_without_agent_models(bootstrap_state):
    """An explicit empty assistant config selects storage, not provisioning."""
    # 0. Empty configuration is explicit selection despite its falsey value.
    app = create_app(
        models=[], storage=bootstrap_state, app_agent={}, ssr=False,
    )
    # 1. No AgentActor/AgentTool declarations or records are needed or invented.
    assert registered_models == {"ttx": TTX}
    assert TTX.storage is bootstrap_state
    assert TTX.list() == []
    paths = app.openapi()["paths"]
    assert "/ttx" in paths
    assert not {"/agents", "/notes", "/threads", "/messages"} & paths.keys()


class TestProvisionAppAgent:
    """Protect idempotent provisioning through native registration and build."""

    def test_creates_and_reconciles_agent(self, bootstrap_state):
        """Reuse one assistant identity while replacing its ordered tool set."""
        # 0. Register native configuration against disposable SQLite.
        _register_agent_models(bootstrap_state)
        # 1. Create and reconcile through the supported provisioning function.
        created = provision_app_agent(_assistant_config(), registered_models)
        assert created.system_key == 'assistant'
        assert created.name == 'Assistant'
        assert sorted(tool.target for tool in created.tools) == [
            'grants', 'sources',
        ]
        updated = provision_app_agent(
            _assistant_config(tools=[{
                'target': 'web_tools', 'description': 'Web ops',
            }]),
            registered_models,
        )
        assert updated.id == created.id
        # 2. Reconciliation updates rather than duplicates the saved assistant.
        agents = AgentActor.list()
        agent_rows = (
            agents.get('data', agents) if isinstance(agents, dict) else agents
        )
        assert len(agent_rows) == 1
        assert [tool.target for tool in updated.tools] == ['web_tools']

    def test_rejects_unknown_tool_target(self, bootstrap_state):
        """Reject undeclared tool targets before writing configuration rows."""
        # 0. Register valid declarations but supply an unknown tool target.
        _register_agent_models(bootstrap_state)
        # 1. Invalid configuration fails without partial assistant/tool writes.
        with pytest.raises(RuntimeError, match='unknown tool targets'):
            provision_app_agent(
                _assistant_config(tools=[{
                    'target': 'organizations', 'description': 'Org access',
                }]),
                registered_models,
            )
        assert AgentActor.list() == AgentTool.list() == []

    def test_create_app_bootstrap_provisions_agent(self, bootstrap_state):
        """Bootstrap selects history and persists the requested assistant."""
        # 0. Supply every required target and native configuration declaration.
        app = create_app(
            models=[
                GrantTool, SourceTool, WebToolProvider, AgentTool, AgentActor,
            ],
            storage=bootstrap_state,
            app_agent=_assistant_config(),
            name='Provision Test',
            ssr=False,
        )
        # 1. Bootstrap stores configuration and execution infrastructure only.
        assert registered_models == {
            'grants': GrantTool, 'sources': SourceTool,
            'web_tools': WebToolProvider, 'agent_tools': AgentTool,
            'agents': AgentActor, 'ttx': TTX,
        }
        assert "/ttx" in app.openapi()["paths"]
        assert TTX.storage is bootstrap_state
        agents = AgentActor.list()
        rows = (
            agents.get('data', agents) if isinstance(agents, dict) else agents
        )
        assert len(rows) == 1
        assert rows[0].system_key == 'assistant'
        assert [tool.target for tool in rows[0].tools] == ['grants', 'sources']
        assert TTX.list() == []

    @pytest.mark.parametrize("selected,missing", [
        ([], "AgentActor"),
        ([AgentActor], "AgentTool"),
        ([AgentTool], "AgentActor"),
    ])
    def test_bootstrap_rejects_missing_provisioning_models(
        self, bootstrap_state, selected, missing,
    ):
        """Nonempty assistant config requires both configuration models."""
        # 0. Exercise real bootstrap with incomplete explicit declarations.
        with pytest.raises(
            RuntimeError, match=f"requires registered {missing} model",
        ):
            create_app(
                models=selected, storage=bootstrap_state,
                app_agent=_assistant_config(), ssr=False,
            )
        # 1. Infrastructure selection does not silently invent missing models.
        assert registered_models == {
            **{model.__tablename__: model for model in selected}, "ttx": TTX,
        }
        assert TTX.list() == []
        for model in selected:
            assert model.list() == []


# Changelog (Python has no native block-comment syntax).
# - 2026-12-24: Cover real capability-scoped bootstrap, import-only inactivity,
#   raw execution flags, mixed Notes/agents, empty assistant selection and
#   missing provisioning models with isolated routes/auth and disposable SQLite.
#   Preserve provisioning reconciliation and unknown-target denial coverage.
