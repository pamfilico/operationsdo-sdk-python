"""`do.backups` — scheduled backups through operations.do. Fake transport: no network."""

from __future__ import annotations

import pytest

from operationsdo_sdk import OperationsAuthError
from operationsdo_sdk.do import Backups
from operationsdo_sdk.http import Transport

from test_sdk import FakeResponse, FakeSession

BASE = "https://ops.example/api/v1"


def make(responses):
    session = FakeSession(responses)
    return Backups(Transport("https://ops.example", "ops_key", retries=1, session=session)), session


def test_destination_job_run_and_history_hit_the_do_backups_urls():
    backups, s = make([
        FakeResponse(201, {"data": {"id": "ep1"}}),
        FakeResponse(201, {"data": {"id": "job1", "destinations": 1}}),
        FakeResponse(200, {"data": {"message": "Backup queued"}}),
        FakeResponse(200, {"data": [{"id": "r1", "status": "success"}]}),
    ])
    assert backups.add_destination({"name": "x", "provider": "spaces"}) == {"id": "ep1"}
    assert backups.create_job({"database_id": "db1", "storage_endpoint_ids": ["ep1"],
                               "schedule_interval": "24h"})["id"] == "job1"
    backups.run("job1")
    assert backups.history(job_id="job1", limit=5) == [{"id": "r1", "status": "success"}]
    assert [(c["method"], c["url"]) for c in s.calls] == [
        ("POST", f"{BASE}/do/backups/storage-endpoints"), ("POST", f"{BASE}/do/backups/jobs"),
        ("POST", f"{BASE}/do/backups/jobs/job1/run"), ("GET", f"{BASE}/do/backups/history")]
    assert s.calls[-1]["params"] == {"job_id": "job1", "limit": 5}


def test_a_client_scoped_key_gets_an_auth_error():
    backups, _ = make([FakeResponse(403, {"error": True, "ui_message": "Insufficient scope"})])
    with pytest.raises(OperationsAuthError, match="Insufficient scope"):
        backups.jobs()
