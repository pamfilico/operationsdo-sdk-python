"""`operationsdo.do` — DigitalOcean through operations.do (the provider token stays in operations.do)."""

from __future__ import annotations

from operationsdo_sdk.namespace import Namespace, seg


class Spaces(Namespace):
    """`operationsdo.do.spaces` — one client's Spaces buckets and their scoped keys."""

    def _base(self, client: str | None) -> str:
        return f"/do/spaces/clients/{self._client(client)}"

    def buckets(self, *, client: str | None = None) -> dict:
        return self._t.get(f"{self._base(client)}/buckets")

    def create_bucket(self, body: dict, *, client: str | None = None) -> dict:
        """`bucket`, `region`, `prefixes`, `permission`, `key_name`, `replace_keys`. Answers with the
        bucket and a key scoped to it (the secret is shown once)."""
        return self._t.post(f"{self._base(client)}/buckets", body)

    def delete_key(self, access_key: str, *, client: str | None = None) -> dict:
        return self._t.delete(f"{self._base(client)}/keys/{seg(access_key)}")

    def copy(self, source_bucket: str, destination_bucket: str, *, source_prefix: str = "",
             destination_prefix: str = "", region: str = "fra1", acl: str = "private",
             overwrite: bool = False, dry_run: bool = False, keys: list[str] | None = None,
             timeout: int = 900) -> dict:
        """Copy every object under ``source_prefix`` to ``destination_prefix`` + the same relative
        key, server side (S3 CopyObject inside one region — no bytes pass through the caller).

        Not per-client: an account-level key may copy between any buckets; a client-scoped key
        needs ``client:<owner>:read`` on the source's owner and ``client:<owner>:write`` on the
        destination's. Existing destination objects are skipped unless ``overwrite``; ``dry_run``
        only plans. ``keys`` (relative to ``source_prefix``) copies only those objects; unknown ones
        come back in ``missing``. Answers ``{copied, skipped, failed, missing, bytes, ...}``.
        """
        body = {
            "source_bucket": source_bucket, "source_prefix": source_prefix,
            "destination_bucket": destination_bucket, "destination_prefix": destination_prefix,
            "region": region, "acl": acl, "overwrite": overwrite, "dry_run": dry_run,
        }
        if keys is not None:
            body["keys"] = list(keys)
        return self._t.post("/do/spaces/copy", body, timeout=timeout)

    def cdn_endpoints(self) -> dict:
        """The account's CDN endpoints — ``{endpoints: [{origin, bucket, endpoint, custom_domain,
        ttl, certificate_id, certificate_state, ...}]}``. A client-scoped key sees only its own
        buckets' endpoints. ``GET /do/spaces/cdn``."""
        return self._t.get("/do/spaces/cdn")

    def ensure_cdn(self, bucket: str, domain: str, *, region: str = "fra1", ttl: int = 3600,
                   dry_run: bool = False, timeout: int = 150) -> dict:
        """Put ``bucket`` behind DigitalOcean's CDN at ``https://<domain>``, server side and
        idempotently: a Let's Encrypt certificate for ``domain`` (reused when one covers it), the
        CDN endpoint for ``<bucket>.<region>.digitaloceanspaces.com`` with that domain + certificate
        + ``ttl``, and ``CNAME <domain> → <bucket>.<region>.cdn.digitaloceanspaces.com.``.

        The domain's zone must be DNS-hosted by DigitalOcean. Answers ``{status, certificate,
        endpoint, dns_record, cdn_url, ...}``; ``status`` is ``ready``, ``dry_run`` or
        ``pending_certificate`` (the certificate is not issued yet — call again; it is reused).
        A conflict (another record at the name, the domain on another endpoint) raises
        ``OperationsError`` with the reason. A client-scoped key needs ``client:<owner>:write`` and
        ``client:<owner>:dns:<zone-or-name>:write``. ``POST /do/spaces/cdn``.
        """
        body = {"bucket": bucket, "domain": domain, "region": region, "ttl": ttl,
                "dry_run": dry_run}
        return self._t.post("/do/spaces/cdn", body, timeout=timeout)


