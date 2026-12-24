"""n3tx_threads — independent history, conversations and host notes.

Register TTX for execution, Thread and Message for User DMs, Note for notes.
Compose ThreadedMixin on User and NoteMixin on authorized hosts. Importing
does not register storage or grant access. After registration, for example:
    from n3tx_threads import Thread
    root = Thread.OPEN_THREAD("users/2", user=caller)
    assert root["target"] == f"users/{caller['user_id']}" """

from .ttx import TTX
from .note import Note, NoteMixin
from .thread import Thread
from .message import Message
from .mixin import ThreadedMixin

__all__ = ["TTX", "Note", "Message", "Thread", "NoteMixin", "ThreadedMixin"]


# Changelog (Python has no block-comment syntax).
# - 2026-11-10: Describe implemented explicit receiver/list capabilities.
# - 2026-11-10: Export Message and contract-only ThreadedMixin explicitly.
# - 2026-11-10: Import relocated types before registering the schema stage.
# - 2026-11-09: Export explicit typed capabilities and register only the schema
#   extension; remove obsolete module imports and global notes injection.
# - 2026-11-04: Export only TTX; remove legacy mixin imports and registration.
#   Export the replacement entry helpers and register lean NOTE/NOTES actions.
#   Import the shared capability from the canonical mixin module.
#   Export the semantic Thread subclass without separate registration.
# - 2026-11-03: Export TTX instead of the removed TXRecord model.
# - 2026-11-02: Export neutral thread capabilities and register notes once.
# - 2026-12-23: Use native schemas without projection registration.
