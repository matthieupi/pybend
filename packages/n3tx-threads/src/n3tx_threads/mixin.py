"""ThreadedMixin — receiver and inbox actions for a local User actor.

MESSAGE(desc, uuid="", timestamp=0, user=None) stores one inbound message
without forwarding and returns the receiver's Thread dictionary.
THREADS(user=None) returns that owner's active root dictionaries, newest first.
Compose before User and register User, Thread and Message. Ingress must
authenticate and authorize callers; attachment and preview writes are separate.
Example: roots = receiver.THREADS(user=trusted_caller)"""

from __future__ import annotations

from math import isfinite

from n3tx_core.utils.decorators import expose_route
from n3tx_core.utils.erroring import MethodError

from .message import Message
from .thread import Thread
from .ttx import _caller


class ThreadedMixin:
    """Check caller and host identity before receiving or listing DMs."""

    @expose_route("/message", methods=["POST"])
    def MESSAGE(
        self, desc: str, uuid: str = "", timestamp: float = 0,
        user: dict | None = None,
    ) -> dict[str, object]:
        """Receive once and return the receiver's Thread response.

        uuid/time are forwarded from wire data by the sending action. Native
        user injection is mandatory authority, never an action-body identity.
        Empty uuid generates a fresh identity; finite nonnegative event time
        is retained, including zero. No deduplication or echo is performed."""
        # 0. Validate both endpoints and envelope inputs before creating rows.
        users, author_id, author = _caller(user)
        if not isinstance(self, users) or users.get(self.id) is None:
            raise MethodError("A saved local User receiver is required", 404)
        if self.id == author_id:
            raise MethodError("A conversation requires a different peer", 400)
        if not isinstance(uuid, str) or (uuid and not uuid.strip()):
            raise MethodError("Message UUID must be nonblank text", 422)
        if (
            type(timestamp) not in (int, float)
            or not isfinite(timestamp) or timestamp < 0
        ):
            raise MethodError(
                "Message time must be finite and nonnegative", 422,
            )
        fields = {"uuid": uuid} if uuid else {}
        message = Message(
            source=author, target=f"users/{self.id}", desc=desc,
            timestamp=timestamp, **fields,
        )
        # 1. Only attachment reopens the receiver root and marks it unread.
        root = Thread._pair(self.id, author)
        root.ATTACH(message)
        return Thread._stored(root.id).model_response()

    @expose_route("/threads", methods=["POST"])
    def THREADS(self, user: dict | None = None) -> list[dict[str, object]]:
        """Return native Thread response dictionaries.

        Native ingress injects user. Owner and host target are
        filtered in SQL; archived rows stay hidden. Results are unbounded."""
        # 0. A caller cannot use another User host as a conversation index.
        users, owner_id, owner = _caller(user)
        if not isinstance(self, users) or self.id != owner_id:
            raise MethodError("User ownership is required", 403)
        # 1. Native selection precedes response serialization.
        roots = Thread.list(
            where={"target": owner, "user_owner": owner_id},
            order_desc="timestamp",
        )
        return [root.model_response() for root in roots]


# Changelog (Python has no block-comment syntax).
# - 2026-12-04: Check archived receiver roots only after an active miss.
# - 2026-11-10: Implement receiver-only local messages and owner-scoped roots;
#   preserve wire UUID/time and delegate cache/unread state to internal ATTACH.
# - 2026-11-10: Parameterize dict returns for native object schema discovery.
# - 2026-11-10: Declare lowercase receiver/list action contracts as stubs.
# - 2026-12-23: Delegate receiver pair selection to Thread.
# - 2026-12-23: Return saved Thread identities from User actions.
