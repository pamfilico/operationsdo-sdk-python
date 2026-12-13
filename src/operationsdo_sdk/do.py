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


class Databases(Namespace):
    """`operationsdo.do.databases` — managed database clusters, through operations.do (no DigitalOcean token here).

    Every method takes the cluster's DigitalOcean id (``list()`` gives it). Reads need a key with
    ``databases:read``, changes ``databases:write``, a password ``databases:secrets`` (``*`` holds all).

    Changes to the CLUSTER (DigitalOcean's alert rules, resize, pools, settings, users, password
    rotation) take ``confirm_name``: the cluster's exact name, else operations.do answers 400 "Type the
    cluster's name to confirm." — the shared production cluster too. Changes to operations.do's own rules
    and the watch change nothing on the cluster and take no name.

    Passwords never come back from a read: ``users()`` and ``connection_info()`` carry none. One user's
    password is ``reveal_password()``, which operations.do records (who, cluster, user, via, when).
    """

    def _base(self, cluster_id: str) -> str:
        return f"/do/databases/{seg(cluster_id)}"

    # ---- clusters (existing routes) ----------------------------------------------------------

    def list(self) -> list:
        """The account's synced clusters: ``[{id, name, engine, version, region, num_nodes, status,
        project_name, created_at, cost}]``. ``GET /do/databases``."""
        return self._t.get("/do/databases")

    def connection_info(self, cluster_id: str) -> dict:
        """Host, port, engine, users (no passwords) and the databases inside the cluster.
        ``GET /do/databases/<id>/connection-info``."""
        return self._t.get(f"{self._base(cluster_id)}/connection-info")

    def create_db(self, cluster_id: str, name: str) -> dict:
        """Create a database inside the cluster (free; it uses connections, not money). Answers
        ``{db}``. ``POST /do/databases/<id>/dbs``."""
        return self._t.post(f"{self._base(cluster_id)}/dbs", {"name": name})

    def delete_db(self, cluster_id: str, name: str) -> dict | None:
        """IRREVERSIBLE. ``defaultdb`` is refused. ``DELETE /do/databases/<id>/dbs/<name>``."""
        return self._t.delete(f"{self._base(cluster_id)}/dbs/{seg(name)}")

    # ---- reading -----------------------------------------------------------------------------

    def health(self, cluster_id: str, range: str = "24h") -> dict:
        """Status, size, maintenance, cpu / memory / disk / load_15 (``now``, ``series``, ``level``),
        connections now vs the limit, how many problems are firing, and the watch.
        ``range``: ``1h``, ``24h`` or ``7d``. ``GET …/health``."""
        return self._t.get(f"{self._base(cluster_id)}/health", params={"range": range})

    def events(self, cluster_id: str) -> dict:
        """DigitalOcean's event log for the cluster, newest first: ``{events}``. ``GET …/events``."""
        return self._t.get(f"{self._base(cluster_id)}/events")

    def alerts(self, cluster_id: str) -> dict:
        """``{watch, rules, do_rules, do_rules_error, problems, recommended_missing}``: operations.do's
        rules, DigitalOcean's rules for this cluster, and the problems (open first). ``GET …/alerts``."""
        return self._t.get(f"{self._base(cluster_id)}/alerts")

    def plans(self, cluster_id: str) -> dict:
        """``{current, plans, node_options}``: the sizes this cluster can move to, with prices.
        ``GET …/plans``."""
        return self._t.get(f"{self._base(cluster_id)}/plans")

    def pools(self, cluster_id: str) -> dict:
        """``{limit, reserved, left, pools}``; each pool's ``uri`` has a ``{PASSWORD}`` placeholder and
        ``used_by`` lists the clients whose rc points at it. ``GET …/pools``."""
        return self._t.get(f"{self._base(cluster_id)}/pools")

    def settings(self, cluster_id: str) -> dict:
        """Maintenance window, trusted sources, storage autoscale, the engine settings DigitalOcean
        lets you change, version, tags, project. ``GET …/settings``."""
        return self._t.get(f"{self._base(cluster_id)}/settings")

    def users(self, cluster_id: str) -> dict:
        """``{users: [{name, role, used_by}]}`` — never a password. ``GET …/users``."""
        return self._t.get(f"{self._base(cluster_id)}/users")

    # ---- operations.do's own rules and the watch (no confirm_name) --------------------------

    def create_rule(self, cluster_id: str, *, metric: str, compare: str, value: float,
                    window_minutes: int, enabled: bool | None = None) -> dict:
        """One of operations.do's rules. ``metric``: cpu, memory, disk, load_15, connections;
        ``compare``: above, below; ``window_minutes``: 10, 20, 30, 60. ``POST …/alerts/rules``."""
        body = {"metric": metric, "compare": compare, "value": value,
                "window_minutes": window_minutes}
        if enabled is not None:
            body["enabled"] = enabled
        return self._t.post(f"{self._base(cluster_id)}/alerts/rules", body)

    def update_rule(self, cluster_id: str, rule_id: str, **fields) -> dict:
        """Change any of ``metric``, ``compare``, ``value``, ``window_minutes``, ``enabled``
        (``enabled=False`` switches it off). ``PUT …/alerts/rules/<id>``."""
        return self._t.put(f"{self._base(cluster_id)}/alerts/rules/{seg(rule_id)}", fields)

    def delete_rule(self, cluster_id: str, rule_id: str) -> dict | None:
        return self._t.delete(f"{self._base(cluster_id)}/alerts/rules/{seg(rule_id)}")

    def restore_recommended_rules(self, cluster_id: str) -> dict:
        """Put back the recommended rules that are missing (four; three on Redis/Valkey):
        ``{rules}``. ``POST …/alerts/rules/recommended``."""
        return self._t.post(f"{self._base(cluster_id)}/alerts/rules/recommended")

    def update_watch(self, cluster_id: str, **settings) -> dict:
        """Any of ``enabled``, ``every_minutes`` (5, 10, 15, 30, 60), ``notify_email`` (off by
        default), ``email_to``. ``PUT …/watch``."""
        return self._t.put(f"{self._base(cluster_id)}/watch", settings)

    def check_now(self, cluster_id: str) -> dict:
        """Run the check now: ``{checked_at, opened, closed, firing}``. ``POST …/watch/check``."""
        return self._t.post(f"{self._base(cluster_id)}/watch/check", timeout=120)

    # ---- DigitalOcean's alert rules (change the cluster: confirm_name) -----------------------

    def create_do_rule(self, cluster_id: str, *, metric: str, compare: str, value: float,
                       window: str, emails: list[str], confirm_name: str,
                       enabled: bool | None = None) -> dict:
        """A DigitalOcean alert policy on this cluster (the ones that send DigitalOcean's emails).
        ``metric``: cpu, memory, disk, load_15; ``window``: 5m, 10m, 30m, 1h.
        ``POST …/alerts/do-rules``."""
        body = {"metric": metric, "compare": compare, "value": value, "window": window,
                "emails": list(emails), "confirm_name": confirm_name}
        if enabled is not None:
            body["enabled"] = enabled
        return self._t.post(f"{self._base(cluster_id)}/alerts/do-rules", body)

    def update_do_rule(self, cluster_id: str, uuid: str, *, metric: str, compare: str,
                       value: float, window: str, emails: list[str], enabled: bool,
                       confirm_name: str) -> dict:
        """Replace a DigitalOcean rule — every field, as DigitalOcean replaces it whole.
        ``PUT …/alerts/do-rules/<uuid>``."""
        body = {"metric": metric, "compare": compare, "value": value, "window": window,
                "emails": list(emails), "enabled": enabled, "confirm_name": confirm_name}
        return self._t.put(f"{self._base(cluster_id)}/alerts/do-rules/{seg(uuid)}", body)

    def delete_do_rule(self, cluster_id: str, uuid: str, *, confirm_name: str) -> dict | None:
        """``DELETE …/alerts/do-rules/<uuid>?confirm_name=…``."""
        return self._t.delete(f"{self._base(cluster_id)}/alerts/do-rules/{seg(uuid)}",
                              params={"confirm_name": confirm_name})

    # ---- size and pools (change the cluster: confirm_name) -----------------------------------

    def resize(self, cluster_id: str, *, size: str, num_nodes: int, confirm_name: str) -> dict:
        """Start a resize (a few seconds of write interruption): ``{status, from, to}``.
        400 already that size, 409 already resizing. ``POST …/resize``."""
        return self._t.post(f"{self._base(cluster_id)}/resize",
                            {"size": size, "num_nodes": num_nodes, "confirm_name": confirm_name})

    def create_pool(self, cluster_id: str, *, name: str, db: str, user: str, size: int,
                    mode: str = "transaction", confirm_name: str) -> dict:
        """A connection pool: ``{pool, uri_shown_once}`` — the second carries the password, once.
        ``POST …/pools``."""
        body = {"name": name, "db": db, "user": user, "size": size, "mode": mode,
                "confirm_name": confirm_name}
        return self._t.post(f"{self._base(cluster_id)}/pools", body)

    def delete_pool(self, cluster_id: str, name: str, *, confirm_name: str,
                    force: bool = False) -> dict | None:
        """``confirm_name`` is the POOL's name. Without ``force`` a pool some client's rc points at
        is refused with 409 (``OperationsError.payload`` carries ``used_by``).
        ``DELETE …/pools/<name>?confirm_name=…&force=1``."""
        params = {"confirm_name": confirm_name}
        if force:
            params["force"] = "1"
        return self._t.delete(f"{self._base(cluster_id)}/pools/{seg(name)}", params=params)

    # ---- settings (change the cluster: confirm_name) -----------------------------------------

    def update_settings(self, cluster_id: str, *, confirm_name: str, **changes) -> dict:
        """Any of ``maintenance`` ({day, hour}), ``trusted_sources`` ([{type, value}] — the WHOLE
        list, it replaces), ``autoscale``, ``engine_settings``, ``tags``, ``version``.
        Answers ``{changed: [{field, before, after}], settings}``. ``PATCH …/settings``."""
        return self._t.patch(f"{self._base(cluster_id)}/settings",
                             {"confirm_name": confirm_name, **changes})

    # ---- users -------------------------------------------------------------------------------

    def plan_user(self, cluster_id: str, *, name: str, db: str) -> dict:
        """What creating ``name`` for ``db`` will do, run nothing: ``{shape: "0"|"A"|"B", owners,
        owner_role, statements, note}``. Postgres only. ``POST …/users/plan``."""
        return self._t.post(f"{self._base(cluster_id)}/users/plan", {"name": name, "db": db},
                            timeout=120)

    def create_user(self, cluster_id: str, name: str, *, db: str, plan_shape: str,
                    confirm_name: str, via: str | None = None) -> dict:
        """Create a user with the protocol (Postgres): create it, run the statements of the plan
        ``plan_user`` returned, then the four probes. ``plan_shape`` is that plan's shape (409 "The
        owners changed since the plan" when it no longer holds). Answers ``{user, shape,
        statements_run, probes, password_shown_once}``; each probe is ``"pass"``, ``"none"`` or
        ``"fail: <message>"``. ``POST …/users/protocol``."""
        body = {"name": name, "db": db, "plan_shape": plan_shape, "confirm_name": confirm_name}
        if via is not None:
            body["via"] = via
        return self._t.post(f"{self._base(cluster_id)}/users/protocol", body, timeout=120)

    def add_user(self, cluster_id: str, name: str, *, mysql_auth_plugin: str | None = None) -> dict:
        """The plain create, no grants (MySQL, Valkey; or a role you will grant yourself): answers
        ``{user}``. ``POST …/users``."""
        body = {"name": name}
        if mysql_auth_plugin is not None:
            body["mysql_auth_plugin"] = mysql_auth_plugin
        return self._t.post(f"{self._base(cluster_id)}/users", body)

    def delete_user(self, cluster_id: str, name: str) -> dict | None:
        """``doadmin`` is refused. ``DELETE …/users/<name>``."""
        return self._t.delete(f"{self._base(cluster_id)}/users/{seg(name)}")

    def rotate_password(self, cluster_id: str, name: str, *, confirm: str,
                        confirm_name: str, via: str | None = None) -> dict:
        """New password for ``name`` (doadmin too): ``{user, password_shown_once, used_by}`` —
        ``used_by`` are the clients whose rc must be updated. ``confirm`` is the user's name.
        ``POST …/users/<name>/rotate``."""
        body = {"confirm": confirm, "confirm_name": confirm_name}
        if via is not None:
            body["via"] = via
        return self._t.post(f"{self._base(cluster_id)}/users/{seg(name)}/rotate", body)

    def reveal_password(self, cluster_id: str, name: str, *, confirm: str, via: str = "sdk",
                        db: str | None = None) -> dict:
        """One user's password and URI: ``{user, password, uri}``. ``confirm`` is the user's name
        (doadmin: ``"doadmin"``); ``via`` (``sdk``/``cli``/``ui``) is recorded. Needs
        ``databases:secrets``. ``POST …/users/<name>/reveal``."""
        body = {"confirm": confirm, "via": via}
        if db is not None:
            body["db"] = db
        return self._t.post(f"{self._base(cluster_id)}/users/{seg(name)}/reveal", body)
