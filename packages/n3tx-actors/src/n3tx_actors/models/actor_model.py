"""ActorModel — adapt inbox TXs to native model operations and replies.

Actor owns routing; ProtoModel supplies schema and validation; StorableMixin
owns persistence. Opted-in mixins may extend handler_crud before fallback.

API Surface:
    await handler(tx: TX) → None; dispatch CRUD or actions and send a reply
    handler_crud(tx: TX) → native result or TX error under resource policy
    ref(address, *, matrix=None, user=None) → remote model handle
    _authorize(action, tx, resource=None) → denial or None
    _publish_lifecycle(event, data) → schedule subscriber TX on the loop

TX data and metadata → correlated reply, stream or error.
Register storage for persistent models and register actor targets for routing.
Exposed actions reserve the named user argument for trusted tx.meta.user;
body identity is ignored. Concrete storable
caller annotations load by authenticated ID; other annotations receive a copy
of the identity dictionary. Missing identity supplies None, not authentication.
Transport boundaries must establish trusted metadata and enforce ingress policy.
LIST and actions enforce policy for all callers including {}; None is internal.

Ordinary (data, tx) handlers do not receive automatic caller injection.

Usage:
    class Product(ActorModel):
        __tablename__ = 'products'
        __storable__ = True
        name: str = Field(min_length=1, max_length=200)

    # After registering storage and routing:
    # reply = await root.request(TX(
    #     'create', root.addr, 'products', {'name': 'Pen'}, {'user': caller},
    # ))
    # if not reply.is_error:
    #     print(reply.data)"""

import asyncio
import inspect
import logging
from copy import deepcopy
from functools import partial
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, ValidationError

from n3tx_actors.actor import Actor
from n3tx_core.authorize import AccessContext, AccessDenied, DefaultResolver
from n3tx_core.utils.descriptors import fullmethod, fullproperty
from n3tx_core.utils.decorators import exposed_method_info
from n3tx_actors.tx import TX
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.models.storable_mixin import StorableMixin
from n3tx_core.utils.erroring import MethodError

logger = logging.getLogger('n3tx.actors')

# Sentinel — distinguishes "not a CRUD message" from legitimate None returns
_NOT_HANDLED = object()

# CRUD message names handled by handler_crud
_CRUD_OPS = frozenset({'schema', 'create', 'get', 'list', 'update', 'delete'})


def _parse_populate_from_data(data: dict):
    """Parse populate/depth from TX.data into a PopulateSpec (or None)."""
    populate_str = data.get('populate')
    depth_int = data.get('depth')
    if populate_str is None and depth_int is None:
        return None
    from n3tx_core.utils.populate import parse_populate
    return parse_populate(populate_str, depth_int)


