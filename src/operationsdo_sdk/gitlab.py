"""`ops.gitlab` — GitLab through operations.do, with no GitLab token in the caller.

operations.do holds the GitLab token (a *connector*) and binds each client to a connector plus a
project. A caller holding only its client's operations.do key can then read and drive that project's
CI — variables, pipelines, merge requests, branches — while the token never leaves operations.do.

    ops = OperationsClient.from_env()          # OPERATIONS_CLIENT_ID names the client
    ops.gitlab.variables.set("DEPLOY_TAG", "v1.2.3", masked=True)
    run = ops.gitlab.pipelines.trigger(variables={"DEPLOY": "1"})
    run = ops.gitlab.pipelines.wait(run["id"])
    if run["status"] != "success":
        print(ops.gitlab.pipelines.trace(run["jobs"][-1]["id"])["trace"])

Every client-addressed method takes `client=` (an id or slug) and defaults to the client the
`OperationsClient` was built for, so code running inside an app needs no argument at all.

Managing connectors and bindings needs an account-wide key (`gitlab:write`); everything else accepts
the app's own `client:<slug>:<access>` key.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import quote

from operationsdo_sdk.errors import OperationsError, OperationsTimeout

#: Pipeline statuses that mean "still going".
ACTIVE_PIPELINE_STATUSES = ("created", "waiting_for_resource", "preparing", "pending", "running")


def _seg(value: Any) -> str:
    return quote(str(value), safe="")


class _ClientScoped:
    """Base for namespaces whose URLs hang off `/gitlab/clients/<client>`."""

    def __init__(self, transport, default_client: str | None):
        self._t = transport
        self._default_client = default_client

    def _base(self, client: str | None) -> str:
        ref = client or self._default_client
        if not ref:
            raise OperationsError(
                "no client given and the OperationsClient has no client_id — pass client= or set "
                "OPERATIONS_CLIENT_ID"
            )
        return f"/gitlab/clients/{_seg(ref)}"


class GitlabConnectors:
    """`ops.gitlab.connectors` — the GitLab tokens operations.do holds. Needs `gitlab:*` scopes."""

    def __init__(self, transport):
        self._t = transport

    def list(self) -> list[dict]:
        return self._t.get("/gitlab/connectors") or []

    def get(self, connector: str) -> dict:
        """By id or name."""
        return self._t.get(f"/gitlab/connectors/{_seg(connector)}")

    def create(self, name: str, token: str, *, base_url: str | None = None) -> dict:
        """Verified against GitLab before it is stored. The response never contains the token."""
        body = {"name": name, "token": token}
        if base_url:
            body["base_url"] = base_url
        return self._t.post("/gitlab/connectors", body)

    def update(self, connector: str, *, name: str | None = None, token: str | None = None,
               base_url: str | None = None) -> dict:
        """Rename and/or rotate. A new token is verified before it replaces the old one."""
        body = {k: v for k, v in (("name", name), ("token", token), ("base_url", base_url)) if v}
        return self._t.put(f"/gitlab/connectors/{_seg(connector)}", body)

    def delete(self, connector: str) -> dict:
        """Removes it and unbinds every client that used it."""
        return self._t.delete(f"/gitlab/connectors/{_seg(connector)}")

    def verify(self, connector: str) -> dict:
        """`{"ok": bool, "error": str|None, "connector": {...}}` — a refused token is reported, not raised."""
        return self._t.post(f"/gitlab/connectors/{_seg(connector)}/verify")

    def create_project(self, connector: str, namespace: str, path: str, *,
                       visibility: str = "private", name: str | None = None,
                       description: str | None = None) -> dict:
        """Find-or-create `namespace/path` with the connector's token. An existing project is
        returned untouched, so it is safe to re-run."""
        body = {"namespace": namespace, "path": path, "visibility": visibility}
        if name:
            body["name"] = name
        if description:
            body["description"] = description
        return self._t.post(f"/gitlab/connectors/{_seg(connector)}/projects", body)

    def projects(self, connector: str, search: str | None = None) -> list[dict]:
        return self._t.get(f"/gitlab/connectors/{_seg(connector)}/projects",
                           params={"search": search} if search else None) or []


class GitlabBindings(_ClientScoped):
    """`ops.gitlab.bindings` — which connector and project a client uses."""

    def list(self) -> list[dict]:
        return self._t.get("/gitlab/clients") or []

    def get(self, client: str | None = None, *, live: bool = False) -> dict:
        return self._t.get(self._base(client), params={"live": "1"} if live else None)

    def bind(self, connector: str, project: str | int | None = None, *,
             client: str | None = None, default_ref: str | None = None) -> dict:
        """Needs `gitlab:write`. `project` is a path or id; omitted, the client's rc repo is used."""
        body: dict = {"connector": connector}
        if project is not None:
            body["project"] = project
        if default_ref is not None:
            body["default_ref"] = default_ref
        return self._t.put(self._base(client), body)

    def unbind(self, client: str | None = None) -> dict:
        return self._t.delete(self._base(client))


