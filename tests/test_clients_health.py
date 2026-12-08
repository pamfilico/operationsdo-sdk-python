"""`clients.health` — live health through operations.do. Fake transport: no network."""

import pytest

from operationsdo_sdk import OperationsError
from operationsdo_sdk.clients import Health
from operationsdo_sdk.http import Transport
from test_sdk import FakeResponse, FakeSession

BASE = "https://ops.example/api/v1/clients"


def make(*answers, client="shop"):
    session = FakeSession([FakeResponse(200, {"data": a, "error": False}) for a in answers])
    return Health(Transport("https://ops.example", "ops_key", retries=1, session=session), client), session


def sent(session):
    return [(c["method"], c["url"], c["json"], c["params"]) for c in session.calls]


def test_check_latest_and_incidents():
    health, s = make({"level": "up"}, {"level": "down"}, {"incidents": []})
    assert health.check() == {"level": "up"}                      # the SDK's own client
    assert health.latest("my suite")["level"] == "down"
    health.incidents(open=True, limit=5)
    assert [(m, u) for m, u, _, _ in sent(s)] == [("POST", f"{BASE}/shop/live-health"), ("GET", f"{BASE}/my%20suite/live-health"),
                                                  ("GET", f"{BASE}/shop/live-health/incidents")]
    assert s.calls[2]["params"] == {"open": "1", "limit": 5}


def test_watch_reads_without_settings_and_writes_with_them():
    health, s = make({}, {})
    health.watch()
    health.watch(notify_email=False)
    assert [(c["method"], c["json"]) for c in s.calls] == [("GET", None), ("PUT", {"notify_email": False})]


def test_restart_finds_the_machine_by_name_and_sends_the_confirmation():
    health, s = make({"machines": [{"name": "box-1", "ip": "198.51.100.10"}]}, {"machine": "box-1"})
    health.restart(machine="box-1", confirm="box-1")
    assert s.calls[1]["url"] == f"{BASE}/shop/live-health/machines/198.51.100.10/restart"
    assert s.calls[1]["json"] == {"confirm": "box-1"}
    health, s = make({"app": {}, "machine": None})
    with pytest.raises(OperationsError):
        health.restart(machine="box-9", confirm="box-9")
    assert len(s.calls) == 1


def test_cleanup_sets_the_schedule_and_clean_does_it_now():
    health, s = make({"cleanup": {"enabled": True}}, {"cleanup": {}})
    health.cleanup(machine="198.51.100.10", enabled=True, every_hours=24)
    health.clean(machine="198.51.100.10")
    url = f"{BASE}/shop/live-health/machines/198.51.100.10/cleanup"
    assert [(c["method"], c["url"]) for c in s.calls] == [("PUT", url), ("POST", url)]
    assert s.calls[0]["json"] == {"enabled": True, "every_hours": 24}
