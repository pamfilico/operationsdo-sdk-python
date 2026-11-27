"""Machines and the keys that open them.

Every method here is a thin call onto operations.do's `/sdk/machines*` surface. There is deliberately
no cloud vocabulary in the signatures — no droplet, no instance, no AMI — because the caller is not
supposed to learn which provider is underneath, and a method called `create_droplet` would leak that
into every call site and make the next provider a breaking change.

The `wait_*` helpers exist because provider actions are ASYNCHRONOUS and the single most common bug in
code like this is treating the POST as completion: you get a machine id back, you try to SSH into it,
and it is still booting.
"""

from __future__ import annotations

import time
from typing import Any

from operationsdo_sdk.errors import OperationsNotFound, OperationsTimeout

#: What operations.do defaults to when the caller does not say. Stated here so a caller can read the
#: default rather than discover it.
DEFAULT_REGION = "fra1"
DEFAULT_SIZE = "s-1vcpu-1gb"
DEFAULT_IMAGE = "ubuntu-24-04-x64"

#: Actions operations.do accepts. `rebuild` is the interesting one for long-lived fleets: same machine,
#: same IP, fresh disk — which is how you recycle a box whose disk is dirty without paying for a new
#: boot or losing an IP that is not rate-limited.
ACTIONS = (
    "reboot", "power_on", "power_off", "power_cycle", "shutdown",
    "enable_backups", "disable_backups", "rebuild", "resize", "snapshot", "rename",
)


