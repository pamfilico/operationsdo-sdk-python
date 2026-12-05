"""`do.apps` — App Platform reads through operations.do. Fake transport: no network."""

from __future__ import annotations

import pytest

from operationsdo_sdk import OperationsAuthError
from operationsdo_sdk.do import Apps
from operationsdo_sdk.http import Transport

from test_sdk import FakeResponse, FakeSession

BASE = "https://ops.example/api/v1"
SPEC = {"name": "pamfilico-landingpage", "domains": [{"domain": "pamfili.co"}]}


def make(responses):
    session = FakeSession(responses)
    return Apps(Transport("https://ops.example", "ops_key", retries=1, session=session)), session


def test_list_get_spec_and_refresh_hit_the_domain_twin_urls():
    apps, s = make([
        FakeResponse(200, {"data": {"apps": [{"id": "a1"}], "projects": []}}),
        FakeResponse(200, {"data": {"app": {"id": "a1"}}}),
        FakeResponse(200, SPEC),
        FakeResponse(202, {"message": "Sync started", "data": None}),
    ])
    assert apps.list()["apps"] == [{"id": "a1"}]
    assert apps.get("a1") == {"app": {"id": "a1"}}
    assert apps.spec("a1") == SPEC
    apps.refresh()
    assert [(c["method"], c["url"]) for c in s.calls] == [
        ("GET", f"{BASE}/do/apps"), ("GET", f"{BASE}/do/apps/a1"),
        ("GET", f"{BASE}/do/apps/a1/spec"), ("POST", f"{BASE}/do/refresh")]


def test_a_client_scoped_key_gets_an_auth_error():
    apps, _ = make([FakeResponse(403, {"error": True, "ui_message": "Insufficient scope"})])
    with pytest.raises(OperationsAuthError, match="Insufficient scope"):
        apps.list()


def test_update_spec_and_delete():
    apps, s = make([
        FakeResponse(200, {"data": {"spec": {**SPEC, "domains": []}}}),
        FakeResponse(200, {"data": None, "message": "deleted"}),
    ])
    assert apps.update_spec("a1", {**SPEC, "domains": []}) == {"spec": {**SPEC, "domains": []}}
    apps.delete("a1")
    assert [(c["method"], c["url"]) for c in s.calls] == [
        ("PUT", f"{BASE}/do/apps/a1/spec"), ("DELETE", f"{BASE}/do/apps/a1")]
    assert s.calls[0]["json"] == {"spec": {**SPEC, "domains": []}}
