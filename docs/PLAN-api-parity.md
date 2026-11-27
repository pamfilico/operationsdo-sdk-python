# Plan: the SDK covers the whole operations.do API; the CLI talks to operations.do only through it

**Asked:** 2026-11-27 · **Base:** sdk `5acefef` (0.4.0) · cli `9459d20` · backend `dec6ffb` (580 routes)

## Why

Today there are two clients for one API. The CLI (~25k lines) has its own `ops_api.Api` and
`api_client.OpsApiClient`; the SDK (~1.1k lines) was modelled on them and covers machines, keys,
snapshots, GitLab and DNS. A feature lands in one and not the other (client DNS shipped in the SDK
only). Every retry rule, envelope quirk and error mapping exists twice.

Target: **the SDK is the only code that speaks HTTP to operations.do.** The CLI keeps what is not
an API call — SSH to droplets, local `docker compose` stacks, rc files, direct DigitalOcean calls
until the DO proxy exists — and imports the SDK for everything else.

## The rule (2026-11-27)

**Everything the CLI calls outside the machine goes through the SDK** — operations.do, and through
operations.do every provider. The CLI holds no DigitalOcean or GitLab token; it holds an
operations.do key and calls `OperationsdoApiClient`. What stays in the CLI: SSH to droplets, local
`docker compose`, rc files, and plain HTTP checks of an app's own public URLs.

Measured at the start:

| Direct today | CLI modules | Through operations.do? |
|---|---|---|
| operations.do (~150 call sites) | 12 | yes — convert to named SDK methods |
| GitLab with a GitLab token (legacy fallback) | 17 | yes — the GitLab proxy exists; remove the fallbacks |
| DigitalOcean with `DO_API_TOKEN` (databases 22 paths, domains 6, apps 6, droplets 5, Spaces 2) | 11 | **not yet** — 81 `/do/*` routes are session-only; DB firewall, pools, users and backups have no route. Needs client-scoped API-key grants on `/do/*` (like DNS) + the missing routes, then `operationsdo.do.*` |

## Naming

- Entry point: **`OperationsdoApiClient`**; the conventional variable is `operationsdo`.
  `OperationsClient` stays as an alias (existing callers import it) until 1.0.
- Cloud or local, same code:
  ```python
  operationsdo = OperationsdoApiClient.from_env()                      # OPERATIONS_API_URL / _KEY
  operationsdo = OperationsdoApiClient.cloud(api_key)                 # https://api.operations.do
  operationsdo = OperationsdoApiClient.local(api_key)                 # http://localhost:7010
  ```
- Namespaces mirror the backend's domains and their families (`app/domains/<domain>/subdomains/<family>`),
  and call each family's **domain twin** URL (`/api/v1/<domain>/<family>/…`), never the legacy one:

| Backend domain (twin routes) | SDK namespace | Families |
|---|---|---|
| `clients` (24) | `operationsdo.clients` | clients, `health_reports` |
| `gitlab` (74) | `operationsdo.gitlab` | connectors, bindings, variables, pipelines, merge_requests, branches, deploy_tokens, runners, health |
| `do` (104) | `operationsdo.do` | droplets, domains, databases, redis, spaces, apps, backups, billing, projects, crypto |
| `sdk` (76) | `operationsdo.sdk` | machines, machine_keys, snapshots, dns, env, keys, status |
| `integrations` (13) | `operationsdo.integrations` | cloud_tokens, google |
| `registrars` (17) | `operationsdo.registrars` | accounts, godaddy, misc, unified, metrics |
| `costs` (12) | `operationsdo.costs` | alerts, forecasting, forgotten |
| `internal` (38) | `operationsdo.internal` | provisioning, infra, dns, backups — **local operations.do only** (404 at the edge) |
| `platform` (2), `fleet` (3), `identity` (22) | `operationsdo.platform`, `.fleet`, `.identity` | health; usage; account (session-only routes are skipped) |

  The existing top-level `operationsdo.machines / keys / snapshots / dns` stay as aliases of
  `operationsdo.sdk.*` (existing callers use them).

## Phases

1. **Core** — `OperationsdoApiClient`, `cloud()` / `local()`, a `Namespace` base, `request()` escape
   hatch for anything not yet wrapped, aliases. No behaviour change for existing callers.
2. **Parity, CLI-first** — every family the CLI calls today gets a namespace with real method names
   and docstrings: `gitlab.*` (exists) + `runners`, `runner_jobs`, `pipeline_history`; `sdk.*`;
   `do.spaces`, `do.crypto`; `clients`; `platform.health`. Contract tests per family (URL, method,
   body, envelope) with the fake transport.
3. **Parity, the rest** — the remaining families from the table, generated as thin pass-throughs
   from `tests/architecture/route_lock.txt` (the routes the server really serves) and promoted to
   hand-written methods when something uses them.
4. **CLI on the SDK** — the CLI depends on `operationsdo-sdk-python`; `ops_api.Api` / `OpsApiClient` become
   a thin adapter that builds an `OperationsdoApiClient` from the rc and turns SDK errors into
   `click.ClickException`. Command groups move one at a time (DNS, machines, GitLab, clients, crypto,
   health, …); each move deletes its hand-built URLs. Done when `grep -rn "api/v1" src/` in the CLI
   finds only the adapter.
5. **Release** — SDK 0.5 (namespaces) → CLI pins `operationsdo-sdk-python>=0.5`. The SDK must be installable
   wherever the CLI is: GitLab package registry like the CLI (job-token allowlist), or public GitHub.

## Done when

- Every route the CLI uses is a named SDK method; the rest of the 580 routes are reachable through
  their namespace (thin or hand-written).
- The CLI has no HTTP code for operations.do of its own; `OPERATIONS_API_URL` picks cloud or local.
- Existing callers keep working unchanged (aliases), with contract tests pinning their surface.