class Machines:
    """`ops.machines` — create, read, act on and destroy machines."""

    def __init__(self, transport):
        self._t = transport

    # ---- read ---------------------------------------------------------------------------

    def list(self, *, tag: str | None = None) -> list[dict]:
        """Every machine, newest-provider-order. `tag` narrows it server-side.

        Tag filtering is how a fleet finds its OWN machines rather than every machine on the account —
        which matters because an account usually also holds production boxes that must never be
        touched by a reaper.
        """
        return self._t.get("/sdk/machines", params={"tag": tag} if tag else None) or []

    def get(self, machine_id: int) -> dict:
        return self._t.get(f"/sdk/machines/{machine_id}")

    def exists(self, machine_id: int) -> bool:
        """Is it still there? The honest way to confirm a destroy actually happened."""
        try:
            self.get(machine_id)
            return True
        except OperationsNotFound:
            return False

    def sizes(self, *, region: str | None = None) -> list[dict]:
        """Plans available, cheapest first, each with `hourly_usd`.

        Worth using rather than hard-coding a price table: a caller that BILLS for machine time and
        keeps its own copy of the rates will silently bill the wrong amount the day they change.
        """
        return self._t.get("/sdk/machine-sizes", params={"region": region} if region else None) or []

    # ---- write --------------------------------------------------------------------------

    def create(
        self,
        name: str,
        *,
        size: str = DEFAULT_SIZE,
        region: str = DEFAULT_REGION,
        image: str = DEFAULT_IMAGE,
        key_ids: list[int] | None = None,
        tags: list[str] | None = None,
        user_data: str | None = None,
        ipv6: bool = True,
        backups: bool = False,
    ) -> dict:
        """Provision a machine and return it in the neutral shape.

        `name` must satisfy the provider's hostname rules — letters, digits, dots and hyphens. An
        underscore is the one that bites, because it looks fine and the provider rejects it with a 422.
        Use :func:`safe_name` if the name comes from anywhere but a literal.

        Returns immediately; the machine is NOT reachable yet. Follow with `wait_until_active`.
        """
        return self._t.post("/sdk/machines", {
            "name": name,
            "size": size,
            "region": region,
            "image": image,
            "ssh_keys": key_ids,
            "tags": tags,
            "user_data": user_data,
            "ipv6": ipv6,
            "backups": backups,
        })

    def retag(self, machine_id: int, *, prefix: str, tags: list[str]) -> dict:
        """Replace this machine's tags WITHIN one prefix family. Returns the tags it now carries.

        A tag is the only durable label a machine carries, so a caller that provisions ephemeral
        machines writes its deadline into one — `dsttl:<epoch>` — and can then clean up from the
        provider inventory alone, after a total loss of its own database.

        Until this call existed, tags could only be set by `create`, so a deadline that later MOVED
        left the tag asserting something false with nothing able to correct it. Five of ten live
        harvest machines carried a tag up to 26 days earlier than the deadline their owner was
        honouring, and the only remedy was destroying a working machine to re-create it.

        `prefix` is required and every tag must start with it. That is not ceremony: the machine's
        other tags are how a reaper finds it at all, and a wholesale replace would make dropping
        them easy and silent. Idempotent, and the server attaches before it detaches so the machine
        is never momentarily unlabelled.
        """
        return self._t.put(f"/sdk/machines/{machine_id}/tags",
                           {"prefix": prefix, "tags": tags})

    def destroy(self, machine_id: int) -> dict:
        """Destroy a machine. The response carries `verified_gone`.

        CHECK IT. A destroy that reports success and leaves the machine running is the one failure
        here that costs real money, quietly, by the hour — and it is invisible unless something reads
        the machine back.
        """
        return self._t.delete(f"/sdk/machines/{machine_id}")

    def act(self, machine_id: int, action: str, **extras) -> dict:
        """Power, reset, resize, snapshot or rename. Returns `{action_id, status}` — asynchronous.

        `rebuild` needs `image=`, `resize` needs `size=`, `snapshot` and `rename` need `name=`.
        operations.do validates that, because the provider accepts an incomplete action and then fails
        later, which would show the caller a success it cannot act on.
        """
        if action not in ACTIONS:
            raise ValueError(f"action must be one of {ACTIONS}, got {action!r}")
        return self._t.post(f"/sdk/machines/{machine_id}/action", {"type": action, **extras})

    def snapshot(self, machine_id: int, name: str, *, wait: bool = True,
                 timeout: int = 1800) -> dict:
        """Image a machine's disk and return `{snapshot_id, name, action_id, ...}`.

        A snapshot is the one route to the data on a machine you can no longer log into — no provider
        can inject a key into a running instance — so this is the backstop for the whole fleet, not a
        backup nicety.

        The reason this is a method and not two lines at the call site: **the provider's snapshot
        action does not return the snapshot's id.** It returns an action id, and the image appears on
        the account some minutes later, identifiable only by the name you passed. Code that assumes
        otherwise records `None` and loses the only handle on the disk it just paid to copy. So the
        name must be unique, and this resolves it after the action completes.

        `wait=False` returns `{action_id, snapshot_id: None}` — the caller must resolve it later via
        `ops.snapshots.find_by_name(name)`.
        """
        started = self.act(machine_id, "snapshot", name=name)
        action_id = started.get("action_id")
        out: dict[str, Any] = {"machine_id": machine_id, "name": name,
                               "action_id": action_id, "snapshot_id": None,
                               "status": started.get("status")}
        if not wait:
            return out

        if action_id:
            # Imaging a multi-GB disk is minutes, not seconds; the default timeout reflects that.
            final = self.wait_for_action(machine_id, action_id, timeout=timeout)
            out["status"] = final.get("status")

        snaps = Snapshots(self._t)
        # The image can lag the action's own "completed" by a beat, so give it a few passes rather
        # than concluding from one read that an expensive snapshot was not created.
        deadline = time.time() + 120
        while time.time() < deadline:
            found = snaps.find_by_name(name)
            if found:
                out["snapshot_id"] = str(found.get("id"))
                # operations.do says `size_gb`; the provider says `size_gigabytes`. Read both —
                # reporting no size for a real charge is how a forgotten snapshot bills unseen.
                out["size_gb"] = found.get("size_gb", found.get("size_gigabytes"))
                out["created_at"] = found.get("created_at")
                return out
            time.sleep(5)
        return out

    def action_status(self, machine_id: int, action_id: int) -> dict:
        """`in-progress` | `completed` | `errored`."""
        return self._t.get(f"/sdk/machines/{machine_id}/action/{action_id}")

    # ---- convenience that encodes the asynchrony -----------------------------------------

    def wait_until_active(self, machine_id: int, *, timeout: int = 300,
                          interval: int = 5) -> dict:
        """Block until the machine reports active and has a public IP.

        Both conditions, not just `status == "active"`: the provider marks a machine active a little
        before the address is attached, so a caller that waits only on status gets a machine with
        `ip: None` and fails on the next line.
        """
        deadline = time.monotonic() + timeout
        last: dict[str, Any] = {}
        while time.monotonic() < deadline:
            last = self.get(machine_id)
            if last.get("status") == "active" and last.get("ip"):
                return last
            time.sleep(interval)
        raise OperationsTimeout(
            f"machine {machine_id} was still {last.get('status') or 'unknown'} after {timeout}s — "
            "it is probably still booting, NOT failed. Do not create a replacement without "
            "destroying this one.",
            payload=last,
        )

    def wait_for_action(self, machine_id: int, action_id: int, *, timeout: int = 600,
                        interval: int = 5) -> dict:
        """Block until an action completes. Raises on `errored`, times out on still-running."""
        deadline = time.monotonic() + timeout
        last: dict[str, Any] = {}
        while time.monotonic() < deadline:
            last = self.action_status(machine_id, action_id)
            status = last.get("status")
            if status == "completed":
                return last
            if status == "errored":
                raise OperationsTimeout(
                    f"action {action_id} on machine {machine_id} errored", payload=last
                )
            time.sleep(interval)
        raise OperationsTimeout(
            f"action {action_id} on machine {machine_id} was still {last.get('status')} "
            f"after {timeout}s", payload=last,
        )

    def destroy_verified(self, machine_id: int, *, attempts: int = 3,
                         interval: int = 4) -> bool:
        """Destroy, then confirm absence, retrying the confirmation.

        The confirmation is retried rather than the destroy: the provider deletes asynchronously, so an
        immediate read-back can still find the machine. Retrying the DESTROY would be the wrong fix —
        it is already gone, and a second delete is noise.
        """
        self.destroy(machine_id)
        for _ in range(max(1, attempts)):
            if not self.exists(machine_id):
                return True
            time.sleep(interval)
        return not self.exists(machine_id)


