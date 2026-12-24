"""AgentMixin — own model execution policy via __agent__ and Matrix.

API: __bootstrap__(models, options) selects TTX and optional provisioning.
ctx(), tools(), run_config(task, **kwargs) resolve trusted policy.
await agentic(task, *, ttx=None, **kwargs) returns a result dictionary;
agentic_stream yields events. AGENTIC routes to run/run_stream with saved TTX.
await GENERATE(data, instructions=None, tools=None, user=None, scope=None)
returns an extracted instance or None without issuing CREATE.

Import n3tx_agents before declaring __agent__ models and register TTX storage.
AGENTIC requires an explicit callee AccessRule. GENERATE uses the receiving
model's action policy on HTTP and Matrix and always requires a caller ID.
Boundary: AGENTIC commands never select providers, prompts, tools or retries.
Trusted CallConfig crosses Matrix in task-local Python state. History policy
is separate from fresh application business guards. AGENTIC is Matrix-only.
Usage: draft = await Prospect.GENERATE("Ada", user=caller)"""

import json
import logging
from functools import partial

from pydantic_core import to_jsonable_python
from typing_extensions import Self

from n3tx_core import config
from n3tx_core.authorize import (
    AccessContext, AccessDenied, AccessRule, DefaultResolver,
)
from n3tx_core.models.proto_schema import run_pipeline
from n3tx_core.models.ref import Ref
from n3tx_core.utils.decorators import expose_route
from n3tx_core.utils.descriptors import fullmethod
from n3tx_core.utils.erroring import MethodError
from n3tx_core.utils.introspection import get_fk_list_fields
from n3tx_actors.tx import TX
from n3tx_threads import TTX

from .agent import Agent, CallConfig, _trusted_call
from .history import _assert_scope
from .utils import _agent_addr, _build_instance_text, _caller_user


logger = logging.getLogger("n3tx.agents")


def _validate_options(options: dict, *, runtime: bool = False) -> None:
    """Reject unknown options instead of silently creating new history."""
    allowed = {"llm"} if runtime else {
        "prompt", "tools", "user", "constraints", "result_type", "llm", "scope",
    }
    unknown = options.keys() - allowed
    if unknown:
        names = ", ".join(sorted(unknown))
        raise TypeError(f"Unsupported agent call arguments: {names}")


def _authorize_agentic(target, user) -> None:
    """Require explicit callee policy before configuration or history reads."""
    cls = target if isinstance(target, type) else type(target)
    access = getattr(cls, "__access__", {})
    if not isinstance(access, dict) or not isinstance(
        access.get("AGENTIC"), AccessRule,
    ):
        raise PermissionError("AGENTIC is not enabled for this actor")
    # 0. Missing callers retain native trusted-internal semantics only.
    caller = _caller_user(user)
    if caller is not None:
        try:
            DefaultResolver().authorize(AccessContext(
                user=caller, action="AGENTIC", model_class=cls,
                resource=None if isinstance(target, type) else target,
            ))
        except AccessDenied as error:
            raise PermissionError("Access denied for AGENTIC") from error


def _record_return(target, owner: TTX, result: dict) -> None:
    """Attach the guarded result as JSON evidence without runtime metadata."""
    cls = target if isinstance(target, type) else type(target)
    # 0. SDK messages already have one codec journal; do not duplicate them.
    payload = {key: value for key, value in result.items() if key != "messages"}
    owner.ATTACH(TTX.from_tx(TX(
        "RETURN", _agent_addr(target, cls), f"ttx/{owner.id}",
        data=to_jsonable_python(payload),
    )))


