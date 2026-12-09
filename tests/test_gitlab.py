"""`ops.gitlab` — what each call sends, and that the client defaults to the SDK's own client id.

Same fake transport as test_sdk.py: no network. The server's behaviour is tested in operations.do;
these pin the SDK's half of the contract — URLs, bodies, query params, envelope unwrapping.
"""

from __future__ import annotations

import pytest

from operationsdo_sdk import OperationsClient, OperationsError, OperationsTimeout
from operationsdo_sdk.gitlab import Gitlab
from operationsdo_sdk.http import Transport

from test_sdk import FakeResponse, FakeSession


def ok(data, status=200):
    return FakeResponse(status, {"error": False, "data": data})


def gl(responses, client_id="example-app"):
    session = FakeSession(responses)
    ops = OperationsClient("https://ops.example", "key-123", client_id=client_id)
    transport = Transport("https://ops.example", "key-123", retries=1, session=session)
    ops.gitlab = Gitlab(transport, client_id)
    return ops, session


def test_client_scoped_calls_default_to_the_sdk_client_id():
    ops, s = gl([ok({"variables": [{"key": "A"}]})])
    assert ops.gitlab.variables.list() == [{"key": "A"}]
    assert s.calls[0]["url"] == "https://ops.example/api/v1/gitlab/clients/example-app/variables"


def test_an_explicit_client_wins_and_is_url_encoded():
    ops, s = gl([ok({"pipelines": []})])
    ops.gitlab.pipelines.list(client="a b", ref="main", status="failed")
    assert s.calls[0]["url"].endswith("/gitlab/clients/a%20b/pipelines")
    assert s.calls[0]["params"] == {"per_page": 20, "ref": "main", "status": "failed"}


def test_no_client_anywhere_is_a_clear_error():
    ops, _ = gl([], client_id=None)
    with pytest.raises(OperationsError, match="OPERATIONS_CLIENT_ID"):
        ops.gitlab.pipelines.list()


def test_connectors_create_and_never_need_a_client():
    ops, s = gl([ok({"id": "c1", "name": "personal"}, 201)], client_id=None)
    assert ops.gitlab.connectors.create("personal", "glpat-x")["id"] == "c1"
    assert s.calls[0]["method"] == "POST"
    assert s.calls[0]["url"].endswith("/api/v1/gitlab/connectors")
    assert s.calls[0]["json"] == {"name": "personal", "token": "glpat-x"}


def test_bind_sends_connector_and_project():
    ops, s = gl([ok({"bound": True})])
    ops.gitlab.bindings.bind("personal", "example-group/x", default_ref="main")
    assert s.calls[0]["method"] == "PUT"
    assert s.calls[0]["url"].endswith("/gitlab/clients/example-app")
    assert s.calls[0]["json"] == {"connector": "personal", "project": "example-group/x",
                                  "default_ref": "main"}


def test_variable_set_is_an_upsert_and_get_passes_the_scope():
    ops, s = gl([ok({"action": "created"}), ok({"key": "K", "value": "v"})])
    assert ops.gitlab.variables.set("K", "v", masked=True)["action"] == "created"
    assert s.calls[0]["json"] == {"upsert": True, "value": "v", "masked": True}
    ops.gitlab.variables.get("K", scope="production")
    assert s.calls[1]["params"] == {"environment_scope": "production"}


def test_bulk_set_accepts_a_dict():
    ops, s = gl([ok({"created": 2, "updated": 0})])
    ops.gitlab.variables.bulk_set({"A": "1", "B": 2})
    assert s.calls[0]["url"].endswith("/variables/bulk")
    assert s.calls[0]["json"] == {"variables": [{"key": "A", "value": "1"},
                                                {"key": "B", "value": "2"}]}


def test_trigger_sends_ref_and_variables():
    ops, s = gl([ok({"id": 9, "status": "created"}, 201)])
    ops.gitlab.pipelines.trigger(ref="main", variables={"DEPLOY": "1"})
    assert s.calls[0]["json"] == {"ref": "main", "variables": {"DEPLOY": "1"}}


def test_wait_polls_until_the_pipeline_finishes(monkeypatch):
    monkeypatch.setattr("operationsdo_sdk.gitlab.time.sleep", lambda _s: None)
    ops, s = gl([ok({"id": 9, "status": "running"}), ok({"id": 9, "status": "success",
                                                          "jobs": []})])
    assert ops.gitlab.pipelines.wait(9, interval=0)["status"] == "success"
    assert len(s.calls) == 2


