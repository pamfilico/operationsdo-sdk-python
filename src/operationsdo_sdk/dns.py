"""`ops.dns` — one client's DNS through operations.do, with no DigitalOcean token in the caller.

operations.do holds the DigitalOcean token. A caller holds a key minted with a DNS grant for its own
client and sees exactly the names it was granted — never the rest of the account, never a suite
sibling's domains, never the other names in a shared zone:

    client:<slug>:dns:<zone-or-name>:read     list records at or under <zone-or-name>
    client:<slug>:dns:<zone-or-name>:write    also create / update / delete them

e.g. `client:example-app:dns:example.com:write` gives example-app the whole `example.com` zone and nothing else.

    ops = OperationsClient.from_env()             # OPERATIONS_CLIENT_ID=example-app
    ops.dns.zones()                               # [{"zone": "example.com", "names": [...], "access": "write"}]
    for r in ops.dns.records(type="TXT"):
        print(r["fqdn"], r["data"])
    rec = ops.dns.create("TXT", "_verify", "token-123", ttl=300)
    ops.dns.update(rec["id"], data="token-456")
    ops.dns.delete(rec["id"])

    # idempotent: make `api.example.com` an A record pointing at the droplet
    ops.dns.upsert("A", "api", "203.0.113.7")

Record names may be relative to the zone (`api`, `@` for the apex) or absolute (`api.example.com`).
Every method takes `client=` and defaults to the client the `OperationsClient` was built for, and
`domain=` (the zone) which may be omitted when the key holds exactly one zone.

SOA records and the zone's own NS records are never writable here; each record carries a
`writable` flag saying what this key may change.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from operationsdo_sdk.errors import OperationsError


def _seg(value: Any) -> str:
    return quote(str(value), safe="")


class Dns:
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
        return f"/sdk/dns/clients/{_seg(ref)}"

    # ----------------------------------------------------------------- reads

    def zones(self, *, client: str | None = None) -> list[dict]:
        """The zones this key may look into, and the names granted inside each."""
        return (self._t.get(f"{self._base(client)}/zones") or {}).get("zones", [])

    def records(self, *, domain: str | None = None, type: str | None = None,
                name: str | None = None, client: str | None = None) -> list[dict]:
        """Records the key may see. Narrow with `type=` (`"TXT"`) and/or `name=` (`"api"`)."""
        params = {k: v for k, v in (("domain", domain), ("type", type), ("name", name)) if v}
        data = self._t.get(f"{self._base(client)}/records", params=params or None) or {}
        return data.get("records", [])

    def find(self, type: str, name: str, *, domain: str | None = None,
             client: str | None = None) -> list[dict]:
        """Records of one type at one name (`find("A", "api")`)."""
        return self.records(domain=domain, type=type, name=name, client=client)

    # ---------------------------------------------------------------- writes

    def create(self, type: str, name: str, data: str, *, ttl: int = 300,
               priority: int | None = None, port: int | None = None, weight: int | None = None,
               flags: int | None = None, tag: str | None = None, domain: str | None = None,
               client: str | None = None) -> dict:
        body: dict = {"type": type, "name": name, "data": data, "ttl": ttl}
        for key, value in (("priority", priority), ("port", port), ("weight", weight),
                           ("flags", flags), ("tag", tag), ("domain", domain)):
            if value is not None:
                body[key] = value
        return self._t.post(f"{self._base(client)}/records", body)

    def update(self, record_id: int, *, data: str | None = None, ttl: int | None = None,
               name: str | None = None, type: str | None = None, priority: int | None = None,
               domain: str | None = None, client: str | None = None) -> dict:
        body = {k: v for k, v in (("data", data), ("ttl", ttl), ("name", name), ("type", type),
                                  ("priority", priority), ("domain", domain)) if v is not None}
        return self._t.put(f"{self._base(client)}/records/{int(record_id)}", body)

    def delete(self, record_id: int, *, domain: str | None = None,
               client: str | None = None) -> dict:
        params = {"domain": domain} if domain else None
        return self._t.delete(f"{self._base(client)}/records/{int(record_id)}", params=params)

    def upsert(self, type: str, name: str, data: str, *, ttl: int = 300,
               domain: str | None = None, client: str | None = None) -> dict:
        """Make exactly one `type` record at `name` hold `data`.

        Creates it when absent, updates it when the data or TTL differ, and returns it unchanged
        when it already matches. With several records of that type at that name (round-robin A,
        multiple TXT) it refuses rather than guess which one to change — use create/update/delete.
        """
        existing = self.find(type, name, domain=domain, client=client)
        if not existing:
            return self.create(type, name, data, ttl=ttl, domain=domain, client=client)
        if len(existing) > 1:
            raise OperationsError(
                f"{len(existing)} {type} records at {existing[0]['fqdn']}; upsert changes one. "
                "Use create/update/delete."
            )
        record = existing[0]
        if record.get("data") == data and record.get("ttl") == ttl:
            return record
        return self.update(record["id"], data=data, ttl=ttl, domain=record.get("zone"),
                           client=client)

    # ------------------------------------------------- account-wide (account keys only)
    #
    # The legacy `/sdk/dns/*` routes: every zone on the account, for a key carrying the
    # account-wide `dns` / `dns:read` / `dns:write` scope. A client-scoped key gets 403 here —
    # use the methods above, which take that client's grants.

    def account_zones(self) -> list[dict]:
        return self._t.get("/sdk/dns/domains") or []

    def add_zone(self, domain: str) -> dict:
        """Create a zone on the account (needs `dns:write`)."""
        return self._t.post("/sdk/dns/domains", {"domain": domain})

    def account_records(self, domain: str) -> list[dict]:
        return self._t.get("/sdk/dns/records", params={"domain": domain}) or []

    def account_create(self, domain: str, type: str, name: str, data: str, *, ttl: int = 300,
                       priority: int | None = None, group: str | None = None) -> dict:
        body: dict = {"domain": domain, "type": type, "name": name, "data": data, "ttl": ttl}
        if priority is not None:
            body["priority"] = priority
        if group:
            body["group"] = group
        return self._t.post("/sdk/dns/records", body)

    def account_delete(self, domain: str, record_id: int) -> dict:
        return self._t.delete("/sdk/dns/records",
                              json_body={"domain": domain, "record_id": record_id})