class ActorModel(Actor, ProtoModel):
    """ActorModel — model schema, optional storage and actor dispatch.

    MRO: Product → ActorModel → Actor → ProtoModel → PydanticBaseModel

    API Surface:
        handler()       — Route CRUD/actions and inject metadata-derived user
        handler_crud()  — Adapt schema/create/get/list/update/delete TXs
        ref()           — Create a remote reference without model construction

    The split: native primitives own storage/schema; this class adapts messages.
    Exposed actions receive named callers from metadata, never action data.
    Caller injection is not a new permission gate. CRUD retains resource checks
    and lifecycle publication; trusted messages without callers retain their
    existing internal authorization semantics for CRUD."""

    model_config = ConfigDict(
        ignored_types=(fullmethod, fullproperty),
        arbitrary_types_allowed=True,
        extra='allow',
    )

    _subscribers: ClassVar[list] = []

    @classmethod
    def ref(cls, address, *, matrix=None, user=None):
        """Return an explicit handle for calling this model at a ref address.

        This keeps model construction (`Artifact(...)`) distinct from remote or
        remote identity handles (`Artifact.ref('https://.../Artifact/42')`)."""
        from n3tx_actors.remote_proxy import RemoteRef
        return RemoteRef(address, model_cls=cls, matrix=matrix, user=user)

    # ── Handler override ──

    @fullmethod
    async def handler(target, tx: TX) -> None:
        """Adapt CRUD or dispatch actions with metadata-derived callers."""
        cls = target if isinstance(target, type) else target.__class__
        # 0. Preserve the receiver for fullmethod capability overrides.
        result = target.handler_crud(tx)
        if result is not _NOT_HANDLED:
            try:
                if isinstance(result, TX):
                    await target.send(result)
                elif isinstance(result, (dict, list)):
                    await target.send(tx.reply(data=result))
                elif isinstance(result, BaseModel):
                    await target.send(tx.reply(data=result.model_dump()))
                elif result is not None:
                    await target.send(tx.reply(data=result))
                else:
                    await target.send(tx.reply())
            except Exception as e:
                logger.error(
                    f"[{target.addr}] Error dispatching {tx.name}: {e}",
                )
                if tx.is_error:
                    # ERROR is routable, but terminal. If dispatching an ERROR
                    # response fails, do not generate another ERROR in return.
                    return
                await target.send(tx.error(str(e)))
        else:
            # Generic fallback for exposed methods and other messages.
            method = getattr(target, tx.name, None)
            exposed = exposed_method_info(cls, tx.name)
            if exposed is not None:
                method = exposed.bound
            if method and callable(method):
                try:
                    data = tx.data or {}
                    is_exposed = exposed is not None or hasattr(
                        method, '__endpoint__',
                    )

                    if is_exposed:
                        # @expose_route method: unpack data as kwargs.
                        # Instance methods need 'self' resolved from id in data.
                        from inspect import signature as get_sig
                        from typing import get_type_hints
                        from n3tx_core.utils.materialize import (
                            materialize_arg, materialize_http_arg,
                        )
                        signature_target = (
                            exposed.func if exposed is not None else method
                        )
                        sig = get_sig(signature_target)
                        is_instance = (
                            exposed.requires_instance if exposed is not None
                            else 'self' in sig.parameters
                        )

                        instance = None
                        if is_instance:
                            entity_id = data.get('id')
                            if not entity_id:
                                await target.send(tx.error(
                                    "'id' required for instance method",
                                    code=400,
                                ))
                                return
                            instance = cls.get(entity_id)
                            if not instance:
                                await target.send(tx.error(
                                    f"{cls.__name__} {entity_id} not found",
                                    code=404,
                                ))
                                return

                        # Tier 2 auth: final method access check happens after
                        # instance resolution so resource-dependent rules such
                        # as OWNER and Where evaluate against the target row.
                        user = tx.meta.get('user')
                        if user is not None:
                            endpoint = (
                                exposed.endpoint if exposed is not None
                                else method.__endpoint__
                            )
                            ctx = AccessContext(user, tx.name, cls, instance)
                            try:
                                DefaultResolver().authorize(
                                    ctx, explicit=endpoint.get('access'),
                                )
                            except AccessDenied:
                                # Preserve NetworkAPI's anonymous challenge
                                # when a row-dependent check was deferred.
                                if (
                                    tx.meta.get('http_args')
                                    and not ctx.is_authenticated
                                ):
                                    denial = tx.error(
                                        "Authentication required", code=401,
                                    )
                                else:
                                    denial = tx.error("Access denied", code=403)
                                await target.send(denial)
                                return
                        # 0. Caller identity never comes from action data.
                        type_hints = get_type_hints(signature_target)
                        kwargs = {
                            k: v for k, v in data.items()
                            if k not in ('id', 'user')
                        }
                        for arg_name, arg_value in list(kwargs.items()):
                            if tx.meta.get('http_args'):
                                kwargs[arg_name] = await materialize_http_arg(
                                    arg_name, arg_value,
                                    type_hints.get(arg_name, str), user=user,
                                )
                                continue
                            expected_type = type_hints.get(arg_name)
                            if expected_type is None:
                                continue
                            kwargs[arg_name] = await materialize_arg(
                                arg_value,
                                expected_type,
                                user=user,
                                context={'tx': tx, 'param': arg_name},
                            )

                        # 1. Inject only an explicitly named user parameter.
                        if 'user' in sig.parameters:
                            caller = None
                            if user and user.get('user_id'):
                                caller = deepcopy(user)
                                caller_type = type_hints.get('user')
                                if (
                                    isinstance(caller_type, type)
                                    and issubclass(
                                        caller_type, StorableMixin,
                                    )
                                ):
                                    caller = caller_type.get(user['user_id'])
                                    if caller is None:
                                        raise MethodError(
                                            "Caller is unavailable", 403,
                                        )
                            kwargs['user'] = caller

                        if is_instance:
                            result = method(instance, **kwargs)
                        else:
                            result = method(**kwargs)
                    else:
                        # Non-exposed method: original (data, tx) signature
                        if asyncio.iscoroutinefunction(method):
                            result = await method(data, tx)
                        else:
                            result = method(data, tx)
                except Exception as e:
                    logger.error(f"[{target.addr}] Error in {tx.name}: {e}")
                    if tx.is_error:
                        # ERROR remains catchable by actors, but failed ERROR
                        # handlers are terminal to prevent recursive bounces.
                        return
                    await target.send(tx.exception(e))
                    return

                # 2. Preserve declared action errors without exposing arbitrary
                # exceptions from the coroutine to the caller.
                if asyncio.iscoroutine(result):
                    try:
                        result = await result
                    except MethodError as error:
                        if not tx.is_error:
                            await target.send(tx.exception(error))
                        return

                if tx.name == 'ERROR':
                    # ERROR handlers are catch blocks. Run them for side
                    # effects, but never wrap returned values into
                    # ERROR_RESPONSE or other outbound replies.
                    return

                # Streaming: handler returned an async generator
                if inspect.isasyncgen(result):
                    seq = 0
                    try:
                        async for chunk in result:
                            chunk_data = (
                                chunk if isinstance(chunk, dict)
                                else {'chunk': chunk}
                            )
                            await target.send(tx.chunk(chunk_data, seq))
                            seq += 1
                        await target.send(tx.end(seq=seq))
                    except Exception as e:
                        logger.error(
                            f"[{target.addr}] Stream error in {tx.name}: {e}",
                        )
                        await target.send(tx.exception(e))
                    return

                if isinstance(result, TX):
                    await target.send(result)
                elif isinstance(result, (dict, list)):
                    await target.send(tx.reply(data=result))
                elif isinstance(result, BaseModel):
                    await target.send(tx.reply(data=result.model_dump()))
                elif isinstance(result, str):
                    import json
                    try:
                        parsed = json.loads(result)
                        await target.send(tx.reply(data=parsed))
                    except (json.JSONDecodeError, TypeError):
                        await target.send(tx.reply(data=result))
                elif result is not None:
                    await target.send(tx.reply(data=result))
                elif tx.name == 'LIFECYCLE':
                    return
                else:
                    await target.send(tx.reply())
            else:
                # Drop errors and responses — sending an error in response
                # to an error creates infinite bounce loops between actors.
                if tx.is_error or tx.name.endswith('_RESPONSE'):
                    addr = (
                        target.addr if not isinstance(target, type)
                        else target.__addr__
                    )
                    logger.debug(
                        "[%s] Dropped unhandled %s from %s",
                        addr, tx.name, tx.source,
                    )
                    return
                await target.send(tx.error(f"Unhandled message: {tx.name}"))

    # ── Tier 2: Handler-level authorization ──

    @classmethod
    def _authorize(cls, action: str, tx: TX, resource=None):
        """Tier 2 auth guard — full ABAC check with resource context.

        Evaluates __access__ rules against tx.meta['user']. Called inside
        handler_crud after the resource instance is fetched, enabling
        resource-dependent rules (OWNER) that Tier 1 interceptors can't check.

        Returns error TX if denied, None if authorized.
        Internal messages (no meta.user) pass through unchecked."""
        user = tx.meta.get('user')
        if user is None:
            return None  # Internal message — no auth context

        access = getattr(cls, '__access__', None)
        if not access:
            return None  # No access rules declared

        resolver = DefaultResolver()
        rule = resolver.resolve_rule(cls, action)

        ctx = AccessContext(
            user=user, action=action, model_class=cls, resource=resource,
        )
        if not rule.evaluate(ctx):
            return tx.error("Access denied", code=403)
        return None

    # ── CRUD adapter ──

    @classmethod
    def handler_crud(cls, tx: TX):
        """Adapt TX messages to StorableMixin method signatures.

        Returns a result (dict, TX, or value) for CRUD messages,
        or _NOT_HANDLED sentinel for everything else.

        Tier 2 auth: after fetching the resource instance, checks __access__
        rules with resource context (enables OWNER evaluation)."""
        name = tx.name.lower()
        data = tx.data or {}

        if name not in _CRUD_OPS:
            return _NOT_HANDLED

        try:
            if name == 'schema':
                return cls.schema()

            elif name == 'create':
                denied = cls._authorize('create', tx)
                if denied:
                    return denied
                instance = cls(**data)
                result = cls.create(instance)
                if result:
                    cls._publish_lifecycle(
                        'after_create', result.model_response(),
                    )
                    return result.model_response()
                return tx.error("Create failed", code=409)

            elif name == 'get':
                entity_id = data.get('id')
                if not entity_id:
                    return tx.error("'id' required", code=400)
                populate = _parse_populate_from_data(data)
                result = cls.get(entity_id, populate=populate)
                if not result:
                    return tx.error(
                        f"{cls.__name__} {entity_id} not found", code=404,
                    )
                denied = cls._authorize('read', tx, resource=result)
                if denied:
                    return denied
                return result.model_response()

            elif name == 'list':
                # 0. Only an absent caller bypasses collection policy.
                user = tx.meta.get('user')
                restriction = tx.meta.get('sql_filter')
                if user is not None:
                    try:
                        restriction = DefaultResolver().sql_filter_for(
                            AccessContext(user, 'list', cls),
                            restriction=restriction,
                        )
                    except AccessDenied:
                        return tx.error("Access denied", code=403)
                # 1. Native where and paging operate within this restriction.
                populate = _parse_populate_from_data(data)
                list_kwargs = dict(
                    sql_filter=restriction,
                    limit=data.get('limit'),
                    offset=data.get('offset'),
                    populate=populate,
                )
                for ordering in ('order_asc', 'order_desc'):
                    if data.get(ordering) is not None:
                        list_kwargs[ordering] = data[ordering]
                if 'where' in data:
                    if not isinstance(data['where'], dict):
                        return tx.error('where must be an object', code=422)
                    list_kwargs['where'] = data['where']
                try:
                    result = cls.list(**list_kwargs)
                except ValueError as exc:
                    return tx.error(str(exc), code=422)
                # Serialize instances with native $schema/$id identities.
                _ser = lambda r: (
                    r.model_response() if hasattr(r, 'model_response') else r
                )
                if isinstance(result, dict) and 'data' in result:
                    result['data'] = [_ser(r) for r in result['data']]
                    return result
                return [_ser(r) for r in result]

            elif name == 'update':
                entity_id = data.get('id')
                if not entity_id:
                    return tx.error("'id' required", code=400)
                current = cls.get(entity_id)
                if not current:
                    return tx.error(
                        f"{cls.__name__} {entity_id} not found", code=404,
                    )
                denied = cls._authorize('update', tx, resource=current)
                if denied:
                    return denied
                update_data = {k: v for k, v in data.items() if k != 'id'}
                result = cls.update(entity_id, update_data)
                if result:
                    return result.model_response()
                return tx.error("Update failed", code=409)

            elif name == 'delete':
                entity_id = data.get('id')
                if not entity_id:
                    return tx.error("'id' required", code=400)
                result = cls.get(entity_id)
                if not result:
                    return tx.error(
                        f"{cls.__name__} {entity_id} not found", code=404,
                    )
                denied = cls._authorize('delete', tx, resource=result)
                if denied:
                    return denied
                cls.delete(entity_id)
                cls._publish_lifecycle('after_delete', {'id': entity_id})
                return {'deleted': entity_id}

        except ValidationError as e:
            if name != 'update':
                errors = [
                    {
                        'loc': error['loc'], 'type': error['type'],
                        'msg': error['msg'],
                    }
                    for error in e.errors(
                        include_url=False, include_input=False,
                    )
                ]
                logger.warning(
                    "[%s] Rejected %s fields=%s: %s",
                    cls.__addr__, name, sorted(data), errors,
                )
            return tx.exception(e)
        except Exception as e:
            logger.error(
                "[%s] CRUD error in %s fields=%s: %s",
                cls.__addr__, name, sorted(data), e, exc_info=True,
            )
            return tx.exception(e)

        return _NOT_HANDLED

    # ── Lifecycle events ──

    @classmethod
    def _publish_lifecycle(cls, event: str, data: dict):
        """Publish lifecycle event to subscribers. Fire-and-forget.

        Subscribers are future consumers: federation outbox, agent monitor,
        audit logger, websocket bridge. In Wave 0, _subscribers is empty —
        the infrastructure exists but no consumers yet."""
        if not cls._subscribers:
            return
        pending = getattr(getattr(cls, "storage", None), "_after_commit", None)
        if pending is not None:
            # Require the scheduler before committing a subscribed write.
            asyncio.get_running_loop()
            pending.append(partial(cls._publish_lifecycle, event, data))
            return
        for subscriber_addr in cls._subscribers:
            asyncio.create_task(cls.send(TX(
                name='LIFECYCLE',
                source=cls.__addr__,
                target=subscriber_addr,
                data={'event': event, 'entity': data},
            )))


# Changelog
# - 2026-12-23: Authorize exposed calls before typed HTTP or TX arguments.
# - 2026-12-17: Defer lifecycle events during atomic storage operations.
# - 2026-12-13: Preserve MethodError status from awaited model actions.
# - 2026-11-10: Import native LIST predicates, ordering and TX 422 mapping;
#   preserve metadata-only exposed-action caller injection unchanged.
# - 2026-11-09: Inject exposed actions' named user from trusted TX metadata;
#   ignore body identity and resolve concrete storable caller annotations.
#   Document dispatch boundaries and wrap the module to 80 columns.
# - 2026-12-23: Resolve caller-bound LIST policy before native filtering.
# - 2026-12-23: Bind internal link requests to opted-in saved hosts.
# - 2026-12-24: Delegate capability dispatch to the receiving model.
# - 2026-12-24: Preserve deferred publication alongside dispatch checks.