def test_wait_times_out_as_not_finished(monkeypatch):
    monkeypatch.setattr("operationsdo_sdk.gitlab.time.sleep", lambda _s: None)
    ops, _ = gl([ok({"id": 9, "status": "running"})])
    with pytest.raises(OperationsTimeout):
        ops.gitlab.pipelines.wait(9, timeout=0, interval=0)


def test_merge_request_close_is_a_state_event():
    ops, s = gl([ok({"state": "closed"})])
    ops.gitlab.merge_requests.close(3)
    assert s.calls[0]["url"].endswith("/merge-requests/3")
    assert s.calls[0]["json"] == {"state_event": "close"}


def test_branch_delete_keeps_slashes_in_the_name():
    ops, s = gl([ok({"deleted": True})])
    ops.gitlab.branches.delete("feat/x")
    assert s.calls[0]["url"].endswith("/branches/feat/x")


def test_deploy_token_mint_list_revoke():
    ops, s = gl([ok({"username": "gitlab+deploy-token-1", "token": "gldt-x"}, 201), ok([]),
                 ok({"revoked": True})])
    cred = ops.gitlab.deploy_tokens.mint("harvest", ["read_repository"], days=1,
                                         client="acscrapers")
    assert cred["token"] == "gldt-x"
    assert s.calls[0]["url"].endswith("/gitlab/clients/acscrapers/deploy-tokens")
    assert s.calls[0]["json"] == {"purpose": "harvest", "scopes": ["read_repository"],
                                  "expires_in_days": 1}
    ops.gitlab.deploy_tokens.list()
    ops.gitlab.deploy_tokens.revoke(7)
    assert s.calls[2]["method"] == "DELETE" and s.calls[2]["url"].endswith("/deploy-tokens/7")


def test_runners_attach_posts_the_machine_and_group():
    ops, s = gl([ok({"attached": True, "name": "box-groupb"}, 201)])
    out = ops.gitlab.runners.attach("m-1", group="groupb", client="shop")
    assert out["attached"] is True
    assert s.calls[0]["method"] == "POST"
    assert s.calls[0]["url"].endswith("/gitlab/clients/shop/runners/attach")
    assert s.calls[0]["json"] == {"machine_id": "m-1", "scope": "group", "group": "groupb"}


def test_pipeline_timeline_gets_the_timeline_route():
    ops, s = gl([ok({"pipeline": {"id": 9}, "jobs": [{"id": 1, "runner": None}]})])
    out = ops.gitlab.pipelines.timeline(9, client="shop")
    assert out["jobs"][0]["id"] == 1
    assert s.calls[0]["method"] == "GET"
    assert s.calls[0]["url"].endswith("/gitlab/clients/shop/pipelines/9/timeline")


def test_runner_jobs_sends_the_window_and_only_what_was_given():
    ops, s = gl([ok([{"id": 1, "own": False}]), ok([])])
    assert ops.gitlab.runners.jobs(501, since="2h", until="2026-12-09T12:00:00Z", status="success")[0]["id"] == 1
    assert s.calls[0]["url"].endswith("/gitlab/clients/example-app/runners/501/jobs")
    assert s.calls[0]["params"] == {"since": "2h", "until": "2026-12-09T12:00:00Z", "status": "success"}
    ops.gitlab.runners.jobs(501, limit=10)
    assert s.calls[1]["params"] == {"limit": 10}


def test_runner_activity_sends_since_until_and_pipeline():
    ops, s = gl([ok({"runners": [], "summary": {"runners": []}}), ok({"runners": []})])
    assert ops.gitlab.runners.activity(since="2h", pipeline="42", client="shop")["runners"] == []
    assert s.calls[0]["url"].endswith("/gitlab/clients/shop/runners/activity")
    assert s.calls[0]["params"] == {"since": "2h", "pipeline": 42}
    ops.gitlab.runners.activity()
    assert not s.calls[1]["params"]


def test_runner_machine_rename_patches_the_name_and_droplet_only_when_asked():
    ops, s = gl([ok({"name": "box3"}), ok({"name": "box3"})])
    assert ops.gitlab.runner_machines.rename("m-1", "box3", client="shop")["name"] == "box3"
    assert s.calls[0]["method"] == "PATCH"
    assert s.calls[0]["url"].endswith("/gitlab/clients/shop/runner-machines/m-1")
    assert s.calls[0]["json"] == {"name": "box3"}
    ops.gitlab.runner_machines.rename("m-1", "box3", droplet=True)
    assert s.calls[1]["json"] == {"name": "box3", "droplet": True}