class GitlabVariables(_ClientScoped):
    """`ops.gitlab.variables` — CI/CD variables. `scope` is GitLab's environment_scope (default `*`)."""

    def list(self, *, client: str | None = None, reveal: bool = False, full: bool = False):
        """Keys and flags; `reveal=True` adds values and needs write access.

        `full=True` returns the whole response (`variables` plus the `binding` they came from)."""
        data = self._t.get(f"{self._base(client)}/variables",
                           params={"reveal": "1"} if reveal else None) or {}
        return data if full else data.get("variables", [])

    def get(self, key: str, *, client: str | None = None, scope: str = "*") -> dict:
        return self._t.get(f"{self._base(client)}/variables/{_seg(key)}",
                           params={"environment_scope": scope})

    def create(self, key: str, value: str, *, client: str | None = None, **flags) -> dict:
        """`flags`: protected, masked, raw, variable_type, environment_scope, description."""
        return self._t.post(f"{self._base(client)}/variables", {"key": key, "value": value, **flags})

    def update(self, key: str, *, client: str | None = None, scope: str = "*", **fields) -> dict:
        return self._t.put(f"{self._base(client)}/variables/{_seg(key)}", fields,
                           params={"environment_scope": scope})

    def set(self, key: str, value: str, *, client: str | None = None, **flags) -> dict:
        """Create or update. The result's `action` says which."""
        return self._t.put(f"{self._base(client)}/variables/{_seg(key)}",
                           {"upsert": True, "value": value, **flags})

    def bulk_set(self, variables: list[dict] | dict[str, str], *,
                 client: str | None = None) -> dict:
        """Create or update many: a `{KEY: value}` dict, or a list of `{key, value, ...flags}`."""
        if isinstance(variables, dict):
            variables = [{"key": k, "value": str(v)} for k, v in variables.items()]
        return self._t.put(f"{self._base(client)}/variables/bulk", {"variables": variables})

    def delete(self, key: str, *, client: str | None = None, scope: str = "*") -> dict:
        return self._t.delete(f"{self._base(client)}/variables/{_seg(key)}",
                              params={"environment_scope": scope})


