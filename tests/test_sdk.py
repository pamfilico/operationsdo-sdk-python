"""Unit tests with a fake transport — no network, no operations.do, no cloud.

Every test here is about the SDK's own behaviour: does it read the envelope, does it raise the right
type, does it encode the asynchrony correctly. Anything that needs a real machine is an integration
concern and does not belong in a test suite that must pass on a laptop with no credentials.
"""

from __future__ import annotations

import pytest
import requests

from operationsdo_sdk import (
    OperationsAuthError,
    OperationsClient,
    OperationsError,
    OperationsNotFound,
    OperationsProviderError,
    OperationsTimeout,
    safe_name,
)
from operationsdo_sdk.http import Transport


class FakeResponse:
    def __init__(self, status_code: int, payload, *, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or str(payload)

    def json(self):
        if self._payload is _NOT_JSON:
            raise ValueError("not json")
        return self._payload


_NOT_JSON = object()


class FakeSession:
    """Replays queued responses and records what was asked."""

    def __init__(self, responses):
        self.headers = {}
        self._responses = list(responses)
        self.calls = []

    def request(self, method, url, json=None, params=None, timeout=None):
        self.calls.append({"method": method, "url": url, "json": json, "params": params})
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def client_with(responses) -> tuple[OperationsClient, FakeSession]:
    session = FakeSession(responses)
    ops = OperationsClient("https://ops.example", "key-123")
    ops._transport = Transport("https://ops.example", "key-123", retries=1, session=session)
    from operationsdo_sdk.machines import MachineKeys, Machines, Snapshots
    ops.machines = Machines(ops._transport)
    ops.keys = MachineKeys(ops._transport)
    ops.snapshots = Snapshots(ops._transport)
    return ops, session


# ---- construction ----------------------------------------------------------------------

def test_requires_base_url_and_key():
    with pytest.raises(OperationsError):
        Transport("", "key")
    with pytest.raises(OperationsError):
        Transport("https://ops.example", "")


def test_from_env_names_what_is_missing(monkeypatch):
    monkeypatch.delenv("OPERATIONS_API_URL", raising=False)
    monkeypatch.delenv("OPERATIONS_API_KEY", raising=False)
    with pytest.raises(OperationsError) as excinfo:
        OperationsClient.from_env()
    assert "OPERATIONS_API_URL" in str(excinfo.value)
    assert "OPERATIONS_API_KEY" in str(excinfo.value)


def test_repr_never_leaks_the_key():
    ops = OperationsClient("https://ops.example", "super-secret-key")
    assert "super-secret-key" not in repr(ops)


# ---- the envelope ----------------------------------------------------------------------

def test_unwraps_the_standard_envelope():
    ops, _ = client_with([FakeResponse(200, {"data": {"id": 7}, "error": False})])
    assert ops.machines.get(7) == {"id": 7}


def test_error_true_on_a_200_still_raises():
    """The envelope carries `error: true` on some 200s, so the status code alone is not the check."""
    ops, _ = client_with([FakeResponse(200, {"error": True, "ui_message": "nope", "data": None})])
    with pytest.raises(OperationsError, match="nope"):
        ops.machines.get(1)


def test_non_json_is_a_clear_error():
    ops, _ = client_with([FakeResponse(500, _NOT_JSON, text="<html>502</html>")])
    with pytest.raises(OperationsError, match="non-JSON"):
        ops.machines.get(1)


@pytest.mark.parametrize("status,expected", [
    (401, OperationsAuthError),
    (403, OperationsAuthError),
    (404, OperationsNotFound),
    (502, OperationsProviderError),
])
def test_status_maps_to_a_useful_type(status, expected):
    """Typed because callers act differently: a 401 must stop, a 502 is worth retrying."""
    ops, _ = client_with([FakeResponse(status, {"error": True, "ui_message": "x"})])
    with pytest.raises(expected):
        ops.machines.get(1)


# ---- retries ----------------------------------------------------------------------------

def test_retries_a_502_then_succeeds(monkeypatch):
    monkeypatch.setattr("operationsdo_sdk.http.time.sleep", lambda *_: None)
    session = FakeSession([
        FakeResponse(502, {"error": True, "ui_message": "provider wobble"}),
        FakeResponse(200, {"data": [{"id": 1}], "error": False}),
    ])
    transport = Transport("https://ops.example", "k", retries=3, session=session)
    from operationsdo_sdk.machines import Machines
    assert Machines(transport).list() == [{"id": 1}]
    assert len(session.calls) == 2


def test_does_not_retry_a_400(monkeypatch):
    """A bad request retried is a bad request twice."""
    monkeypatch.setattr("operationsdo_sdk.http.time.sleep", lambda *_: None)
    session = FakeSession([FakeResponse(400, {"error": True, "ui_message": "bad"})])
    transport = Transport("https://ops.example", "k", retries=3, session=session)
    from operationsdo_sdk.machines import Machines
    with pytest.raises(OperationsError):
        Machines(transport).list()
    assert len(session.calls) == 1


def test_connection_failure_retries_then_gives_up(monkeypatch):
    monkeypatch.setattr("operationsdo_sdk.http.time.sleep", lambda *_: None)
    session = FakeSession([requests.ConnectionError("down")] * 3)
    transport = Transport("https://ops.example", "k", retries=3, session=session)
    from operationsdo_sdk.machines import Machines
    with pytest.raises(OperationsError, match="could not reach operations.do"):
        Machines(transport).list()
    assert len(session.calls) == 3


# ---- machines ---------------------------------------------------------------------------

def test_create_sends_the_neutral_body():
    ops, session = client_with([FakeResponse(200, {"data": {"id": 9}, "error": False})])
    ops.machines.create("acc-1", size="s-1vcpu-1gb", tags=["harvest"], key_ids=[5])
    sent = session.calls[0]
    assert sent["url"].endswith("/api/v1/sdk/machines")
    assert sent["json"]["name"] == "acc-1"
    assert sent["json"]["ssh_keys"] == [5]
    assert sent["json"]["tags"] == ["harvest"]
    # Nothing in the request names a cloud provider.
    assert "droplet" not in str(sent["json"]).lower()


def test_exists_is_false_on_404():
    ops, _ = client_with([FakeResponse(404, {"error": True, "ui_message": "gone"})])
    assert ops.machines.exists(3) is False


def test_act_rejects_an_unknown_action():
    ops, _ = client_with([])
    with pytest.raises(ValueError, match="action must be one of"):
        ops.machines.act(1, "self_destruct")


def test_wait_until_active_needs_an_ip_not_just_a_status(monkeypatch):
    """The provider marks a machine active slightly before the address is attached, so waiting on
    status alone hands back a machine with ip=None."""
    monkeypatch.setattr("operationsdo_sdk.machines.time.sleep", lambda *_: None)
    ops, _ = client_with([
        FakeResponse(200, {"data": {"id": 1, "status": "new", "ip": None}, "error": False}),
        FakeResponse(200, {"data": {"id": 1, "status": "active", "ip": None}, "error": False}),
        FakeResponse(200, {"data": {"id": 1, "status": "active", "ip": "1.2.3.4"}, "error": False}),
    ])
    assert ops.machines.wait_until_active(1, interval=0)["ip"] == "1.2.3.4"


def test_wait_until_active_timeout_says_it_is_not_a_failure(monkeypatch):
    monkeypatch.setattr("operationsdo_sdk.machines.time.sleep", lambda *_: None)
    times = iter([0, 1, 999])
    monkeypatch.setattr("operationsdo_sdk.machines.time.monotonic", lambda: next(times))
    ops, _ = client_with([FakeResponse(200, {"data": {"id": 1, "status": "new"}, "error": False})])
    with pytest.raises(OperationsTimeout) as excinfo:
        ops.machines.wait_until_active(1, timeout=1, interval=0)
    assert "still booting" in str(excinfo.value)


def test_wait_for_action_raises_on_errored(monkeypatch):
    monkeypatch.setattr("operationsdo_sdk.machines.time.sleep", lambda *_: None)
    ops, _ = client_with([
        FakeResponse(200, {"data": {"status": "in-progress"}, "error": False}),
        FakeResponse(200, {"data": {"status": "errored"}, "error": False}),
    ])
    with pytest.raises(OperationsTimeout, match="errored"):
        ops.machines.wait_for_action(1, 2, interval=0)


def test_destroy_verified_confirms_absence(monkeypatch):
    monkeypatch.setattr("operationsdo_sdk.machines.time.sleep", lambda *_: None)
    ops, _ = client_with([
        FakeResponse(200, {"data": {"destroyed": True}, "error": False}),      # destroy
        FakeResponse(404, {"error": True, "ui_message": "gone"}),              # read-back
    ])
    assert ops.machines.destroy_verified(9, attempts=2) is True


def test_destroy_verified_returns_false_if_it_is_still_there(monkeypatch):
    """The failure that costs money quietly: a destroy that reports success and leaves it running."""
    monkeypatch.setattr("operationsdo_sdk.machines.time.sleep", lambda *_: None)
    ops, _ = client_with([
        FakeResponse(200, {"data": {"destroyed": True}, "error": False}),
        FakeResponse(200, {"data": {"id": 9, "status": "active"}, "error": False}),
        FakeResponse(200, {"data": {"id": 9, "status": "active"}, "error": False}),
    ])
    assert ops.machines.destroy_verified(9, attempts=1) is False


def test_list_passes_the_tag_through():
    """Tag filtering is how a fleet finds its OWN machines and not the production boxes."""
    ops, session = client_with([FakeResponse(200, {"data": [], "error": False})])
    ops.machines.list(tag="harvest")
    assert session.calls[0]["params"] == {"tag": "harvest"}


# ---- keys -------------------------------------------------------------------------------

def test_find_by_name_returns_none_when_absent():
    ops, _ = client_with([FakeResponse(200, {"data": [{"id": 1, "name": "other"}], "error": False})])
    assert ops.keys.find_by_name("mine") is None


# ---- safe_name --------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected_absent", [
    ("businessportal.gr/gr/software_wide", "_"),
    ("accounting_offices", "_"),
    ("a/b/c", "/"),
])
def test_safe_name_removes_what_the_provider_rejects(raw, expected_absent):
    """An underscore is the trap: it reads as ordinary and the provider answers 422."""
    assert expected_absent not in safe_name(raw)


