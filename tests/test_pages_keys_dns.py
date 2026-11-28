"""`gitlab.pages`, `api_keys` and the account-wide `dns` calls — URLs, bodies, proxied answers.

Same fake transport as test_sdk.py: no network.
"""

from __future__ import annotations

import pytest

from operationsdo_sdk import OperationsdoApiClient, OperationsNotFound
from operationsdo_sdk.account import ApiKeys
from operationsdo_sdk.dns import Dns
from operationsdo_sdk.gitlab import Gitlab
from operationsdo_sdk.http import Transport

from test_sdk import FakeResponse, FakeSession

BASE = "https://ops.example/api/v1"
PROXY = f"{BASE}/gitlab/clients/example-app/api/v4/projects/_"


class Empty(FakeResponse):
    """A 204 with no body, as GitLab answers a DELETE."""

    def __init__(self):
        super().__init__(204, None, text="")
        self.content = b""


def make(responses):
    session = FakeSession(responses)
    transport = Transport("https://ops.example", "key-123", retries=1, session=session)
    ops = OperationsdoApiClient("https://ops.example", "key-123", client_id="example-app")
    ops.gitlab = Gitlab(transport, "example-app")
    ops.api_keys = ApiKeys(transport)
    ops.dns = Dns(transport, "example-app")
    return ops, session


# ── gitlab.pages: GitLab's own JSON through the proxy ─────────────────────────

def test_domains_list_is_gitlabs_bare_list():
    ops, s = make([FakeResponse(200, [{"domain": "storybook.example.com", "verified": False}])])
    assert ops.gitlab.pages.domains() == [{"domain": "storybook.example.com", "verified": False}]
    assert s.calls[0]["url"] == f"{PROXY}/pages/domains"


def test_verify_domain_puts_to_verify():
    ops, s = make([FakeResponse(200, {"domain": "storybook.example.com", "verified": True})])
    assert ops.gitlab.pages.verify_domain("storybook.example.com")["verified"] is True
    assert (s.calls[0]["method"], s.calls[0]["url"]) == ("PUT", f"{PROXY}/pages/domains/storybook.example.com/verify")


def test_add_domain_asks_for_auto_ssl():
    ops, s = make([FakeResponse(201, {"domain": "a.example.com", "verification_code": "abc"})])
    ops.gitlab.pages.add_domain("a.example.com")
    assert s.calls[0]["json"] == {"domain": "a.example.com", "auto_ssl_enabled": True}


def test_remove_domain_accepts_an_empty_204():
    ops, s = make([Empty()])
    assert ops.gitlab.pages.remove_domain("a.example.com") is None
    assert s.calls[0]["method"] == "DELETE"


def test_a_missing_site_is_not_found():
    ops, _ = make([FakeResponse(404, {"message": "404 Not Found"})])
    with pytest.raises(OperationsNotFound):
        ops.gitlab.pages.site()


def test_set_access_and_the_api_escape_hatch():
    ops, s = make([FakeResponse(200, {"pages_access_level": "private"}),
                   FakeResponse(200, [{"id": 1, "name": "pages"}])])
    ops.gitlab.pages.set_access("private")
    ops.gitlab.pages.api("GET", "jobs", params={"per_page": 100})
    assert (s.calls[0]["method"], s.calls[0]["url"], s.calls[0]["json"]) == (
        "PUT", PROXY, {"pages_access_level": "private"})
    assert (s.calls[1]["url"], s.calls[1]["params"]) == (f"{PROXY}/jobs", {"per_page": 100})


# ── api_keys ──────────────────────────────────────────────────────────────────

def test_update_scopes_patches_the_key_by_name():
    ops, s = make([FakeResponse(200, {"error": False, "data": {"name": "ci:app", "scopes": ["x"]}})])
    ops.api_keys.update_scopes("ci:app", add=["client:app:dns:app.example:write"])
    assert (s.calls[0]["method"], s.calls[0]["url"]) == ("PATCH", f"{BASE}/sdk/api-keys/ci%3Aapp")
    assert s.calls[0]["json"] == {"add_scopes": ["client:app:dns:app.example:write"], "remove_scopes": []}


def test_update_scopes_local_names_the_owner():
    ops, s = make([FakeResponse(200, {"error": False, "data": {}})])
    ops.api_keys.update_scopes_local("owner@example.com", "ops_1a2b3c4d", remove=["x"])
    assert s.calls[0]["url"] == f"{BASE}/internal/keys/scopes"
    assert s.calls[0]["json"] == {"owner_email": "owner@example.com", "key": "ops_1a2b3c4d",
                                  "add_scopes": [], "remove_scopes": ["x"]}


# ── dns: account-wide routes ──────────────────────────────────────────────────

def test_account_dns_routes():
    ops, s = make([FakeResponse(200, {"error": False, "data": [{"id": 1}]}),
                   FakeResponse(201, {"error": False, "data": {"id": 2}}),
                   FakeResponse(200, {"error": False, "data": {"deleted": 2}})])
    ops.dns.account_records("example.com")
    ops.dns.account_create("example.com", "A", "api", "203.0.113.7", group="app")
    ops.dns.account_delete("example.com", 2)
    assert (s.calls[0]["url"], s.calls[0]["params"]) == (f"{BASE}/sdk/dns/records", {"domain": "example.com"})
    assert s.calls[1]["json"] == {"domain": "example.com", "type": "A", "name": "api",
                                  "data": "203.0.113.7", "ttl": 300, "group": "app"}
    assert (s.calls[2]["method"], s.calls[2]["json"]) == ("DELETE", {"domain": "example.com", "record_id": 2})