class GitlabPipelines(_ClientScoped):
    """`ops.gitlab.pipelines` — watch, start, retry and cancel pipelines; read job logs."""

    def list(self, *, client: str | None = None, ref: str | None = None,
             status: str | None = None, per_page: int = 20, full: bool = False):
        """`full=True` returns the whole response, not only `pipelines`."""
        params = {"per_page": per_page}
        if ref:
            params["ref"] = ref
        if status:
            params["status"] = status
        data = self._t.get(f"{self._base(client)}/pipelines", params=params) or {}
        return data if full else data.get("pipelines", [])

    def latest(self, *, client: str | None = None, ref: str | None = None) -> dict | None:
        rows = self.list(client=client, ref=ref, per_page=1)
        return rows[0] if rows else None

    def get(self, pipeline_id: int, *, client: str | None = None) -> dict:
        """The pipeline and its jobs."""
        return self._t.get(f"{self._base(client)}/pipelines/{int(pipeline_id)}")

    def jobs(self, pipeline_id: int, *, client: str | None = None) -> list[dict]:
        return self._t.get(f"{self._base(client)}/pipelines/{int(pipeline_id)}/jobs") or []

    def timeline(self, pipeline_id: int, *, client: str | None = None) -> dict:
        """`{pipeline, jobs}` — each job's queued/started/finished times, `queued_duration` and
        runner (`{id, description}` or None), sorted by start with the never-started last."""
        return self._t.get(f"{self._base(client)}/pipelines/{int(pipeline_id)}/timeline") or {}

    def trigger(self, *, client: str | None = None, ref: str | None = None,
                variables: dict[str, str] | None = None) -> dict:
        """`ref` defaults to the binding's default ref, then the project's default branch."""
        body: dict = {}
        if ref:
            body["ref"] = ref
        if variables:
            body["variables"] = variables
        return self._t.post(f"{self._base(client)}/pipelines", body)

    def retry(self, pipeline_id: int, *, client: str | None = None) -> dict:
        return self._t.post(f"{self._base(client)}/pipelines/{int(pipeline_id)}/retry")

    def cancel(self, pipeline_id: int, *, client: str | None = None) -> dict:
        return self._t.post(f"{self._base(client)}/pipelines/{int(pipeline_id)}/cancel")

    def trace(self, job_id: int, *, client: str | None = None, tail: int = 200) -> dict:
        return self._t.get(f"{self._base(client)}/jobs/{int(job_id)}/trace",
                           params={"tail": tail})

    def retry_job(self, job_id: int, *, client: str | None = None) -> dict:
        return self._t.post(f"{self._base(client)}/jobs/{int(job_id)}/retry")

    def play_job(self, job_id: int, *, client: str | None = None) -> dict:
        """Start a manual job — e.g. a gated deploy."""
        return self._t.post(f"{self._base(client)}/jobs/{int(job_id)}/play")

    def wait(self, pipeline_id: int, *, client: str | None = None, timeout: float = 1800,
             interval: float = 10) -> dict:
        """Poll until the pipeline leaves the active statuses; returns it with its jobs.

        Raises OperationsTimeout if it is still running at `timeout` — which means "not finished",
        NOT "failed".
        """
        deadline = time.monotonic() + timeout
        while True:
            pipeline = self.get(pipeline_id, client=client)
            if pipeline.get("status") not in ACTIVE_PIPELINE_STATUSES:
                return pipeline
            if time.monotonic() >= deadline:
                raise OperationsTimeout(
                    f"pipeline {pipeline_id} still {pipeline.get('status')} after {timeout:.0f}s",
                    payload=pipeline,
                )
            time.sleep(interval)


class GitlabMergeRequests(_ClientScoped):
    """`ops.gitlab.merge_requests` — open, update, close, reopen and merge."""

    def list(self, *, client: str | None = None, state: str = "opened",
             per_page: int = 20, full: bool = False):
        """`full=True` returns the whole response, not only `merge_requests`."""
        data = self._t.get(f"{self._base(client)}/merge-requests",
                           params={"state": state, "per_page": per_page}) or {}
        return data if full else data.get("merge_requests", [])

    def get(self, iid: int, *, client: str | None = None) -> dict:
        return self._t.get(f"{self._base(client)}/merge-requests/{int(iid)}")

    def create(self, source_branch: str, title: str, *, client: str | None = None,
               target_branch: str | None = None, description: str | None = None,
               draft: bool = False, remove_source_branch: bool | None = None,
               squash: bool | None = None) -> dict:
        body = {"source_branch": source_branch, "title": title, "draft": draft}
        for key, value in (("target_branch", target_branch), ("description", description),
                           ("remove_source_branch", remove_source_branch), ("squash", squash)):
            if value is not None:
                body[key] = value
        return self._t.post(f"{self._base(client)}/merge-requests", body)

    def update(self, iid: int, *, client: str | None = None, **fields) -> dict:
        return self._t.put(f"{self._base(client)}/merge-requests/{int(iid)}", fields)

    def close(self, iid: int, *, client: str | None = None) -> dict:
        return self.update(iid, client=client, state_event="close")

    def reopen(self, iid: int, *, client: str | None = None) -> dict:
        return self.update(iid, client=client, state_event="reopen")

    def merge(self, iid: int, *, client: str | None = None, squash: bool | None = None,
              should_remove_source_branch: bool | None = None,
              merge_when_pipeline_succeeds: bool | None = None) -> dict:
        body = {k: v for k, v in (("squash", squash),
                                  ("should_remove_source_branch", should_remove_source_branch),
                                  ("merge_when_pipeline_succeeds", merge_when_pipeline_succeeds))
                if v is not None}
        return self._t.post(f"{self._base(client)}/merge-requests/{int(iid)}/merge", body)


