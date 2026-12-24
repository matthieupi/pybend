# N3TX Contributor Guide

Work from the N3TX checkout the application actually imports. An editable
dependency can have its own repository; confirm scope there before editing.
All paths and commands below start at the N3TX root.

## Working Standard

1. Read the [README](README.md), [documentation map](docs/README.md) and relevant
   guide below. State which contracts change and how you will check them.
2. Trace the declaration through schema, dispatch and persistence in current
   source and tests. Resolve discrepancies. For a bug, reproduce it with a test
   first or report what prevents reproduction.
3. Preserve concurrent work. Get authorization before resets, commits, pushes,
   dependency changes, deployments, live imports or paid provider calls.
4. Check success, invalid input and denied access through the enabled entrypoint.
   Use disposable storage. Keep secrets and runtime data outside Git.
5. Update the affected guides and links. Report changed behavior, checks
   actually run, failures and unverified paths.

## Read By Subsystem

| Work | Start here |
|---|---|
| Application setup | [Tutorial](docs/GETTING_STARTED.md), [architecture](docs/ARCHITECTURE.md) |
| Models, storage, API, auth | [Backend](BACKEND.md), [models](docs/MODELS.md) |
| Actors and transports | [Actors](docs/ACTORS.md), [actor package](packages/n3tx-actors/README.md) |
| Agents and tools | [Agents](docs/AGENTS.md), [agent package](packages/n3tx-agents/README.md) |
| History and User messaging | [TTX history](packages/n3tx-agents/docs/ttx-history.md), [TTX storage](packages/n3tx-threads/README.md) |
| File resources | [File guide](packages/n3tx-files/docs/file.md) |
| UI, forms, widgets | [Frontend](FRONTEND.md), [UI package](packages/n3tx-ui/README.md) |
| Deployment and defaults | [Operations](docs/OPERATIONS.md) |

Read both backend and frontend guides for cross-stack changes. Use package
guides for implementation details and `docs/` for shared contracts. Check
historical examples, generated snapshots and `.project/` notes against current APIs.

## Markdown callouts

In user-facing responses, documentation and artifacts, use GitHub Markdown
alerts: `> [!NOTE]` for context, `> [!TIP]` for helpful advice,
`> [!IMPORTANT]` for essential information, `> [!WARNING]` for urgent risks
and `> [!CAUTION]` for potential negative outcomes. Follow the marker with
a quoted blank line (`>`), then the quoted body. Example:

> [!NOTE]
>
> Composition roots wire policy; domain owners implement it.

## Architectural Constraints

> [!WARNING]
>
> A generic mechanism must never contain knowledge of a specific downstream
> consumer. Extending the system with a new capability should not require
> modifying its generic dispatcher, persistence engine, authorization
> resolver or transport. Never import consumers or hardcode their names,
> workflows, payloads, types or operation branches in generic mechanisms.
> Keep schema resolution and storage strategy independent of consumers.
> Keep required protocol logic generic. Domain owners define operations
> through existing native hooks. Composition roots wire policy, never
> implement it. Do not invent a registry or weaken authorization.
>
> **Deletion test:** If we deleted the downstream module tomorrow, would we
> have to edit the upstream generic implementation? If so, investigate
> reversed dependencies beyond unwiring the module. `DOCUMENT` belongs to the
> opted-in capability, not an `ActorModel` dispatch branch. Preserve trusted
> caller, target and permission checks. Likewise, an application's `Person`
> model should not import an optional Mail module.

- Import capabilities before declaring models and register storables explicitly.
  Keep validation, policies, actions and UI hints on the model. Use generated
  CRUD for edits, `@expose_route` for operations and native UI extension points.
- Check [storage guarantees](packages/n3tx-core/docs/storage.md) before relying
  on atomicity. Verify caller identity and [enforcement](docs/AUTHORIZATION.md#architecture)
  on each transport. Never trust body identity, UI visibility or tool discovery.
- Require explicit callee `AGENTIC` policy and fresh application checks.
  [TTX history access](packages/n3tx-agents/docs/ttx-history.md) and scope
  metadata do not authorize execution. Keep User DMs private.

## Tests

Run from the N3TX root with an explicitly selected prepared Python environment.
The shared agent environment is `/workspace/.venv-agents/bin/python`; elsewhere
set `N3TX_PYTHON` to your environment's absolute interpreter path.

```sh
"${N3TX_PYTHON:-/workspace/.venv-agents/bin/python}" scripts/test-backend.py --list
"${N3TX_PYTHON:-/workspace/.venv-agents/bin/python}" scripts/test-backend.py --suite core -- -q
"${N3TX_PYTHON:-/workspace/.venv-agents/bin/python}" scripts/test-backend.py --short
```

`--list` shows suites without executing them. `--short` reduces output and runs
all suites by default. Each suite gets its own process and working directory.
Results go to `.project/test-runs/backend-test-overview.json`; use `--overview-file`
for an approved alternative. Report missing dependencies before installing anything.

Frontend setup and Vitest/Playwright commands: [test harness](tests/frontend/README.md).
Run example apps from their own directories with disposable databases.

## Commits And Documentation

Update package details before overviews. Preserve standalone changelog and
release records. When asked to commit, follow recent history for the wave in
`type(scope): Description [wave]`. Preserve shared editor access on new project
files without broadening access to secrets or runtime data.
