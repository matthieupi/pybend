"""Message — participant-local DM content stored in messages.

Message(source=..., target=..., desc=...) requires nonblank text. The target
is a threads/id link. Register Message and Thread. Thread.ATTACH(entry) returns
a saved copy and updates the preview; Message.update(id, patch) and
Message.delete(id) repair affected previews. Trusted CRUD never delivers.
    entry = Message(source="users/1", target="threads/2", desc="Hello")
    saved = root.ATTACH(entry)"""

from __future__ import annotations

from pydantic import Field

from n3tx_core.authorize import NEVER

from .ttx import _Envelope


class Message(_Envelope, auto_register=False):
    """Store whitespace-preserving text without dispatching it."""

    __tablename__ = "messages"
    __access__ = {"*": NEVER}
    name: str = "MESSAGE"
    kind: str = Field(default="Message", strict=True)
    desc: str = Field(strict=True)

    def _write(self, *, patch) -> Message | None:
        """Repair both affected previews after a move or content edit."""
        from .thread import Thread

        saved = super()._write(patch=patch)
        previous = self.target, self.user_owner
        Thread._refresh_latest(*previous)
        if saved and (saved.target, saved.user_owner) != previous:
            Thread._refresh_latest(saved.target, saved.user_owner)
        return saved

    @classmethod
    def delete(cls, id: int) -> None:
        """Repair the former parent after deleting a local copy."""
        from .thread import Thread

        message = cls._stored(id)
        super().delete(id)
        if message is not None:
            Thread._refresh_latest(message.target, message.user_owner)


# Changelog (Python has no block-comment syntax).
# - 2026-11-10: Declare Message content without delivery side effects.
# - 2026-12-23: Store native message text and repair linked previews.
# - 2026-12-23: Keep Message policy and actions separate from execution.
# - 2026-12-23: Use shared nonblank validation for strict message text.
