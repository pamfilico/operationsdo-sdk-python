# Changelog

## 0.16.0 — 2026-12-13

### Added
- `do.databases` — managed database clusters through operations.do (no DigitalOcean token here). Every method takes
  the cluster's DigitalOcean id:
  - clusters: `list()`, `connection_info(id)` (no passwords), `create_db(id, name)`, `delete_db(id, name)`;
  - reading: `health(id, range="24h")` (`1h`/`24h`/`7d`), `events(id)`, `alerts(id)`, `plans(id)`, `pools(id)`,
    `settings(id)`, `users(id)` (never a password);
  - operations.do's own rules and the watch: `create_rule`, `update_rule`, `delete_rule`,
    `restore_recommended_rules`, `update_watch(**settings)`, `check_now`;
  - changes to the cluster, each with `confirm_name=` the cluster's name: `create_do_rule`, `update_do_rule`,
    `delete_do_rule`, `resize(size=, num_nodes=)`, `create_pool`, `delete_pool(name, confirm_name=<pool>, force=)`,
    `update_settings(**changes)`, `create_user(name, db=, plan_shape=, via=)` (the protocol, `POST …/users/protocol`,
    after `plan_user(name=, db=)`), `rotate_password(name, confirm=<name>, via=)`;
  - `add_user(id, name)` (the plain create, `POST …/users`), `delete_user(id, name)`;
  - `reveal_password(id, name, confirm=<name>, via="sdk", db=)` — one user's password, recorded by operations.do.
  Reads need `databases:read`, changes `databases:write`, a password `databases:secrets`.

## 0.15.0 — 2026-12-09

### Added
- `gitlab.pipelines.timeline(id)` — each job's queued / started / finished times, `queued_duration` and runner.
- `gitlab.runners.jobs(runner_id, since=, until=, status=, limit=)` — a runner's jobs across every project it serves,
  every one that ran in the window; another project's job carries only path, name, stage, status and times.
- `gitlab.runners.activity(since=, until=, pipeline=)` — per runner its jobs, the gaps where it ran nothing and
  the project's jobs that waited in each gap, with idle-while-waiting seconds per runner.
- `gitlab.runner_machines.rename(id, name, droplet=False)` — rename a runner machine (and, asked, its droplet).

## 0.14.0 — 2026-12-08

### Added
- `clients.health.cleanup(machine=, enabled=, every_hours=)` removes a machine's old image versions on a schedule, and
  `clients.health.clean(machine=)` does it now. The machine's owner only.

## 0.13.0 — 2026-12-08

