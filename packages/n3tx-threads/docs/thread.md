# TTX storage and model notes

Register `TTX` for execution, `Thread` and `Message` for
[User conversations](#explicit-local-messaging-actions), and `Note` for
[NoteMixin](#notes-and-caller-propagation) hosts. All four models use native
storage. A numeric ID is meaningful only together with its model.

## Operation decisions

`POST /TTX/{id}/authorize` and `POST /TTX/{id}/dismiss` are denied by
default. Set `TTX.__access__["AUTHORIZE"]` and `TTX.__access__["DISMISS"]`
before registration only for trusted operation roots. Keep the wildcard deny.
Generic writes to roots, metadata and proposals must remain disabled.

The caller must own and originate the active base TTX. A registered
`table/id` target opts in by naming its reviewable operations:

```python
# On the local Event actor registered with Matrix and the model registry.
__review_operations__ = {"plan"}
```

`meta.review` must contain `state: "ready"`. Other keys **inside** the
decision are opaque to TTX. Only native TX transport keys (`req`, `seq`,
`stream`, `stream_end`, `error`) may accompany `review` in stored metadata.
Mixed-purpose roots are ineligible. Each transition compares the entire
metadata snapshot, including transport values, before replacing the decision.
`await root.AUTHORIZE(edits, user)` takes the operation's corrections
(default `{}`). `await root.DISMISS(user)` passes `edits=None`. TTX sends
one local Matrix `REVIEW` to the originating actor, with the trusted
caller in `tx.meta["user"]`. From `n3tx_threads.ttx` read the active binding
with `binding = current_review.get()`. Require `binding and binding[0] is tx`
in the receiver, not just a source address. Do not mutate the request.

1. `REVIEW` receives `operation`, `review` and `edits`. The origin checks
   permissions and validates the complete operation before claiming it.
   Reject with a TX error to leave the decision ready.
2. Send a complete snapshot using `SET_REVIEW`. The SQLite comparison
   includes identity, owner, active state and previous decision. Wait for
   acknowledgement before any effects. Use `dismissed` for dismissal only.

   ```python
   reply = await matrix.request(TX(
       "SET_REVIEW", tx.target, tx.source,
       {**data["review"], "state": "applying"},
       {"user": tx.meta["user"], "review": tx.uuid},
   ))
   ```

3. Only the claiming dispatch may replace `applying` with another
   `applying` snapshot or a terminal `applied` or `partial` outcome.
   The origin owns execution order, recovery details and error reporting.
   Stop on a failed write. Return `{}` after confirmed settlement, or a
   `partial` snapshot if the final write failed. A lost acknowledgement
   can leave `applying`. Never replay an in-flight or terminal decision.

A history read, archive operation or ordinary conversation never approves work.

## Representation and persistence

| Model | Table | Public identity | Content |
|---|---|---|---|
| TTX | `ttx` | `/TTX/1` | Execution data and metadata |
| Thread | `threads` | `/Thread/1` | `latest` JSON object or null |
| Message | `messages` | `/Message/1` | Strict nonblank `desc` |
| Note | `notes` | `/Note/1` | Strict nonblank `desc` |

Each inherits from the same private, unregistered envelope, not from
another table's model. Shared fields are `id`, `image`, `uuid`, `timestamp`,
`name`, `source`,
`target`, `kind`, `data`, `meta`, `user_owner`, `archived` and `status`.
TTX requires a UUID and finite time; the other models supply both when absent.
`kind` defaults to `""` on TTX and the class name on each sibling. It is
not a lookup key. Sibling operation names default to uppercase class names.
`user_owner` is a positive integer or null. `status` defaults to `READ` and
also accepts `UNREAD` or `ASK`. `data` and `meta` are JSON objects; `data`
holds extra payload only. Text is not trimmed or parsed as JSON.

Before switching from packed history, stop writers and migrate offline.
Preserve IDs, timestamps, UUIDs, ownership, archive state, metadata and
unknown payload. Move declared text and preview fields out of `data` and
rewrite local DM targets, including snapshot targets. Leave execution and
opaque history in `ttx`. Registration does not convert rows, repair stale
URLs or provide a second read path.

### Storage operations

Use [native CRUD](../../../docs/MODELS.md#storablemixin) on the concrete
class. Python CRUD is trusted and bypasses HTTP policy. Each class starts
with `{"*": NEVER}`. Restrict internal TX dispatch to trusted sources;
missing caller metadata can bypass generic ActorModel policy. Neither the
`source` address nor the UUID is proof of authority or delivery.

`get` and `list` select one archive state. `archived=False` (default) selects
active rows. `archived=True` selects archived rows only. A top-level boolean
`where.archived` can replace the active LIST default. With `archived=True`,
extra filters can only narrow the archive. Predicates apply before counts
and pagination. Mutations and pair lookup include archived rows.

```python
page = Thread.list(archived=True, where={"user_owner": 7}, limit=10)
first = page["data"][0] if page["data"] else None
```

On a saved active TTX, `history()` selects active TTX rows targeting its
`ttx/id`; `threads()` selects active TTX rows sourced there. Neither follows
DM links. `root.ATTACH(entry)` on TTX clones only another base TTX. It keeps
UUID, time and status, targets the saved root, takes its owner, clears the
archive flag and removes `meta.user`. Agent history has its own
[root policy](../../n3tx-agents/docs/ttx-history.md#one-storage-and-policy-owner).

## Native TX sending

`Model.from_tx(tx, *, user_owner=None, archived=False, status="READ")`
creates a detached draft from a JSON-object TX. `record.tx()` returns a
detached transport copy. Only on the wire do declared content fields appear
in `data` and `kind` in `meta`. Conflicting kind declarations are invalid.
`user_owner`, `archived` and `status` stay local.

`await record.send(tx)` sends a detached envelope from the saved `table/id`.
Active and archived records qualify. Keep the record under its registered
class, with no routing children and the class under Matrix. Invalid trees
and missing records fail before dispatch. Class calls use inherited routing.
Interceptors can change the copy. Sending alone adds no storage or receipt.

## Explicit local messaging actions

Compose `n3tx_threads.ThreadedMixin` before User's ActorModel. Register User
as `users`, plus Thread and Message, with storage and Matrix. Configure the
`OPEN_THREAD`, `MESSAGE` and `MARK_READ` rules on `Thread.__access__`
before registration. Each defaults to the model's `NEVER` wildcard.
The Thread actions independently verify saved owner,
target and distinct local peer. Responses are native Thread dictionaries.

| Action | POST path |
|---|---|
| `Thread.OPEN_THREAD(peer, user=None)` | `/Thread/open_thread` |
| `await root.MESSAGE(desc, user=None)` | `/Thread/{id}/message` |
| `root.MARK_READ(user=None)` | `/Thread/{id}/mark_read` |
| `recipient.MESSAGE(desc, uuid="", timestamp=0, user=None)` | `/User/{id}/message` |
| `recipient.THREADS(user=None)` | `/User/{id}/threads` |

Table routes use `/threads` and `/users`. Matrix targets the class with
`data.id` for member actions. Only trusted metadata supplies the caller.

```text
OPEN_THREAD(peer="users/2") → reuse active, reopen archived or create
Sender Thread 10: users/2 → users/1, user_owner=1
  │  Message: users/1 → threads/10 (READ, root status unchanged)
  ▼
Matrix.send → users.MESSAGE(id=2, desc, uuid, timestamp)
  ▼
Receiver Thread 20: users/1 → users/2, user_owner=2
     Message: users/1 → threads/20 (Message and root UNREAD, no echo)
```

`MARK_READ` acknowledges only the caller's root. `THREADS` lists the
caller's active roots newest root timestamp first. Direct User receipt
generates a UUID when omitted and retains the default timestamp zero.
Forwarded messages preserve both UUID and finite nonnegative event time.

### Attachment and latest snapshots

`Thread.ATTACH(message)` reloads the saved parent, clones the Message with
the parent's owner and `target="threads/<id>"`, strips `meta.user`, saves
the active copy and reopens the root. It returns the saved Message. The
root's `latest` is detached JSON with top-level `desc`, not a foreign key.
`Thread.history()` queries the active root's same-owner active Messages.
Message edits, moves, archives and deletes repair affected roots from the
newest active same-owner message by timestamp. Ties are unspecified.
Direct creation is not delivery. Pair creation, append/cache and delivery
are separate writes. Duplicate roots, partial history and uncertain delivery
are possible. Do not automatically retry sends.

## Notes and caller propagation

```python
from n3tx_actors.models.actor_model import ActorModel
from n3tx_threads import NoteMixin

class Email(NoteMixin, ActorModel):
    __tablename__ = "emails"
    __storable__ = True
    subject: str

# After host/Note registration, inside an authorized application action:
note = email.NOTE("Hello", user=caller)
notes = email.NOTES(user=caller)
```

`POST /Email/{id}/NOTE` accepts `message` and returns a new Note targeting
the host address. Its source is `users/<caller-id>` or `anonymous`, owner
the injected ID or null. `POST /Email/{id}/NOTES` lists active Notes for
that address, unordered and unbounded. Authorize both on the host. The mixin
does not reload the host or add policy checks to trusted Python calls.
Keep generic Note access closed.

## Schema registration

Each model supplies its own native fields, methods, identity and policies.
There is no kind registry or projection stage. Register Thread and Message
explicitly. [Factory selection](../../n3tx-core/docs/app-bootstrap.md#ttx-infrastructure-and-app-assistant-provisioning)
adds Note for NoteMixin hosts and TTX for execution independently.

<!-- Changelog
- 2026-12-17: Document native atomic proposals and typed provisional links.
- 2026-12-17: Document opt-in AUTHORIZE and DISMISS on operation roots.
- 2026-12-23: Document addressed review decisions and partial receipts.
- 2026-12-23: Describe Thread ownership behind canonical DM actions.
- 2026-12-23: Describe independent model tables, actions and DM snapshots.
- 2026-12-23: Explain one origin dispatch and progress acknowledgements.
- 2026-12-23: Configure action policy on independent receiving models.
- 2026-12-24: Document opaque decisions and conditional transitions.
- 2026-12-24: Specify the exclusive review envelope and metadata check. -->
