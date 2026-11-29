"""`do.spaces` — the per-client bucket calls and the account-level server-side `copy`.

Same fake transport as test_sdk.py: no network.
"""

from __future__ import annotations

import pytest

from operationsdo_sdk import OperationsAuthError, OperationsError
from operationsdo_sdk.do import Spaces
from operationsdo_sdk.http import Transport

from test_sdk import FakeResponse, FakeSession

BASE = "https://ops.example/api/v1"


class TimedSession(FakeSession):
    def request(self, method, url, json=None, params=None, timeout=None):
        response = super().request(method, url, json=json, params=params, timeout=timeout)
        self.calls[-1]["timeout"] = timeout
        return response


def make(responses):
    session = TimedSession(responses)
    transport = Transport("https://ops.example", "ops_key", retries=1, session=session)
    return Spaces(transport, "example-app"), session


RESULT = {"copied": [{"source": "a/x.webm", "key": "b/x.webm", "size": 3}], "skipped": [],
          "failed": [], "bytes": 3}


def test_copy_posts_the_whole_request_to_the_account_level_route():
    spaces, s = make([FakeResponse(200, {"data": RESULT})])
    assert spaces.copy("src-bucket", "dst-bucket", source_prefix="a/", destination_prefix="b/",
                       acl="public-read") == RESULT
    call = s.calls[0]
    assert call["method"] == "POST" and call["url"] == f"{BASE}/do/spaces/copy"
    assert call["json"] == {
        "source_bucket": "src-bucket", "source_prefix": "a/", "destination_bucket": "dst-bucket",
        "destination_prefix": "b/", "region": "fra1", "acl": "public-read", "overwrite": False,
        "dry_run": False}
    # a long copy is one request: the default 60s would cut it off
    assert call["timeout"] == 900


def test_copy_defaults_are_private_skip_existing_and_real():
    spaces, s = make([FakeResponse(200, {"data": RESULT})])
    spaces.copy("src-bucket", "dst-bucket", dry_run=True, overwrite=True, timeout=30)
    body = s.calls[0]["json"]
    assert body["acl"] == "private" and body["source_prefix"] == "" and body["dry_run"]
    assert body["overwrite"] and s.calls[0]["timeout"] == 30


def test_copy_sends_keys_only_when_given():
    spaces, s = make([FakeResponse(200, {"data": RESULT})] * 2)
    spaces.copy("src-bucket", "dst-bucket", keys=("en/a.webm",))
    spaces.copy("src-bucket", "dst-bucket")
    assert s.calls[0]["json"]["keys"] == ["en/a.webm"]
    assert "keys" not in s.calls[1]["json"]


def test_copy_refusal_is_typed():
    spaces, _ = make([FakeResponse(403, {"error": True, "ui_message": "may not write bucket"})])
    with pytest.raises(OperationsAuthError, match="may not write bucket"):
        spaces.copy("src-bucket", "dst-bucket")


def test_buckets_stays_per_client():
    spaces, s = make([FakeResponse(200, {"data": {"buckets": []}})])
    spaces.buckets()
    assert s.calls[0]["url"] == f"{BASE}/do/spaces/clients/example-app/buckets"


CDN = {"status": "ready", "cdn_url": "https://media.example.com",
       "certificate": {"id": "c1", "state": "verified"}, "endpoint": {"id": "e1"},
       "dns_record": {"id": 7, "type": "CNAME"}}


def test_ensure_cdn_posts_to_the_account_level_route():
    spaces, s = make([FakeResponse(200, {"data": CDN})])
    assert spaces.ensure_cdn("example-app-assets", "media.example.com") == CDN
    call = s.calls[0]
    assert call["method"] == "POST" and call["url"] == f"{BASE}/do/spaces/cdn"
    assert call["json"] == {"bucket": "example-app-assets", "domain": "media.example.com",
                            "region": "fra1", "ttl": 3600, "dry_run": False}
    # the server may wait ~100 s for the certificate: the default 60 s would cut it off
    assert call["timeout"] == 150


def test_ensure_cdn_pending_certificate_is_data_not_an_error():
    pending = {**CDN, "status": "pending_certificate", "endpoint": None}
    spaces, _ = make([FakeResponse(202, {"data": pending})])
    assert spaces.ensure_cdn("b-assets", "media.example.com", ttl=600,
                             dry_run=True)["status"] == "pending_certificate"


def test_ensure_cdn_conflict_raises_with_the_reason():
    spaces, _ = make([FakeResponse(409, {"error": True, "ui_message": "already has A record(s)",
                                         "data": {"status": "conflict"}})])
    with pytest.raises(OperationsError, match="already has A record"):
        spaces.ensure_cdn("b-assets", "media.example.com")


def test_cdn_endpoints_lists_the_account_route():
    spaces, s = make([FakeResponse(200, {"data": {"endpoints": []}})])
    assert spaces.cdn_endpoints() == {"endpoints": []}
    assert s.calls[0]["method"] == "GET" and s.calls[0]["url"] == f"{BASE}/do/spaces/cdn"
