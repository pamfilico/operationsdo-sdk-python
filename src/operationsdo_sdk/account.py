"""Account-level families of the backend's `sdk` domain: droplets, platform status, env comparison."""

from __future__ import annotations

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