### Added
- `gitlab.runner_machines.inspect(id)` (what fills a runner machine's disk), `clean(id)` (free it), and
  `pause(id)` / `resume(id)` for the whole machine, in every group it serves.

## 0.12.0 — 2026-12-07

### Added
- `clients.health` — live health of a client's machines and apps, checked by operations.do: `check()`, `latest()`,
  `incidents(open=, before=, limit=)`, `watch(**settings)` (automatic checks and the two email switches) and
  `restart(machine=, confirm=)` (the machine's owner only). The client defaults to `OPERATIONS_CLIENT_ID`.

## 0.11.0 — 2026-12-06

### Added
- `do.backups` — scheduled database backups through operations.do: `providers()`, `destinations()`,
  `add_destination(body)`, `test_destination(id)`, `delete_destination(id)`, `jobs()`, `create_job(body)`,
  `update_job(id, body)`, `delete_job(id)`, `run(id)`, `history(job_id=, status=, limit=)`. A key with
  `backups` / `backups:read` reads, `backups` / `backups:write` writes; a key for one client is refused.

## 0.10.0 — 2026-12-05

### Added
- `do.apps` — App Platform through operations.do (no doctl): `list()`, `get(app_id)`, `spec(app_id)`,
  `refresh()` (a key with `apps` / `apps:read`), and `update_spec(app_id, spec)` / `delete(app_id)`
  (`apps` / `apps:write`) — releasing a domain and deleting an app when a site moves to a droplet.

## 0.9.0 — 2026-12-05

### Added
- `gitlab.runners.attach(machine_id, scope="group", group=None, name=None, client=)` —
  `POST /gitlab/clients/<client>/runners/attach`: register an EXISTING runner machine for another
  project or GitLab group (one box serving several groups). Idempotent; the
  runner token goes from GitLab to the box and is never returned.

## 0.8.0 — 2026-11-29

### Added
- `do.spaces.ensure_cdn(bucket, domain, region=, ttl=, dry_run=)` — `POST /do/spaces/cdn`:
  operations.do puts a bucket behind DigitalOcean's CDN on a custom domain, idempotently — a Let's
  Encrypt certificate (reused when one covers the name; the zone must be DNS-hosted by
  DigitalOcean), the CDN endpoint for the bucket's origin, and the CNAME. `status` is `ready`,
  `dry_run` or `pending_certificate` (call again). 150 s default timeout: the server waits up to
  ~100 s for the certificate.
- `do.spaces.cdn_endpoints()` — `GET /do/spaces/cdn`: the account's CDN endpoints with each
  certificate's state (a client-scoped key sees its own buckets' only).

## 0.7.0 — 2026-11-29

### Added
- `do.spaces.copy(source_bucket, destination_bucket, source_prefix=, destination_prefix=, region=,
  acl=, overwrite=, dry_run=, keys=)` — `POST /do/spaces/copy`: operations.do copies every object
  under a prefix (or only the listed `keys`) to another bucket/prefix with S3 CopyObject, server
  side, inside one region. Account-level (not per-client); a 15-minute default timeout because the
  whole copy is one request.

## 0.6.2 — 2026-11-28

### Changed
- README: examples name the client `operationsdo`. No code changes.

## 0.6.1 — 2026-11-28

### Changed
- README: the operations.do logo, name and badges. No code changes.

## 0.6.0 — 2026-11-28

### Added
- `gitlab.pages` — the bound project's Pages site and custom domains through operations.do's GitLab
  proxy: `site`, `unpublish`, `project`, `set_access`, `domains`, `domain`, `add_domain`,
  `verify_domain`, `remove_domain`, and `api` for any other call under the project.
- `api_keys` — `list`, `create`, `update_scopes`, `revoke` (owner session) and
  `update_scopes_local` (the local stack's internal route).
- `dns.account_zones`, `add_zone`, `account_records`, `account_create`, `account_delete` — the
  account-wide routes, for keys with the `dns` scopes.

### Changed
- The transport accepts what the GitLab proxy passes through: an empty 2xx body is `None`, a bare
  JSON list is returned as the list.

## 0.5.6 — 2026-11-28

### Fixed
- First release of 0.5.3–0.5.5 on GitHub: the publish check mistook the `GitlabRunner*` class names
  for an internal hostname. No code changes since 0.5.5.

## 0.5.5 — 2026-11-27

### Added
- `operationsdo.droplets` (list, get, action), `operationsdo.status` (health, deploy_status),
  `operationsdo.env.compare` — also under `operationsdo.sdk.*`.
- `operationsdo.do.spaces` (buckets, create_bucket, delete_key) — one client's Spaces through
  operations.do; the first family of the `do` domain.
- `snapshots.list(name_contains=…)` — filtered server-side.

## 0.5.4 — 2026-11-27

### Added
- `gitlab.runners` (state, create, set_routing, pause, resume, delete, catalogue),
  `gitlab.runner_machines` (create, get, update_settings, configure, resize, delete, live, logs),
  `gitlab.runner_jobs` (list, stats, get, pipeline), `gitlab.pipeline_history` (list, get, projects,
  graph, backfill), `gitlab.webhook` (status, install, remove).

## 0.5.3 — 2026-11-27

### Added
- `gitlab.variables.list / pipelines.list / merge_requests.list(full=True)` return the whole response
  (with the binding / counts), not only the rows. Default unchanged.
- `gitlab.connectors.create_project(connector, namespace, path, visibility=…)` — find-or-create.
- `gitlab.health.check()` — is the client's GitLab wiring complete.

## 0.5.2 — 2026-11-27

### Added
- Session tokens: a credential that is not an `ops_…` API key is sent as `SAAS-TOKEN` (the dashboard
  session header); `auth_header=` overrides either.
- `extra_headers=` and `on_response(method, path, status, elapsed_ms)` on the client and transport,
  for callers that tag or time their requests (the operationsdo CLI does both).

## 0.5.1 — 2026-11-27

### Changed
- Releases are published from CI: a `v*` tag is tested and its snapshot pushed to the public
  repository automatically.

## 0.5.0 — 2026-11-27

### Changed
- **Import name is `operationsdo_sdk`** (matches the `operationsdo-sdk` package). `operations_sdk`
  still imports, submodules included, and resolves to the same objects — until 1.0.
- **Entry point is `OperationsdoApiClient`**; `OperationsClient` is an alias.
- Repo renamed to `operationsdo/operationsdo-sdk-python` (old paths redirect); the package name
  matches it: `operationsdo-sdk-python` (import stays `operationsdo_sdk`).

### Added
- `OperationsdoApiClient.cloud(key)` / `.local(key)`; `request(method, path)` for any route;
  `operationsdo.sdk.{machines,machine_keys,snapshots,dns}` grouped like the backend's `sdk` domain.

## 0.4.0 — 2026-11-27

### Added
- `ops.dns` — one client's DNS through operations.do, with **no DigitalOcean token in the caller**.
  The key carries `client:<slug>:dns:<zone-or-name>:read|write` and sees only those names.
  `zones` / `records` / `find` / `create` / `update` / `delete` / `upsert`.
  Needs operations.do with the `/sdk/dns/clients/<client>/…` routes.

## 0.3.0 — 2026-10-14

### Added
- `ops.gitlab` — GitLab through operations.do, with **no GitLab token in the caller**. operations.do
  holds the token as a *connector* and binds each client to a connector + project; this namespace
  drives that project with the client's own operations.do key.
  - `connectors` — list/get/create/update/delete/verify/projects (needs `gitlab:*` scopes)
  - `bindings` — list/get(live=)/bind/unbind; a sub-application inherits its parent's binding
  - `variables` — list(reveal=)/get/create/update/set (upsert)/bulk_set/delete, per environment scope
  - `pipelines` — list/latest/get/jobs/trigger/retry/cancel/trace/retry_job/play_job/wait
  - `merge_requests` — list/get/create/update/close/reopen/merge
  - `branches` — list/create/delete
  - `deploy_tokens` — mint/list/revoke: narrow, expiring machine credentials (one project, only the
    scopes asked for, no API access), rotated per purpose — what a box clones or pulls with
- Client-addressed calls default to the `OperationsClient`'s `client_id` (`OPERATIONS_CLIENT_ID`).
- `pipelines.wait()` raises `OperationsTimeout` when it stops watching — "not finished", not "failed".

## 0.2.0 — 2026-10-04

### Added
- `ops.snapshots` — `list`, `get`, `delete`, `exists`, `find_by_name`, `find_for_machine`.
  A snapshot is the only route to the data on a machine whose ssh key is gone, so this is a
  recovery path, not a backup nicety.
- `ops.machines.snapshot(machine_id, name)` — images a disk and **returns the snapshot's id**.
  The provider's snapshot action returns only an action id; the image appears minutes later and is
  identifiable solely by the name you passed. Code that assumes the action carries the id records
  `None` and loses the handle on a disk it just paid to copy. This waits for the action and then
  resolves the id by name.

### Notes
- Recovery needs no new endpoint: a snapshot id **is** a bootable image, so
  `ops.machines.create(name, image="<snapshot id>", key_ids=[...])` is the whole restore.
- Snapshots bill for their size until deleted. The lifecycle is snapshot -> clone -> drain ->
  verify -> destroy clone -> **delete snapshot**.

## v0.1.0

First release. Extracted so applications can provision machines without holding a cloud credential.

- `OperationsClient` + `.from_env()`, reading the same names as the ops CLI's `.operationsdorc`
- `machines`: list/get/exists/sizes/create/destroy/destroy_verified/act/action_status, plus
  `wait_until_active` and `wait_for_action` because every provider action is asynchronous
- `keys`: list/create/delete/find_by_name
- typed errors, so a 401 can stop a process and a 502 can be retried
- retries on 429/502/503/504 and connection failures; never on other 4xx
- `safe_name()` — an underscore in a machine name is a 422 and it does not look like one

Requires operations.do with the `/sdk/machines*` and `/sdk/machine-keys*` endpoints.