class Snapshots:
    """`ops.snapshots` — the disk images that make a lost machine recoverable.

    They bill for their size for as long as they exist, so the lifecycle is deliberate:
    snapshot -> boot a clone -> drain the data -> destroy the clone -> **delete the snapshot**.
    Skipping the last step is a slow, invisible charge for a disk nobody will read again.
    """

    def __init__(self, transport):
        self._t = transport

    def list(self, *, name_contains: str | None = None) -> list[dict]:
        """Every snapshot on the account, newest first is NOT guaranteed — sort if you care."""
        return self._t.get("/sdk/machine-snapshots",
                           params={"name_contains": name_contains} if name_contains else None) or []

    def get(self, snapshot_id: str) -> dict:
        return self._t.get(f"/sdk/machine-snapshots/{snapshot_id}")

    def delete(self, snapshot_id: str) -> dict:
        """Delete a snapshot. Do this once its data is drained and verified, never before."""
        return self._t.delete(f"/sdk/machine-snapshots/{snapshot_id}")

    def exists(self, snapshot_id: str) -> bool:
        try:
            self.get(snapshot_id)
            return True
        except OperationsNotFound:
            return False

    def find_by_name(self, name: str) -> dict | None:
        """The snapshot with this exact name, or None.

        This is how a snapshot id is obtained at all (see `Machines.snapshot`), which is why the
        name a caller passes must be unique on the account.
        """
        return next((s for s in self.list() if s.get("name") == name), None)

    def find_for_machine(self, machine_id: int) -> list[dict]:
        """Snapshots taken from this machine — the recovery candidates after it is gone."""
        want = str(machine_id)
        return [s for s in self.list()
                if want in [str(r) for r in (s.get("resource_id") and [s["resource_id"]] or [])]]


class MachineKeys:
    """`ops.keys` — the public keys that open machines.

    Register a public key, use its id in `machines.create(key_ids=[...])`, and delete it when the
    machine is gone. A fleet that mints a keypair per machine (so a lost box's key is worthless) MUST
    delete, or the account collects one dead key per machine forever.
    """

    def __init__(self, transport):
        self._t = transport

    def list(self) -> list[dict]:
        return self._t.get("/sdk/machine-keys") or []

    def create(self, name: str, public_key: str) -> dict:
        """Register a public key. Returns `{id, name, fingerprint}`."""
        return self._t.post("/sdk/machine-keys", {"name": name, "public_key": public_key})

    def delete(self, key_id: int) -> dict:
        return self._t.delete(f"/sdk/machine-keys/{key_id}")

    def find_by_name(self, name: str) -> dict | None:
        """The key with this name, or None. Useful because registering a duplicate NAME is rejected."""
        return next((k for k in self.list() if k.get("name") == name), None)
