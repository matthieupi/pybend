"""Note — host-linked text stored in notes via NoteMixin.

NOTE(message, user=None) stores one nonblank description; NOTES(user=None)
lists notes for that host. Compose NoteMixin before the host ActorModel;
create_app calls __bootstrap__(models, options) to select Note. Register
Note explicitly for manual storage. Authorize on the host, not through
generic Note CRUD.
    saved = email.NOTE("Call tomorrow", user=caller)
    assert saved.target == email.addr"""

from __future__ import annotations

from pydantic import Field

from n3tx_core.authorize import NEVER
from n3tx_core.utils.decorators import expose_route

from .ttx import _Envelope


class Note(_Envelope, auto_register=False):
    """Store whitespace-preserving text at the host address."""

    __tablename__ = "notes"
    __access__ = {"*": NEVER}
    name: str = "NOTE"
    kind: str = Field(default="Note", strict=True)
    desc: str = Field(strict=True)


class NoteMixin:
    """NoteMixin — explicit NOTE/NOTES capability for ActorModels.

    API Surface:
        NOTE(message, user) — Persist and return a Note targeting self.addr
        NOTES(user)         — Return all Notes targeting self.addr

    Host policy controls access; Note owns content and persistence.
    Inherit before ActorModel. Bootstrap selects Note with the host.
    No global __notes__ flag or actor handler is installed. Direct HTTP and
    ActorModel dispatch inject named user from trusted transport context.

    Authorization belongs to host action policies at the configured ingress.
    Caller-free internal TX and direct Python calls are trusted.
    The mixin adds no authorization checks.
    Direct Python calls are trusted; no extra CRUD guard, saved-host check or
    fresh host reload occurs here. Calls create a fresh envelope with users/<id>
    attribution, or anonymous without a caller ID; original incoming TX
    source/time and execution-context capture are not propagated. Reads are
    direct, unbounded and unordered. No graph permissions or atomicity follow.

    Usage:
        class Email(NoteMixin, ActorModel):
            __tablename__ = "emails"
            __storable__ = True
            subject: str

        # After registering host/Note storage and supplying a trusted caller:
        note = email.NOTE("Hello", user=caller)
        notes = email.NOTES(user=caller)"""

    @staticmethod
    def __bootstrap__(models, options):
        """A selected host requires Note storage and no provisioning."""
        return (Note,), None

    @expose_route("/NOTE", methods=["POST"])
    def NOTE(self, message: str, user: dict | None = None) -> Note:
        """Persist at self.addr; the calling boundary owns authorization."""
        # 0. Derive identity from trusted caller context, never action data.
        user_id = (user or {}).get("user_id")
        source = f"users/{user_id}" if user_id is not None else "anonymous"
        # 1. Let Note validate and store the description.
        return Note.create(Note(
            source=source, target=self.addr,
            desc=message, user_owner=user_id,
        ))

    @expose_route("/NOTES", methods=["POST"])
    def NOTES(self, user: dict | None = None) -> list[Note]:
        """List self.addr Notes; authorization belongs to the calling boundary.

        user remains available for native caller injection compatibility."""
        return Note.list(where={"target": self.addr})


# Changelog (Python has no block-comment syntax).
# - 2026-11-10: Move Note and NoteMixin from ttx without behavior changes.
# - 2026-12-23: Persist Note directly under host-only actions.
# - 2026-12-23: Isolate host note permissions from execution operations.
# - 2026-12-23: Use shared nonblank validation for strict note text.
# - 2026-12-24: Declare host storage dependencies on NoteMixin.