def test_safe_name_never_returns_empty():
    assert safe_name("///") == "machine"


def test_safe_name_respects_the_length_limit():
    assert len(safe_name("x" * 200)) <= 63


def test_safe_name_has_no_leading_or_trailing_hyphen():
    out = safe_name("--abc--")
    assert not out.startswith("-") and not out.endswith("-")


# ---- snapshots: the recovery path ------------------------------------------------------
#
# These exist because a snapshot is the last way into a machine nobody can log into, and the one
# mistake that makes it worthless is recording no id for it. See `Machines.snapshot`.

def _ok(payload):
    return FakeResponse(200, {"error": False, "data": payload})


def test_snapshot_resolves_the_id_the_action_never_returns(monkeypatch):
    """The provider returns an action id; the snapshot's own id has to be looked up by name."""
    monkeypatch.setattr("operationsdo_sdk.machines.time.sleep", lambda *_: None)
    ops, session = client_with([
        _ok({"action_id": 99, "status": "in-progress"}),        # act
        _ok({"action_id": 99, "status": "completed"}),           # wait_for_action
        _ok([{"id": 248310547, "name": "snap-run-a",      # operations.do's shape: size_gb
              "size_gb": 7.3, "created_at": "2026-10-04T10:00:00Z"}]),
    ])
    out = ops.machines.snapshot(123, "snap-run-a")
    assert out["snapshot_id"] == "248310547"      # a STRING — ids are opaque handles, not maths
    assert out["status"] == "completed"
    assert out["size_gb"] == 7.3
    assert session.calls[0]["json"] == {"type": "snapshot", "name": "snap-run-a"}