class GitlabBranches(_ClientScoped):
    """`ops.gitlab.branches`."""

    def list(self, *, client: str | None = None, search: str | None = None) -> list[dict]:
        return self._t.get(f"{self._base(client)}/branches",
                           params={"search": search} if search else None) or []

    def create(self, branch: str, *, client: str | None = None, ref: str | None = None) -> dict:
        body = {"branch": branch}
        if ref:
            body["ref"] = ref
        return self._t.post(f"{self._base(client)}/branches", body)

    def delete(self, branch: str, *, client: str | None = None) -> dict:
        # A branch name may contain '/', which the route accepts as a path.
        return self._t.delete(f"{self._base(client)}/branches/{quote(branch, safe='/')}")


class GitlabDeployTokens(_ClientScoped):
    """`ops.gitlab.deploy_tokens` — narrow, expiring credentials for a machine.

    A deploy token reaches ONE project with only the scopes asked for (`read_repository`,
    `read_registry`, `write_registry`, …) and no API access. operations.do mints it with the
    connector's token, so the connector's token never leaves operations.do. One live token per
    (purpose, client): minting again revokes the previous one.

        cred = ops.gitlab.deploy_tokens.mint("harvest", ["read_repository"], days=1,
                                             client="acscrapers")
        url = f"https://{cred['username']}:{cred['token']}@gitlab.com/group/repo.git"
    """

    def mint(self, purpose: str, scopes: list[str], *, days: int = 1,
             client: str | None = None) -> dict:
        return self._t.post(f"{self._base(client)}/deploy-tokens",
                            {"purpose": purpose, "scopes": list(scopes), "expires_in_days": days})

    def list(self, *, client: str | None = None) -> list[dict]:
        """The tokens operations.do minted for this client — never their values."""
        return self._t.get(f"{self._base(client)}/deploy-tokens") or []

    def revoke(self, token_id: int, *, client: str | None = None) -> dict:
        return self._t.delete(f"{self._base(client)}/deploy-tokens/{int(token_id)}")


