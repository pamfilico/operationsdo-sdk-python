"""`do.spaces` — the per-client bucket calls and the account-level server-side `copy`.

Same fake transport as test_sdk.py: no network.
"""

from __future__ import annotations

import pytest

from operationsdo_sdk import OperationsAuthError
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