class AgentMixin:
    """Model policy, Matrix admission and guarded native execution.

    API: ctx/tools/run_config resolve policy; agentic routes through Matrix;
    AGENTIC authorizes and calls run, retaining application run overrides.
    Streaming mirrors the same ownership, caller and trusted-config boundary.
    Compose through __agent__ before defining models; register TTX storage.
    Applications must explicitly declare AGENTIC and keep fresh domain guards
    in run/run_stream. History ownership never grants business access."""

    @staticmethod
    def __bootstrap__(models, options):
        """Select history and defer explicit provisioning until tables exist."""
        # 0. Importing the capability alone must not install history.
        assistant = options.pop("app_agent", None)
        if assistant is None and not any(
            getattr(model, "__agent__", False)
            or getattr(model, "__thread_roots__", False)
            for model in models
        ):
            return (), None
        # 1. Empty configuration selects storage without writing a profile.
        if not assistant:
            return (TTX,), None
        from .app_agent import provision_app_agent

        return (TTX,), partial(provision_app_agent, assistant)

    @fullmethod
    def ctx(target) -> str:
        """Build schema and instance context under model prompt policy."""
        # 0. Resolve the model's native schema projection.
        cls = target if isinstance(target, type) else type(target)
        flag = getattr(cls, "__agent__", False)
        conf = flag if isinstance(flag, dict) else {}
        cleaned = run_pipeline(cls, pipeline="llm")
        table = getattr(cls, "__tablename__", cls.__name__)
        context = (
            f"You operate on {cls.__name__} entities (table: {table}).\n\n"
            f"Schema:\n{json.dumps(cleaned, indent=2)}"
        )
        # 1. Add trusted prompt and instance data without changing storage.
        if conf.get("prompt"):
            context = conf["prompt"] + "\n\n" + context
        if not isinstance(target, type):
            context += _build_instance_text(target)
        return context

    @fullmethod
    def tools(target) -> list:
        """Select model, neighboring and explicit tool actor addresses."""
        cls = target if isinstance(target, type) else type(target)
        flag = getattr(cls, "__agent__", False)
        conf = flag if isinstance(flag, dict) else {}
        addresses = []
        # 0. Discovery selects capabilities; it never grants execution access.
        if conf.get("self_tools", True):
            addresses.append(getattr(cls, "__tablename__", cls.__name__))
        if conf.get("neighbors", True):
            for _, model in get_fk_list_fields(cls):
                if hasattr(model, "__tablename__"):
                    addresses.append(model.__tablename__)
        addresses.extend(conf.get("tools", []))
        return list(dict.fromkeys(addresses))

    @fullmethod
    def run_config(target, task: str, **kwargs) -> CallConfig:
        """Resolve defaults, model policy and trusted Python call overrides."""
        _validate_options(kwargs)
        cls = target if isinstance(target, type) else type(target)
        flag = getattr(cls, "__agent__", False)
        conf = flag if isinstance(flag, dict) else {}
        # 0. Merge only server-side runtime inputs, independently of routing.
        constraints = dict(config.AGENT_DEFAULTS.get("constraints", {}))
        constraints.update(conf.get("constraints", {}))
        constraints.update(kwargs.get("constraints", {}))
        return CallConfig(
            task=task, prompt=kwargs.get("prompt") or target.ctx(),
            tools=kwargs["tools"] if "tools" in kwargs else target.tools(),
            user=kwargs.get("user"), constraints=constraints,
            result_type=kwargs.get("result_type") or conf.get("result_type"),
            llm=kwargs.get("llm"), has_llm_override="llm" in kwargs,
            scope=kwargs.get("scope"),
        )

    @fullmethod
    async def agentic(
        target, task: str, *, ttx: TTX | None = None, **kwargs,
    ) -> dict:
        """Create or resume an authorized root and execute through Matrix."""
        # 0. Callee admission precedes history, context and provider projection.
        _validate_options(kwargs)
        _authorize_agentic(target, kwargs.get("user"))
        owner = (
            Agent.create_history(
                target, user=kwargs.get("user"), scope=kwargs.get("scope"),
            ) if ttx is None else Agent.authorize_history(
                ttx, user=kwargs.get("user"), action="update",
                scope=kwargs.get("scope"),
            )
        )
        call = target.run_config(task, **kwargs)
        return await Agent.invoke(target, call, ttx=owner)

    @classmethod
    def generation_prompt(cls, instructions: str = None) -> str:
        """Share the native extraction prompt with bounded application calls."""
        return (
            f"{cls.ctx()}\n\n"
            f"Extract one {cls.__name__} from the supplied data.\n"
            "If tools can provide external missing information (search the "
            "web, adjacent records, etc) use them appropriately\n"
            "Never invent information. Return null if insufficient.\n"
            f"{instructions or ''}"
        )

    @classmethod
    @expose_route("/generate", methods=["POST"])
    async def GENERATE(
        cls, data: str | dict[str, object], instructions: str = None,
        tools: list[str] = None, user: dict = None, scope: str = None,
    ) -> Self | None:
        """Return the extracted model or None; the caller decides to save."""
        # 0. Even a public model policy cannot enable anonymous inference.
        if not user or not user.get("user_id"):
            raise MethodError("GENERATE requires a caller", 403)
        if not isinstance(data, (str, dict)):
            raise MethodError("Expected text or a JSON object", 400)
        if tools is None:
            tools = []
        allowed = cls.tools() if tools else ()
        if not isinstance(tools, list) or any(
            tool not in allowed for tool in tools
        ):
            raise MethodError(
                "Requested tool is not enabled for this model", 400,
            )
        # 1. Ask for a typed record, allowing insufficient evidence.
        result = await cls.agentic(
            json.dumps(data, ensure_ascii=False),
            prompt=cls.generation_prompt(instructions),
            tools=tools, user=user, result_type=cls | None,
            scope=scope,
        )
        return result["answer"]

    @fullmethod
    async def AGENTIC(target, data: dict, tx: TX):
        """Adapt bounded native commands to the callee's guarded run seam."""
        from .threaded_mixin import _ttx_execution

        # 0. Transport caller is authoritative; body identity is ignored.
        if not isinstance(data, dict) or set(data) - {
            "task", "ttx_ref", "id", "scope", "user", "stream",
        }:
            raise ValueError("Unsupported AGENTIC command arguments")
        task = data.get("task")
        if not isinstance(task, str) or not task.strip():
            raise ValueError("AGENTIC requires a nonblank task")
        if "stream" in data and type(data["stream"]) is not bool:
            raise ValueError("AGENTIC stream must be a boolean")
        cls = target if isinstance(target, type) else type(target)
        ident = data.get("id")
        if ident is not None:
            if type(ident) is not int or ident <= 0:
                raise ValueError("AGENTIC requires a positive instance ID")
            target = cls.get(ident)
            if target is None:
                raise ValueError("AGENTIC target is unavailable")
        caller = _caller_user(tx.meta.get("user"))
        _authorize_agentic(target, caller)
        # 1. Reload the declared owner before any overridable configuration.
        owner = Agent.get_history(
            data.get("ttx_ref"), user=caller, action="update",
        )
        _assert_scope(owner.data["scope"], data.get("scope"))
        trusted = _trusted_call.get()
        if trusted is None:
            call = target.run_config(task, user=caller, scope=data.get("scope"))
        else:
            address, owner_id, call = trusted
            if (
                not isinstance(call, CallConfig) or owner_id != owner.id
                or address != _agent_addr(target, cls) or address != tx.target
                or call.task != task or _caller_user(call.user) != caller
                or call.scope != data.get("scope")
            ):
                raise ValueError("Trusted AGENTIC call does not match command")
        # 2. Remove ingress metadata before ActorModel creates native replies.
        tx.meta = {
            key: value for key, value in tx.meta.items()
            if key in {"user", "req", "seq", "stream", "stream_end"}
        }
        if data.get("stream", False):

            async def stream():
                """Retain owner context throughout guarded stream iteration."""
                with _ttx_execution(owner):
                    async for chunk in target.run_stream(
                        **call.runtime_args(), ttx=owner,
                    ):
                        if chunk.get("name") in {"done", "error"}:
                            _record_return(target, owner, chunk["data"])
                        yield chunk

            return stream()
        # 3. Run overrides retain whole-business save and validation behavior.
        with _ttx_execution(owner):
            result = await target.run(**call.runtime_args(), ttx=owner)
            _record_return(target, owner, result)
            return result

    @fullmethod
    async def run(
        target, task: str, prompt: str, tools: list,
        user: dict = None, constraints: dict = None, result_type=None,
        scope: Ref | None = None, *, ttx: TTX, **kwargs,
    ) -> dict:
        """Prepare and execute trusted inputs with a mandatory saved owner.

        This is the internal execution seam, not an ingress permission gate.
        Applications override it for fresh domain guards and save behavior."""
        # 0. Preserve backend-selected models, tools, result types and retries.
        _validate_options(kwargs, runtime=True)
        call = CallConfig(
            task=task, prompt=prompt, tools=tools, user=user,
            constraints=constraints or {}, result_type=result_type,
            llm=kwargs.get("llm"), has_llm_override="llm" in kwargs,
            scope=scope,
        )
        prepared = await Agent.prepare(target, call, ttx=ttx)
        return await Agent.run(prepared, task)

    @fullmethod
    async def agentic_stream(
        target, task: str, *, ttx: TTX | None = None, **kwargs,
    ):
        """Create/resume an authorized root and stream through native Matrix."""
        # 0. Apply the same callee/root admission before building context.
        _validate_options(kwargs)
        _authorize_agentic(target, kwargs.get("user"))
        owner = (
            Agent.create_history(
                target, user=kwargs.get("user"), scope=kwargs.get("scope"),
            ) if ttx is None else Agent.authorize_history(
                ttx, user=kwargs.get("user"), action="update",
                scope=kwargs.get("scope"),
            )
        )
        call = target.run_config(task, **kwargs)
        async for chunk in Agent.invoke_stream(target, call, ttx=owner):
            yield chunk

    @fullmethod
    async def run_stream(
        target, task: str, prompt: str, tools: list,
        user: dict = None, constraints: dict = None, result_type=None,
        scope: Ref | None = None, *, ttx: TTX, **kwargs,
    ):
        """Stream the same prepared SDK loop; explicit early close is unsafe."""
        _validate_options(kwargs, runtime=True)
        call = CallConfig(
            task=task, prompt=prompt, tools=tools, user=user,
            constraints=constraints or {}, result_type=result_type,
            llm=kwargs.get("llm"), has_llm_override="llm" in kwargs,
            scope=scope,
        )
        # 0. Retain native error events without another execution/retry loop.
        try:
            prepared = await Agent.prepare(target, call, ttx=ttx)
            async for chunk in Agent.run_stream(prepared, task):
                yield chunk
        except Exception as error:
            yield {
                "name": "error",
                "data": {"message": str(error), "code": 500},
                "meta": {"stream": True, "error": True, "seq": 0},
            }


# Changelog (Python has no block-comment syntax).
# - 2026-12-12: Forward optional GENERATE scope to native history.
# - 2026-12-12: Return the GENERATE answer without issuing CREATE.
# - 2026-12-12: Resolve allowed tools once per GENERATE request.
# - 2026-12-12: Flatten GENERATE inputs and update its extraction prompt.
# - 2026-12-11: Add GENERATE over native AGENTIC and CREATE.
# - 2026-11-11: Route all policy calls through native Matrix AGENTIC and guarded
#   run overrides; require TTX state and retain trusted bounded configuration.
# - 2026-11-11: Carry explicit TTX owners through guarded native execution;
#   add a Matrix-only AGENTIC adapter gated by explicit per-callee policy.
#   Preserve legacy callers, context restoration and native streaming.
# - 2026-10-31: Forward explicit business scope through native agent adapters.
#   Normalize documentation and source layout.
# - 2026-12-23: Resolve GENERATE access on the receiving model.
# - 2026-12-23: Assert command scope on the freshly authorized AGENTIC root.
# - 2026-12-24: Select execution storage and explicit assistant provisioning.