class GitlabRunners(_ClientScoped):
    """`gitlab.runners` — the runners a client's project can use, and how its jobs are routed."""

    def state(self, *, client: str | None = None) -> dict:
        """The runners, the binding, the routing mode."""
        return self._t.get(f"{self._base(client)}/runners") or {}

    def create(self, body: dict, *, client: str | None = None) -> dict:
        """Register a runner (`runner_type`, `description`, `tag_list`, `run_untagged`, `locked`…)."""
        return self._t.post(f"{self._base(client)}/runners", body)

    def attach(self, machine_id: str, *, scope: str = "group", group: str | None = None,
               name: str | None = None, client: str | None = None) -> dict:
        """Register an EXISTING runner machine for this client's project or one of its groups.

        `group` defaults to the project's top-level group; `name` to `<machine>-<group>`.
        Idempotent; the runner token goes to the box and is never returned."""
        body = {"machine_id": machine_id, "scope": scope}
        if group:
            body["group"] = group
        if name:
            body["name"] = name
        return self._t.post(f"{self._base(client)}/runners/attach", body)

    def set_routing(self, mode: str, *, client: str | None = None) -> dict:
        """`local` (own runners only) or `cloud` (GitLab's shared runners)."""
        return self._t.put(f"{self._base(client)}/runners/routing", {"mode": mode})

    def jobs(self, runner_id: int, *, since: str | None = None, until: str | None = None,
             status: str | None = None, limit: int | None = None,
             client: str | None = None) -> list[dict]:
        """A runner's jobs, newest first, across every project it serves. `since`/`until` (`2h`,
        `1d` or ISO) return every job that ran in that window. Each job carries `project`,
        `runner`, its times, `duration` and `queued_duration`; another project's job carries only
        path, id, name, stage, status and times (`own` is False)."""
        params: dict = {}
        if since:
            params["since"] = since
        if until:
            params["until"] = until
        if status:
            params["status"] = status
        if limit:
            params["limit"] = int(limit)
        return self._t.get(f"{self._base(client)}/runners/{int(runner_id)}/jobs",
                           params=params or None) or []

    def activity(self, *, since: str | None = None, until: str | None = None,
                 pipeline: int | None = None, client: str | None = None) -> dict:
        """Every runner the project can use with its jobs in the window, the gaps where it ran
        nothing, and this project's jobs that waited in each gap (`idle_gaps[].waiting`); plus
        `summary` (idle-while-waiting seconds per runner). `pipeline` narrows the waiting jobs to
        one pipeline and, without `since`, makes the window that pipeline's life."""
        params: dict = {}
        if since:
            params["since"] = since
        if until:
            params["until"] = until
        if pipeline:
            params["pipeline"] = int(pipeline)
        return self._t.get(f"{self._base(client)}/runners/activity", params=params or None) or {}

    def pause(self, runner_id: int, *, client: str | None = None) -> dict:
        return self._t.post(f"{self._base(client)}/runners/{int(runner_id)}/pause")

    def resume(self, runner_id: int, *, client: str | None = None) -> dict:
        return self._t.post(f"{self._base(client)}/runners/{int(runner_id)}/resume")

    def delete(self, runner_id: int, *, client: str | None = None) -> dict:
        return self._t.delete(f"{self._base(client)}/runners/{int(runner_id)}")

    def catalogue(self) -> dict:
        """Sizes and regions a runner machine can be spawned with (account-wide)."""
        return self._t.get("/gitlab/runners/catalogue") or {}


class GitlabRunnerMachines(_ClientScoped):
    """`gitlab.runner_machines` — droplets operations.do runs a GitLab runner on."""

    def create(self, body: dict, *, client: str | None = None) -> dict:
        """Spawn one (`name`, `scope`, `size`, `region`, `group`, …)."""
        return self._t.post(f"{self._base(client)}/runner-machines", body)

    def get(self, machine_id: str, *, client: str | None = None) -> dict:
        return self._t.get(f"{self._base(client)}/runner-machines/{_seg(machine_id)}") or {}

    def update_settings(self, machine_id: str, changes: dict, *, client: str | None = None) -> dict:
        return self._t.put(f"{self._base(client)}/runner-machines/{_seg(machine_id)}/settings", changes)

    def configure(self, machine_id: str, *, client: str | None = None) -> dict:
        """Rewrite the machine's config.toml from its stored settings, now."""
        return self._t.post(f"{self._base(client)}/runner-machines/{_seg(machine_id)}/configure")

    def inspect(self, machine_id: str, *, client: str | None = None) -> dict:
        """What fills its disk, what runs on it, which registrations are paused. Changes nothing."""
        return self._t.get(f"{self._base(client)}/runner-machines/{_seg(machine_id)}/inspect") or {}

    def clean(self, machine_id: str, *, client: str | None = None) -> dict:
        """Free its disk: paused, its job ends, unused images and cache go, resumed. Returns at once."""
        return self._t.post(f"{self._base(client)}/runner-machines/{_seg(machine_id)}/prune")

    def pause(self, machine_id: str, *, client: str | None = None) -> dict:
        """No NEW jobs, from any group it serves. Its running job goes on; the droplet stays up."""
        return self._t.post(f"{self._base(client)}/runner-machines/{_seg(machine_id)}/pause")

    def resume(self, machine_id: str, *, client: str | None = None) -> dict:
        return self._t.post(f"{self._base(client)}/runner-machines/{_seg(machine_id)}/resume")

    def rename(self, machine_id: str, name: str, *, droplet: bool = False,
               client: str | None = None) -> dict:
        """A new name for the machine (lowercase letters, digits, '-'; at most 40; unique on the
        account). `droplet=True` also renames its DigitalOcean droplet. GitLab registration
        descriptions are left alone. Needs write on the client that owns the machine."""
        body: dict = {"name": name}
        if droplet:
            body["droplet"] = True
        return self._t.patch(f"{self._base(client)}/runner-machines/{_seg(machine_id)}", body)

    def resize(self, machine_id: str, size: str, *, client: str | None = None) -> dict:
        return self._t.post(f"{self._base(client)}/runner-machines/{_seg(machine_id)}/resize",
                            {"size": size})

    def delete(self, machine_id: str, *, client: str | None = None, droplet: bool = False) -> dict:
        """Unregister and forget it; `droplet=True` destroys the droplet too."""
        return self._t.delete(f"{self._base(client)}/runner-machines/{_seg(machine_id)}",
                              params={"droplet": 1} if droplet else None)

    def live(self) -> dict:
        """What every runner machine is doing now (account-wide)."""
        return self._t.get("/gitlab/runner-machines/live") or {}

    def logs(self, since: str) -> dict:
        """Jobs the runners took, from their own logs, since `since` (account-wide)."""
        return self._t.get("/gitlab/runner-machines/logs", params={"since": since}) or {}


