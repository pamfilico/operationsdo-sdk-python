"""The entry point: `OperationsdoApiClient` (alias: `OperationsClient`).

One object, one API key, five namespaces (machines, keys, snapshots, gitlab, dns). Constructed from arguments or from the environment, and the
environment names deliberately match the ops CLI's `.operationsdorc` keys (`OPERATIONS_API_URL`,
`OPERATIONS_API_KEY`, `OPERATIONS_CLIENT_ID`) so a machine that already runs the CLI needs no second
set of variables.
"""

from __future__ import annotations

import os
import re

from operationsdo_sdk.account import ApiKeys, Droplets, Env, Status
from operationsdo_sdk.clients import Health
from operationsdo_sdk.dns import Dns
from operationsdo_sdk.do import Apps, Backups, Databases, Spaces
from operationsdo_sdk.errors import OperationsError
from operationsdo_sdk.gitlab import Gitlab
from operationsdo_sdk.http import Transport
from operationsdo_sdk.machines import MachineKeys, Machines, Snapshots
from operationsdo_sdk.namespace import Group


def safe_name(raw: str, *, prefix: str = "", max_length: int = 63) -> str:
    """A name the provider will accept.

    Hostnames allow letters, digits, dots and hyphens — and an UNDERSCORE is the trap, because it
    reads as perfectly ordinary and the provider answers 422. This has already cost one debugging
    session on a name built from a dataset key like `businessportal.gr/gr/software_wide`.

    Also trims to the length limit and strips leading/trailing hyphens, which are separately invalid.
    """
    slug = re.sub(r"[^a-zA-Z0-9.-]+", "-", f"{prefix}{raw}").strip("-.")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug[:max_length].strip("-.") or "machine"


#: The hosted operations.do API, and a laptop's local stack (`operationsdo run --staging-local`).
CLOUD_URL = "https://api.operations.do"
LOCAL_URL = "http://localhost:7010"


class OperationsdoApiClient:
    """Talk to operations.do — the hosted service or a local stack, same code.

        operationsdo = OperationsdoApiClient.from_env()
        key = ops.keys.create("harvest-1", public_key_text)
        m = ops.machines.create("harvest-1", key_ids=[key["id"]], tags=["harvest"])
        m = ops.machines.wait_until_active(m["id"])
        ...
        ops.machines.destroy_verified(m["id"])
        ops.keys.delete(key["id"])

    There is no provider credential anywhere in that sequence, and no provider name either.
    """

    def __init__(self, base_url: str, api_key: str, *, client_id: str | None = None,
                 timeout: int = 60, retries: int = 3, auth_header: str | None = None,
                 extra_headers: dict | None = None, on_response=None):
        """``retries``: attempts for 429/502/503/504 and connection errors — every method, so
        pass ``retries=1`` where a repeated POST would be harmful. ``auth_header``,
        ``extra_headers``, ``on_response``: see ``Transport``."""
        self._transport = Transport(base_url, api_key, timeout=timeout, retries=retries,
                                    auth_header=auth_header, extra_headers=extra_headers,
                                    on_response=on_response)
        #: Which ops client this key belongs to. Carried for logging and for callers that record it
        #: alongside their own rows; the API key is what actually scopes access.
        self.client_id = client_id
        self.machines = Machines(self._transport)
        self.keys = MachineKeys(self._transport)
        #: Disk images. The only way back into a machine whose key is gone.
        self.snapshots = Snapshots(self._transport)
        #: GitLab through operations.do — variables, pipelines, merge requests — with no GitLab
        #: token here. Client-addressed calls default to `client_id`.
        self.gitlab = Gitlab(self._transport, client_id)
        #: DNS through operations.do — only the names this key was granted
        #: (`client:<slug>:dns:<name>:read|write`), with no DigitalOcean token here.
        self.dns = Dns(self._transport, client_id)
        #: The backend's `sdk` domain, by family. The top-level `machines`, `keys`, `snapshots`
        #: and `dns` above are the same objects, kept for existing callers.
        self.droplets = Droplets(self._transport)
        self.status = Status(self._transport)
        self.env = Env(self._transport)
        #: operations.do API keys: list/create/update_scopes/revoke (owner session), and
        #: update_scopes_local (the local stack's internal route).
        self.api_keys = ApiKeys(self._transport)
        self.sdk = Group(machines=self.machines, machine_keys=self.keys,
                         snapshots=self.snapshots, dns=self.dns,
                         droplets=self.droplets, status=self.status, env=self.env,
                         api_keys=self.api_keys)
        #: The backend's `do` domain: DigitalOcean through operations.do.
        self.do = Group(spaces=Spaces(self._transport, client_id), apps=Apps(self._transport, client_id),
                        backups=Backups(self._transport, client_id),
                        databases=Databases(self._transport, client_id))
        #: The backend's `clients` domain: is a client up (`clients.health.check()`).
        self.clients = Group(health=Health(self._transport, client_id))

    # -- constructors ---------------------------------------------------------------------------

    @classmethod
    def cloud(cls, api_key: str, **kwargs) -> "OperationsdoApiClient":
        """The hosted API (https://api.operations.do)."""
        return cls(CLOUD_URL, api_key, **kwargs)

    @classmethod
    def local(cls, api_key: str, *, port: int = 7010, **kwargs) -> "OperationsdoApiClient":
        """A local operations.do stack. Its `internal` routes answer only here."""
        return cls(f"http://localhost:{port}", api_key, **kwargs)

    # -- escape hatch ---------------------------------------------------------------------------

    def request(self, method: str, path: str, *, json_body: dict | None = None,
                params: dict | None = None, timeout: int | None = None):
        """Any route, by path under /api/v1 (`request("GET", "/platform/health")`).

        For routes no namespace wraps yet. Returns the envelope's `data`, raises the typed errors.
        """
        if not path.startswith("/"):
            path = "/" + path
        return self._transport.request(method.upper(), path, json_body=json_body,
                                       params=params, timeout=timeout)

    @classmethod
    def from_env(cls, **kwargs) -> "OperationsdoApiClient":
        """Build from `OPERATIONS_API_URL` / `OPERATIONS_API_KEY` / `OPERATIONS_CLIENT_ID`.

        Raises rather than returning a half-configured client, because the alternative is a clear
        failure now versus a 401 from somewhere deep in a provisioning sequence later.
        """
        base_url = os.getenv("OPERATIONS_API_URL", "").strip()
        api_key = os.getenv("OPERATIONS_API_KEY", "").strip()
        missing = [n for n, v in (("OPERATIONS_API_URL", base_url),
                                  ("OPERATIONS_API_KEY", api_key)) if not v]
        if missing:
            raise OperationsError(
                f"missing environment: {', '.join(missing)}. These are the same names the ops CLI "
                "reads from .operationsdorc."
            )
        return cls(base_url, api_key,
                   client_id=os.getenv("OPERATIONS_CLIENT_ID", "").strip() or None, **kwargs)

    def health(self) -> dict:
        """Cheap round trip that proves the key works before anything is provisioned."""
        return self._transport.get("/sdk/health")

    def __repr__(self) -> str:  # never print the key
        return (f"OperationsdoApiClient(base_url={self._transport.base_url!r}, "
                f"client_id={self.client_id!r})")


#: The 0.x name. existing callers import it; it stays until 1.0.
OperationsClient = OperationsdoApiClient