class Apps(Namespace):
    """`operationsdo.do.apps` — the account's App Platform apps, read through operations.do (no doctl).

    Reads need a key with ``apps`` / ``apps:read`` (or a session); writes ``apps`` / ``apps:write``: the list is the whole DigitalOcean
    account, so a key scoped to one client is refused. Reads come from operations.do's cache of the
    account; ``refresh()`` re-syncs it in the background.
    """

    def list(self) -> dict:
        """``{"apps": [...], "projects": [...]}``. ``GET /do/apps``."""
        return self._t.get("/do/apps")

    def get(self, app_id: str) -> dict:
        """One app with its components, databases, droplets and spaces. ``GET /do/apps/<id>``."""
        return self._t.get(f"/do/apps/{seg(app_id)}")

    def spec(self, app_id: str) -> dict:
        """The app spec as last synced. ``GET /do/apps/<id>/spec``."""
        return self._t.get(f"/do/apps/{seg(app_id)}/spec")

    def refresh(self) -> dict | None:
        """Re-sync the account's DigitalOcean resources (202, runs in the background). ``POST /do/refresh``."""
        return self._t.post("/do/refresh")

    # ---- write (a key with ``apps`` / ``apps:write``) --------------------------------------

    def update_spec(self, app_id: str, spec: dict) -> dict:
        """Replace the app's spec (e.g. without a domain, to release it). ``PUT /do/apps/<id>/spec``."""
        return self._t.put(f"/do/apps/{seg(app_id)}/spec", {"spec": spec})

    def delete(self, app_id: str) -> dict | None:
        """Delete the app on DigitalOcean. IRREVERSIBLE. ``DELETE /do/apps/<id>``."""
        return self._t.delete(f"/do/apps/{seg(app_id)}")


class Backups(Namespace):
    """`operationsdo.do.backups` — scheduled database backups to your own storage (Spaces, S3, …).

    Reads need a key with ``backups`` / ``backups:read`` (or a session); writes ``backups`` /
    ``backups:write``. Account-wide: a key scoped to one client is refused. Secrets you send
    (``access_key_id``, ``secret_access_key``) are stored encrypted and never returned.
    """

    def providers(self) -> list:
        """What each kind of destination needs. ``GET /do/backups/providers``."""
        return self._t.get("/do/backups/providers")

    def destinations(self) -> list:
        """Storage endpoints, secrets left out. ``GET /do/backups/storage-endpoints``."""
        return self._t.get("/do/backups/storage-endpoints")

    def add_destination(self, body: dict) -> dict:
        """``name``, ``provider`` (``spaces``…), ``endpoint_url``, ``bucket_name``, ``region``,
        ``prefix``, ``access_key_id``, ``secret_access_key``. Answers ``{id}``.
        ``POST /do/backups/storage-endpoints``."""
        return self._t.post("/do/backups/storage-endpoints", body)

    def test_destination(self, endpoint_id: str) -> dict:
        """Write and delete a probe object. ``POST /do/backups/storage-endpoints/<id>/test``."""
        return self._t.post(f"/do/backups/storage-endpoints/{seg(endpoint_id)}/test")

    def delete_destination(self, endpoint_id: str) -> dict | None:
        return self._t.delete(f"/do/backups/storage-endpoints/{seg(endpoint_id)}")

    def jobs(self) -> list:
        """``GET /do/backups/jobs``."""
        return self._t.get("/do/backups/jobs")

    def create_job(self, body: dict) -> dict:
        """``database_id`` (the cluster's DigitalOcean id or ours), ``database_name``,
        ``storage_endpoint_ids`` (first = primary, rest = mirrors), ``schedule_interval``
        (5m 15m 30m 1h 6h 12h 24h), ``retention_daily|weekly|monthly``, ``keep_last``,
        ``encryption_enabled``. Answers ``{id, destinations}``. ``POST /do/backups/jobs``."""
        return self._t.post("/do/backups/jobs", body)

    def update_job(self, job_id: str, body: dict) -> dict:
        return self._t.put(f"/do/backups/jobs/{seg(job_id)}", body)

    def delete_job(self, job_id: str) -> dict | None:
        return self._t.delete(f"/do/backups/jobs/{seg(job_id)}")

    def run(self, job_id: str) -> dict:
        """Queue one backup now. ``POST /do/backups/jobs/<id>/run``."""
        return self._t.post(f"/do/backups/jobs/{seg(job_id)}/run")

    def history(self, *, job_id: str | None = None, status: str | None = None, limit: int = 50) -> list:
        """Past runs, newest first. ``GET /do/backups/history``."""
        params = {k: v for k, v in {"job_id": job_id, "status": status, "limit": limit}.items() if v}
        return self._t.get("/do/backups/history", params=params)