class GitlabRunnerJobs:
    """`gitlab.runner_jobs` — the CI jobs operations.do recorded (account-wide)."""

    def __init__(self, transport):
        self._t = transport

    def list(self, **params) -> dict:
        """`project`, `name`, `status`, `machine`, `pipeline`, `limit`, `cursor`. Answer has `jobs`
        and `next_cursor`."""
        return self._t.get("/gitlab/runner-jobs", params=params or None) or {}

    def stats(self, **params) -> dict:
        """Per job name: runs, failures, median and p90 duration (`project`, `days`)."""
        return self._t.get("/gitlab/runner-jobs/stats", params=params or None) or {}

    def get(self, job_id: int, **params) -> dict:
        """One job and its log lines (`source`: runner | gitlab, `tail`)."""
        return self._t.get(f"/gitlab/runner-jobs/{int(job_id)}", params=params or None) or {}

    def pipeline(self, pipeline_id: int) -> dict:
        return self._t.get(f"/gitlab/runner-jobs/pipelines/{int(pipeline_id)}") or {}


class GitlabPipelineHistory:
    """`gitlab.pipeline_history` — recorded pipelines across every project (account-wide)."""

    def __init__(self, transport):
        self._t = transport

    def list(self, **params) -> dict:
        """`project`, `ref`, `status`, `days`, `limit`."""
        return self._t.get("/gitlab/pipeline-history", params=params or None) or {}

    def get(self, pipeline_id: int) -> dict:
        return self._t.get(f"/gitlab/pipeline-history/{int(pipeline_id)}") or {}

    def projects(self, days: int | None = None) -> list[dict]:
        data = self._t.get("/gitlab/pipeline-history/projects",
                           params={"days": days} if days else None) or {}
        return data.get("projects") or []

    def graph(self, **params) -> dict:
        """The repo's CI graph with a pipeline laid on it (`project`, `pipeline`, `refresh`)."""
        return self._t.get("/gitlab/pipeline-history/graph", params=params or None) or {}

    def backfill(self, client: str, *, limit: int = 50) -> dict:
        """Pull a client's recent pipelines from GitLab into the history (max 50)."""
        return self._t.post(f"/gitlab/clients/{_seg(client)}/pipeline-history/backfill",
                            {"limit": min(int(limit), 50)})


class GitlabWebhook(_ClientScoped):
    """`gitlab.webhook` — the pipeline webhook operations.do installs on a client's project."""

    def status(self, *, client: str | None = None, check: bool = False) -> dict:
        return self._t.get(f"{self._base(client)}/webhook", params={"check": 1} if check else None)

    def install(self, *, client: str | None = None) -> dict:
        return self._t.post(f"{self._base(client)}/webhook")

    def remove(self, *, client: str | None = None) -> dict:
        return self._t.delete(f"{self._base(client)}/webhook")


