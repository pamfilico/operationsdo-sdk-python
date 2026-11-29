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