def test_snapshot_without_wait_defers_the_id():
    ops, _ = client_with([_ok({"action_id": 7, "status": "in-progress"})])
    out = ops.machines.snapshot(123, "snap-later", wait=False)
    assert out["action_id"] == 7 and out["snapshot_id"] is None


def test_snapshot_reports_none_rather_than_inventing_an_id(monkeypatch):
    """If the image never appears, say so. A fabricated id would be worse than a missing one."""
    monkeypatch.setattr("operationsdo_sdk.machines.time.sleep", lambda *_: None)
    ticks = iter([0, 0, 500])
    monkeypatch.setattr("operationsdo_sdk.machines.time.time", lambda: next(ticks, 9999))
    ops, _ = client_with([
        _ok({"action_id": 5, "status": "completed"}),
        _ok({"action_id": 5, "status": "completed"}),
        _ok([{"id": 1, "name": "someone-elses-snapshot"}]),
    ])
    out = ops.machines.snapshot(123, "snap-missing")
    assert out["snapshot_id"] is None


def test_snapshots_exists_is_false_on_404():
    ops, _ = client_with([FakeResponse(404, {"error": True, "ui_message": "No such snapshot"})])
    assert ops.snapshots.exists("nope") is False


def test_snapshot_delete_targets_the_id():
    ops, session = client_with([_ok({"id": "248310547", "deleted": True})])
    assert ops.snapshots.delete("248310547")["deleted"] is True
    assert session.calls[0]["url"].endswith("/sdk/machine-snapshots/248310547")
    assert session.calls[0]["method"] == "DELETE"


def test_create_from_a_snapshot_is_just_an_image():
    """Recovery has no special endpoint: a snapshot id IS a bootable image."""
    ops, session = client_with([_ok({"id": 606034984, "status": "new"})])
    ops.machines.create("recover-run-a", image="248310547", key_ids=[59825100])
    assert session.calls[0]["json"]["image"] == "248310547"


def test_api_keys_go_in_x_api_key_and_session_tokens_in_saas_token():
    from operationsdo_sdk.http import Transport
    assert Transport("https://x", "ops_abc")._session.headers["X-API-Key"] == "ops_abc"
    t = Transport("https://x", "eyJ.session.token")
    assert t._session.headers["SAAS-TOKEN"] == "eyJ.session.token" and "X-API-Key" not in t._session.headers
    assert Transport("https://x", "k", auth_header="X-Custom")._session.headers["X-Custom"] == "k"


def test_on_response_hook_sees_every_response():
    from operationsdo_sdk.http import Transport
    seen = []
    t = Transport("https://x", "ops_k", retries=1, session=FakeSession([FakeResponse(200, {"error": False, "data": 1})]),
                  on_response=lambda m, p, s, ms: seen.append((m, p, s)))
    assert t.get("/platform/health") == 1
    assert seen == [("GET", "/platform/health", 200)]
