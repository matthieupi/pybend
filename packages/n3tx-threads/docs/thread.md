# TTX storage and model notes

Register `n3tx_threads.TTX` once. Use `Thread` and `Message` for
[User conversations](#explicit-local-messaging-actions) or add
[NoteMixin](#notes-and-caller-propagation) to a host model. Each typed class
reads and writes the same `ttx` table and returns `/TTX/<id>` identities.

## Operation decisions

`POST /TTX/{id}/authorize` and `POST /TTX/{id}/dismiss` are denied by
default. Enable their endpoint policies only for trusted operation roots.
Generic writes to roots, metadata and proposals must remain disabled.

The caller must own and originate the active base TTX. A registered
`table/id` target opts in by naming the operation and allowed models:

```python
# On the Event model; create a Venue and update this Event.
__proposal_models__ = {"plan": (Venue,)}
```

`meta.review` must contain `state: "ready"` and `items`: the ordered
canonical URLs of its direct, same-owner `PROPOSE` replies from that target.
Each proposal's `data` declares `model`, `target` (a canonical URL for an
update or `null` for creation), `draft` and `editable` field names. Optional
`label` and `summary` are display text, never mutation inputs. Only the
original member can be updated on the originating model. A scalar `Ref[Venue]`
in a later draft can refer to the earlier Venue proposal by TTX URL. The
resolved member must be readable and stored on the same connection. Text
and nested JSON never undergo reference substitution.

`AUTHORIZE` accepts field corrections keyed by proposal URL (default `{}`).
Native model access checks, validation, CRUD, optional `document: true`
links via `DOCUMENT`, and the `applied_refs` receipt share a synchronous
SQLite transaction. `DISMISS` records a terminal decision without CRUD on
the proposed records. Neither action replays arbitrary commands.

All participating tables must use the same storage. Opt in only models
whose writes stay in this transaction: no external calls or asynchronous
work. A model can supply `__proposal_lock__` for application lock ordering
and `_validate_proposals(items, edits, user)` for fresh domain checks.
Validation must be synchronous, with `edits=None` identifying dismissal.
A history read, archive operation or ordinary conversation never approves work.

## Representation and persistence

| Canonical field | Contract |
|---|---|
| `uuid`, `name`, `source`, `target` | Required strings; UUID is not a deduplication key; addresses are not caller authority |
| `timestamp` | Required finite float; event time, not insertion order |
| `kind` | Strict string, default `""` for base TTX; subclass class name for typed content |
| `data`, `meta` | JSON-object dictionaries, default `{}` |
| `user_owner` | Strict positive integer or `None`; explicit attribution |
| `archived` | Boolean, default `False` |
| `status` | `"READ"` (default), `"UNREAD"` or `"ASK"` |
| `id`, `image` | Inherited native fields |

Typed constructors supply UUID and time when omitted. `Note` (`name="NOTE"`)
and `Message` (`name="MESSAGE"`) require a nonblank string `desc` and preserve
its whitespace. `Thread` (`name="THREAD"`) embeds a snapshot in
`latest: TTX | None = None`. Migrate stored kinds before renaming classes.

| Python interface | Result |
|---|---|
| `TTX.from_tx(tx: TX, *, user_owner=None, archived=False, status="READ") -> TTX` | Detached unsaved record; `tx.data` must be a JSON object |
| `record.tx() -> TX` | Seven-field transport copy; kind is in `meta.kind` |
| `record.ttx(*, user_owner=None) -> TTX` | Canonical copy preserving ID/image/state; `None` retains existing owner |
| `record.value` | Validated known typed kind, or detached raw `data` for unknown kinds |
| `record.model_response(**kwargs) -> dict` | Canonical TTX identity and packed content, including for typed records |

Packing overlays declared fields on raw `data`. Decoding extracts only those
fields, so a raw `id` or `source` cannot overwrite the envelope. Canonical
`meta` omits `kind`; conflicting wire and stored kinds fail validation.

```text
Typed Note            Canonical TTX             Transport TX
desc = "Hello"  ────> data.desc = "Hello" ────> data.desc = "Hello"
kind = "Note"   ────> kind = "Note"       ────> meta.kind = "Note"
user_owner = 7  ────> user_owner = 7            (local only)
```

`archived`, `status` and `user_owner` stay local. Conversion leaves JSON text
and references untouched; custom nested model constructors can still do I/O.

Put extra content in `data`. Only string `$id` and `$schema` extras pass
top-level validation. `model_dump()` can retain them, but storage drops them
and `model_response()` rebuilds them. Use field names for typed round trips:
aliases are unsupported and excluded fields must reconstruct from defaults.

### Storage operations

Here `Model` is TTX or a concrete typed subclass.

| Signature | Contract |
|---|---|
| `Model.create(data: TTX) -> TTX` | Typed create requires an exact-class unsaved instance (`id=0`); canonical create requires `.ttx()` for typed input |
| `Model.get(id, as_dict=False, populate=None, *, archived=False)` | Instance or `None`; typed reads require exact kind; `as_dict=True` returns canonical storage data with decoded archive boolean |
| `Model.list(sql_filter=None, limit=None, offset=None, populate=None, ids=None, *, order_asc=None, order_desc=None, where=None, archived=False)` | List or paginated `{data, meta}`; typed rows are decoded after SQL kind filtering |
| `Model.update(id, patch)` / `record.update(patch)` | Reload, merge and validate; supplied values replace rather than deep-merge; returns written row or `None` |
| `Model.delete(id)` | Delete exact typed kind or canonical row; returns `None` |
| `record.save() -> TTX` | Create draft or update saved row; typed save rejects deleted rows and kind changes |
| `record.threads() -> list[TTX]` | Active direct outgoing rows with `source="ttx/<id>"` |
| `record.history() -> list[TTX]` | Active direct incoming rows with `target="ttx/<id>"` |

`get` and `list` select **one archive state**. Pass a boolean: `False`
(default) selects active rows, `True` selects archived rows only. For example,
`Thread.list(archived=True, where={"user_owner": 7}, limit=10)` pages through
archived Thread rows for owner 7.

An exact top-level boolean `where.archived` can replace the active LIST
default. With `archived=True`, additional filters can only narrow the archive.
Archive, kind and trusted SQL filters apply before counts and paging.
Mutations and DM reopen look in the archive after an active miss. An update
returns the written row even when it remains archived.

```text
LIST archive selection before paging
  ├─ archived=True -> archived rows AND where
  │                    └─ where={"archived": False} -> no rows
  └─ archived=False (default)
       ├─ where={"archived": True}            -> archived rows
       ├─ where={"$or": [{"archived": True}]} -> no rows (active AND archived)
       └─ no where                            -> active rows
```

Filter and order by canonical fields. Packed content and typed `populate`
are unsupported for these queries. `threads()` and `history()` require an
active saved parent and return all direct matches without ordering.

```text
                         saved active row 40
                                 │
                history()        │       threads()
              target=ttx/40      │      source=ttx/40
users/1 ─────── row 41 ───────> ttx/40 ───── row 42 ─────> tickets/7
                                 ↑
users/2 ─────── row 43 ──────────┘
```

Here `history()` returns rows 41 and 43; `threads()` returns row 42.
The names describe link direction, not a `Thread` kind filter.

**Authorization and writes:** native Python storage/projection/attachment
helpers are trusted; callers authorize access and remove secrets before
persistence. TTX declares `{"*": NEVER}` for configured ingress; raw
Matrix LIST requires an upstream policy filter. Do not expose generic TTX
collection tools. Kind checks and writes are not atomic; deletes do not cascade.
Agent history has its own [root policy](../../n3tx-agents/docs/ttx-history.md#one-storage-and-policy-owner),
which grants no access to User DMs.

## Native TX sending

`await record.send(tx: TX) -> None` sends a detached envelope to `tx.target`
with logical source `ttx/<saved-id>`. UUID, timestamp, content and metadata
survive; the caller's TX is unchanged. Active or archived saved rows qualify.

Keep the instance under its concrete class, with class address `ttx`, no
routing children and the same Matrix parent as registered TTX. Invalid trees
and unsaved or deleted rows fail before dispatch. Class calls use inherited
Actor routing. Interceptors may transform the copy. Sending alone adds no
storage, caller authority, execution capture or delivery receipt.

## Explicit local messaging actions

Place `n3tx_threads.ThreadedMixin` before the User's ActorModel base. Register
User as `users` and TTX with both storage and Matrix. Authenticate callers and
admit the named actions at ingress. Direct HTTP falls back to model policy:
TTX's stock `{"*": NEVER}` denies its actions without explicit grants.
Keep generic CRUD closed. The actions also check local identities.

| Owner and Python signature | POST suffix | Result |
|---|---|---|
| `TTX.OPEN_THREAD(peer: str, user=None)` | `/TTX/open_thread` | Canonical root dict |
| `root.MESSAGE(desc: str, user=None)` (async) | `/TTX/{id}/message` | Sender root dict |
| `root.MARK_READ(user=None)` | `/TTX/{id}/mark_read` | Updated root dict |
| `user_record.MESSAGE(desc: str, uuid="", timestamp=0, user=None)` | `/User/{id}/message` | Receiver root dict |
| `user_record.THREADS(user=None)` | `/User/{id}/threads` | `list[dict[str, object]]` |
| `root.ATTACH(entry: TTX) -> TTX` | Internal only | Saved canonical clone |

Paths use the public class names `User` and `TTX`; table routes use `/users`
and `/ttx`. Public actions return canonical `model_response()` dictionaries.
For Matrix, target the class and put the instance ID in `data.id`. Supply the
caller via trusted metadata. After admission, send as the thread owner:

```text
POST /TTX/open_thread       {"peer":"users/2"}
POST /TTX/<returned-id>/message  {"desc":"Hello"}
POST /TTX/<returned-id>/mark_read {}
```

Each participant has a separate bidirectional view. For a message from
User 1 to User 2, the two copies share a UUID and timestamp:

```text
Sender root 10: users/2 -> users/1, user_owner=1
  │  save users/1 -> ttx/10  (Message READ, root status unchanged)
  ↓
Matrix.send -> target="users", name="MESSAGE", data.id=2
  ↓
Receiver root 20: users/1 -> users/2, user_owner=2
     save users/1 -> ttx/20  (Message and root UNREAD, no echo)
```

1. `OPEN_THREAD` requires distinct existing local users. It reuses an active
   pair, reopens an archived pair preserving read state, or creates a root.
2. Root `MESSAGE` checks the saved owner ID, target and peer, saves the
   sender's copy, then sends the recipient ID, text, UUID, time and detached
   caller metadata to `users` through Matrix.
3. User `MESSAGE` validates the saved receiver and sender. It finds the
   receiver's active or archived root or creates one, then attaches without
   forwarding. Direct HTTP accepts `{"desc":"Hello"}` alone: omitted `uuid`
   defaults to `""` and generates a UUID; omitted `timestamp` stays **0**.
   For forwarded messages, pass a nonblank UUID and a finite nonnegative time.
4. `MARK_READ` repeats the ownership checks and marks only that root READ.
   `THREADS` requires the caller's own User record and returns all active Thread
   roots matching owner and target, newest root timestamp first.

### Attachment and latest snapshots

`ATTACH` reloads a saved parent and clones the entry, including a Thread,
without copying descendants. The clone keeps UUID and time, gets a fresh ID,
target `ttx/<parent-id>`, the parent's owner and `archived=False`, and drops
`meta.user`. The input stays unchanged.

```text
ATTACH -> save clone
  ├─ other parent -> preserve parent state and child status
  └─ Thread parent -> reopen
       ├─ source != root.target -> clone UNREAD, root UNREAD
       └─ source == root.target -> clone READ, preserve root status

Thread preview after either direction
  ├─ cloned Thread -> keep latest
  └─ other kind    -> replace latest with an embedded snapshot of the clone
```

Child update/archive/delete refreshes only directly targeted Thread caches from
active non-Thread children by descending timestamp (ties unspecified). No
recursive propagation occurs. Pair creation, append/cache and send/receive are
separate writes: duplicate roots, partial history and uncertain delivery are
possible. A returned root is not a receipt; do not automatically retry sends.

## Notes and caller propagation

```python
from n3tx_actors.models.actor_model import ActorModel
from n3tx_threads import NoteMixin

class Email(NoteMixin, ActorModel):
    __tablename__ = "emails"
    __storable__ = True
    subject: str

# After host/TTX registration, inside an authorized application action:
note = email.NOTE("Hello", user=caller)
notes = email.NOTES(user=caller)
```

| Signature | POST suffix | Contract |
|---|---|---|
| `NOTE(message: str, user=None) -> Note` | `/NOTE` on host instance | Fresh Note targeting `self.addr`; source `users/<caller-id>` or `anonymous` |
| `NOTES(user=None) -> list[Note]` | `/NOTES` on host instance | Active exact-kind Notes targeting `self.addr`; unordered and unbounded |

Authorize both actions at ingress and require a saved host if needed. The
mixin uses the current address without reloading or checking the host. Raw TX
skips direct HTTP's default action policy. Each Note gets a fresh UUID and
time, with `user_owner` set to the injected caller ID or `None`.

## Schema registration

Import registers a `ttx` schema stage after `metadata`. It describes
`canonical_model`, `canonical_schema`, `kind_field`, `transport_kind` and
`representation`, including matching existing named host `$defs`. Typed schemas
carry kind constants; canonical `data` has no kind-specific schema validation.
New kinds invalidate cached canonical/containing schemas.

Native stages still own fields, methods and references. The extension adds no
storage, HTTP aliases, browser dispatch or recursive schema-reference repair.
Runtime `.value` performs typed validation; aliases and complex recursive schema
closure remain unsupported.

<!-- Changelog
- 2026-12-17: Document native atomic proposals and typed provisional links.
- 2026-12-17: Document opt-in AUTHORIZE and DISMISS on operation roots. -->