class GitlabHealth(_ClientScoped):
    """`ops.gitlab.health` — is the client's GitLab wiring complete (binding, runners, allowlist…)."""

    def check(self, *, client: str | None = None) -> dict:
        return self._t.get(f"{self._base(client)}/health")


class GitlabPages(_ClientScoped):
    """`gitlab.pages` — the bound project's GitLab Pages site and its custom domains.

    Through operations.do's GitLab proxy (`/gitlab/clients/<c>/api/v4/projects/_/…`), so GitLab's
    own JSON comes back as is and no GitLab token is involved. A missing site or domain raises
    `OperationsNotFound`.

    A custom domain serves nothing useful until it is VERIFIED: GitLab re-checks unverified domains
    only on its own slow schedule, and while a domain is unverified a members-only site's sign-in
    redirect carries an empty `root_namespace_id`, so even the owner gets a 401 after signing in.
    Create the DNS records `add_domain` returns, then call `verify_domain`.
    """

    def _project(self, client: str | None, path: str = "") -> str:
        return f"{self._base(client)}/api/v4/projects/_{('/' + path) if path else ''}"

    def api(self, method: str, path: str = "", *, body: dict | None = None,
            params: dict | None = None, client: str | None = None):
        """Any proxied call under the bound project (`jobs`, `jobs/<id>/artifacts/<file>` …)."""
        return self._t.request(method.upper(), self._project(client, path),
                               json_body=body, params=params)

    def project(self, *, client: str | None = None) -> dict:
        return self._t.get(self._project(client)) or {}

    def set_access(self, level: str, *, client: str | None = None) -> dict:
        """`pages_access_level`: `private` (project members), `public`, `enabled` or `disabled`."""
        return self._t.put(self._project(client), {"pages_access_level": level}) or {}

    def site(self, *, client: str | None = None) -> dict:
        """The published site: `url`, `deployments`, `is_unique_domain_enabled`, `force_https`."""
        return self._t.get(self._project(client, "pages")) or {}

    def unpublish(self, *, client: str | None = None) -> None:
        self._t.delete(self._project(client, "pages"))

    def domains(self, *, client: str | None = None) -> list[dict]:
        return self._t.get(self._project(client, "pages/domains")) or []

    def domain(self, domain: str, *, client: str | None = None) -> dict:
        """One domain: `verified`, `verification_code`, `enabled_until`, `certificate`."""
        return self._t.get(self._project(client, f"pages/domains/{_seg(domain)}")) or {}

    def add_domain(self, domain: str, *, auto_ssl: bool = True, client: str | None = None) -> dict:
        return self._t.post(self._project(client, "pages/domains"),
                            {"domain": domain, "auto_ssl_enabled": auto_ssl}) or {}

    def verify_domain(self, domain: str, *, client: str | None = None) -> dict:
        """Ask GitLab to check the verification TXT record now; returns the domain."""
        return self._t.put(self._project(client, f"pages/domains/{_seg(domain)}/verify")) or {}

    def remove_domain(self, domain: str, *, client: str | None = None) -> None:
        self._t.delete(self._project(client, f"pages/domains/{_seg(domain)}"))


class Gitlab:
    """`ops.gitlab` — the namespace object."""

    def __init__(self, transport, default_client: str | None = None):
        self.connectors = GitlabConnectors(transport)
        self.bindings = GitlabBindings(transport, default_client)
        self.variables = GitlabVariables(transport, default_client)
        self.pipelines = GitlabPipelines(transport, default_client)
        self.merge_requests = GitlabMergeRequests(transport, default_client)
        self.branches = GitlabBranches(transport, default_client)
        self.deploy_tokens = GitlabDeployTokens(transport, default_client)
        self.health = GitlabHealth(transport, default_client)
        self.runners = GitlabRunners(transport, default_client)
        self.runner_machines = GitlabRunnerMachines(transport, default_client)
        self.runner_jobs = GitlabRunnerJobs(transport)
        self.pipeline_history = GitlabPipelineHistory(transport)
        self.webhook = GitlabWebhook(transport, default_client)
        self.pages = GitlabPages(transport, default_client)
