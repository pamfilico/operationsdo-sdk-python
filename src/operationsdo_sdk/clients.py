"""The backend's `clients` domain: `operationsdo.clients.health` — is a client up right now."""

from __future__ import annotations

from operationsdo_sdk.errors import OperationsError
from operationsdo_sdk.namespace import Namespace, seg


class Health(Namespace):
    """Live health of a client's machines and apps, checked by operations.do (no SSH key needed here).

    ``client`` is a slug or id and defaults to the SDK's ``client_id``. A suite or a machine's owner gets
    ``machines``, each with its ``apps``; one app gets ``app`` and its ``machine``. ``level`` is ``up``,
    ``attention``, ``down`` or ``unknown``; ``todo`` never changes it. Reads need ``client:<slug>:read``.
    """

    def check(self, client: str | None = None) -> dict:
        """Check now; takes seconds. ``POST /clients/<client>/live-health``."""
        return self._t.post(f"/clients/{self._client(client)}/live-health", timeout=120)

    def latest(self, client: str | None = None) -> dict:
        """The last saved result, instantly. ``GET /clients/<client>/live-health``."""
        return self._t.get(f"/clients/{self._client(client)}/live-health")

    def incidents(self, client: str | None = None, *, open: bool | None = None, before: str | None = None,
                  limit: int | None = None) -> dict:
        """Problems, newest first: ``{incidents, next_before}``. ``GET …/live-health/incidents``."""
        params = {"open": "1" if open else None, "before": before, "limit": limit}
        return self._t.get(f"/clients/{self._client(client)}/live-health/incidents",
                           params={k: v for k, v in params.items() if v is not None})

    def watch(self, client: str | None = None, **settings) -> dict:
        """Automatic checks: read them, or change the ones you pass (``client:<slug>:write``).

        ``enabled``, ``every_minutes`` (5, 10, 15, 30, 60), ``notify_email``, ``weekly_email``,
        ``weekly_day`` (0 = Monday), ``weekly_time`` ("09:00"), ``timezone``, ``email_to``.
        ``GET`` / ``PUT …/live-health/watch``.
        """
        path = f"/clients/{self._client(client)}/live-health/watch"
        return self._t.put(path, settings) if settings else self._t.get(path)

    def restart(self, client: str | None = None, *, machine: str, confirm: str) -> dict:
        """DANGEROUS: restart a machine; every app on it goes offline for a minute or two.

        ``machine`` is its name or IP, ``confirm`` must be its name. Only the machine's owner client may
        (``client:<slug>:write`` and ``droplets``). Returns at once: read ``latest()`` until the machine's
        ``restart["state"]`` is ``done`` or ``failed``. ``POST …/live-health/machines/<ip>/restart``.
        """
        return self._t.post(f"{self._machine(client, machine)}/restart", {"confirm": confirm}, timeout=120)

    def cleanup(self, client: str | None = None, *, machine: str, **settings) -> dict:
        """Remove a machine's old image versions on a schedule: ``enabled``, ``every_hours`` (6, 12, 24, 168).

        Keeps every image a container uses and the version before it; nothing stops. Off until switched on, by the
        machine's owner client. The state and last result are the machine's ``cleanup`` in ``latest()``.
        ``PUT …/live-health/machines/<ip>/cleanup``.
        """
        return self._t.put(f"{self._machine(client, machine)}/cleanup", settings)

    def clean(self, client: str | None = None, *, machine: str) -> dict:
        """The same, now. Returns at once: read ``latest()`` until ``cleanup["last"]["state"]`` is not ``running``."""
        return self._t.post(f"{self._machine(client, machine)}/cleanup")

    def _machine(self, client: str | None, machine: str) -> str:
        ref = self._client(client)
        ip = machine
        if not machine.replace(".", "").isdigit():
            result = self._t.get(f"/clients/{ref}/live-health")
            found = [*(result.get("machines") or []), *([result["machine"]] if result.get("machine") else [])]
            ip = next((m["ip"] for m in found if m["name"] == machine), None)
            if ip is None:
                raise OperationsError(f"this client has no machine {machine!r}")
        return f"/clients/{ref}/live-health/machines/{seg(ip)}"
