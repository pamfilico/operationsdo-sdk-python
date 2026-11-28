"""Account-level families of the backend's `sdk` domain: droplets, platform status, env comparison,
API keys."""

from __future__ import annotations

from urllib.parse import quote

from operationsdo_sdk.namespace import Namespace


class Droplets(Namespace):
    """`operationsdo.sdk.droplets` — the account's droplets as operations.do lists them."""

    def list(self) -> list[dict]:
        return self._t.get("/sdk/droplets") or []

    def get(self, droplet_id: int) -> dict:
        return self._t.get(f"/sdk/droplets/{int(droplet_id)}")

    def action(self, droplet_id: int, action_type: str) -> dict:
        """`reboot`, `power_cycle`, `shutdown`, `power_on`, …"""
        return self._t.post(f"/sdk/droplets/{int(droplet_id)}/action", {"type": action_type})


class Status(Namespace):
    """`operationsdo.sdk.status` — is operations.do itself up."""

    def health(self) -> dict:
        return self._t.get("/sdk/health")

    def deploy_status(self) -> dict:
        """Database, Redis and the running version."""
        return self._t.get("/sdk/deploy/status")


class Env(Namespace):
    """`operationsdo.sdk.env` — compare a local env file with what a project's CI holds."""

    def compare(self, body: dict) -> dict:
        """`project_id`, `var_name`, `local` (the file's text), and `gitlab_token` if any."""
        return self._t.post("/sdk/env/compare", body)


class ApiKeys(Namespace):
    """`ops.api_keys` — the account's operations.do API keys.

    `list`, `create`, `update_scopes` and `revoke` take an OWNER SESSION (construct the client with
    the dashboard session token, which goes in `SAAS-TOKEN`): an API key can never widen its own
    scopes. `update_scopes_local` is the same change through the LOCAL stack's internal route
    (`OperationsdoApiClient.local(...)`, the operator's own machine — production answers 404).

    `key` is the key's id, name (`ci:musicfast`) or prefix (`ops_1a2b3c4d`).
    """

    def list(self) -> list[dict]:
        return self._t.get("/sdk/api-keys") or []

    def create(self, name: str, scopes: list[str], *, expires_at: str | None = None) -> dict:
        """Returns the key ONCE, in `key`; only its hash is stored."""
        return self._t.post("/sdk/api-keys", {"name": name, "scopes": scopes, "expires_at": expires_at})

    def update_scopes(self, key: str, *, add: list[str] | None = None,
                      remove: list[str] | None = None) -> dict:
        return self._t.request("PATCH", f"/sdk/api-keys/{quote(str(key), safe='')}",
                               json_body={"add_scopes": add or [], "remove_scopes": remove or []})

    def update_scopes_local(self, owner_email: str, key: str, *, add: list[str] | None = None,
                            remove: list[str] | None = None) -> dict:
        return self._t.post("/internal/keys/scopes", {
            "owner_email": owner_email, "key": key,
            "add_scopes": add or [], "remove_scopes": remove or [],
        })

    def revoke(self, key_id: str) -> dict:
        return self._t.delete(f"/sdk/api-keys/{key_id}")
