"""`do.databases` — managed database clusters through operations.do. Fake transport: no network."""

from __future__ import annotations

import pytest

from operationsdo_sdk import OperationsAuthError, OperationsClient, OperationsError
from operationsdo_sdk.do import Databases
from operationsdo_sdk.http import Transport

from test_sdk import FakeResponse, FakeSession

BASE = "https://ops.example/api/v1"
C = f"{BASE}/do/databases/c-1"


def make(responses):
    session = FakeSession(responses)
    return Databases(Transport("https://ops.example", "ops_key", retries=1, session=session)), session


def ok(data=None, status=200):
    return FakeResponse(status, {"error": False, "data": data if data is not None else {}})


def sent(session):
    return [(c["method"], c["url"]) for c in session.calls]


def test_the_client_exposes_it_under_do():
    ops = OperationsClient("https://ops.example", "ops_key")
    assert isinstance(ops.do.databases, Databases)


def test_list_and_connection_info_use_the_existing_routes():
    dbs, s = make([ok([{"id": "c-1", "name": "pg1"}]),
                   ok({"connection": {"host": "h", "port": 25060}, "users": [], "databases": []})])
    assert dbs.list() == [{"id": "c-1", "name": "pg1"}]
    assert dbs.connection_info("c-1")["connection"]["host"] == "h"
    assert sent(s) == [("GET", f"{BASE}/do/databases"), ("GET", f"{C}/connection-info")]


def test_dbs_create_and_delete():
    dbs, s = make([ok({"db": {"name": "app"}}, 201), ok()])
    assert dbs.create_db("c-1", "app") == {"db": {"name": "app"}}
    dbs.delete_db("c-1", "app")
    assert sent(s) == [("POST", f"{C}/dbs"), ("DELETE", f"{C}/dbs/app")]
    assert s.calls[0]["json"] == {"name": "app"}


def test_reads_hit_the_contract_paths():
    dbs, s = make([ok({"cluster": {}}), ok({"events": []}), ok({"rules": []}), ok({"plans": []}),
                   ok({"pools": []}), ok({"trusted_sources": []}), ok({"users": []})])
    dbs.health("c-1", "7d")
    dbs.events("c-1")
    dbs.alerts("c-1")
    dbs.plans("c-1")
    dbs.pools("c-1")
    dbs.settings("c-1")
    dbs.users("c-1")
    assert sent(s) == [("GET", f"{C}/{p}") for p in
                       ("health", "events", "alerts", "plans", "pools", "settings", "users")]
    assert s.calls[0]["params"] == {"range": "7d"}


def test_health_defaults_to_24h():
    dbs, s = make([ok({})])
    dbs.health("c-1")
    assert s.calls[0]["params"] == {"range": "24h"}


def test_the_cluster_id_is_one_encoded_segment():
    dbs, s = make([ok({})])
    dbs.health("a/b")
    assert s.calls[0]["url"] == f"{BASE}/do/databases/a%2Fb/health"


def test_our_rules_take_no_confirm_name():
    dbs, s = make([ok({"id": "r1"}, 201), ok({"id": "r1"}), ok(), ok({"rules": []})])
    dbs.create_rule("c-1", metric="cpu", compare="above", value=80, window_minutes=10)
    dbs.update_rule("c-1", "r1", enabled=False)
    dbs.delete_rule("c-1", "r1")
    dbs.restore_recommended_rules("c-1")
    assert sent(s) == [("POST", f"{C}/alerts/rules"), ("PUT", f"{C}/alerts/rules/r1"),
                       ("DELETE", f"{C}/alerts/rules/r1"), ("POST", f"{C}/alerts/rules/recommended")]
    assert s.calls[0]["json"] == {"metric": "cpu", "compare": "above", "value": 80,
                                  "window_minutes": 10}
    assert s.calls[1]["json"] == {"enabled": False}


def test_create_rule_sends_enabled_only_when_given():
    dbs, s = make([ok({}, 201)])
    dbs.create_rule("c-1", metric="disk", compare="above", value=80, window_minutes=30,
                    enabled=False)
    assert s.calls[0]["json"]["enabled"] is False


def test_watch_and_check_now():
    dbs, s = make([ok({"enabled": True}), ok({"firing": 0, "opened": [], "closed": []})])
    dbs.update_watch("c-1", every_minutes=10, notify_email=False)
    assert dbs.check_now("c-1")["firing"] == 0
    assert sent(s) == [("PUT", f"{C}/watch"), ("POST", f"{C}/watch/check")]
    assert s.calls[0]["json"] == {"every_minutes": 10, "notify_email": False}


def test_digitalocean_rules_carry_confirm_name():
    dbs, s = make([ok({"uuid": "u1"}, 201), ok({"uuid": "u1"}), ok()])
    dbs.create_do_rule("c-1", metric="cpu", compare="above", value=80, window="5m",
                       emails=["ops@example.com"], confirm_name="pg1")
    dbs.update_do_rule("c-1", "u1", metric="cpu", compare="above", value=90, window="10m",
                       emails=["ops@example.com"], enabled=False, confirm_name="pg1")
    dbs.delete_do_rule("c-1", "u1", confirm_name="pg1")
    assert sent(s) == [("POST", f"{C}/alerts/do-rules"), ("PUT", f"{C}/alerts/do-rules/u1"),
                       ("DELETE", f"{C}/alerts/do-rules/u1")]
    assert s.calls[0]["json"] == {"metric": "cpu", "compare": "above", "value": 80, "window": "5m",
                                  "emails": ["ops@example.com"], "confirm_name": "pg1"}
    assert s.calls[1]["json"]["enabled"] is False and s.calls[1]["json"]["confirm_name"] == "pg1"
    assert s.calls[2]["params"] == {"confirm_name": "pg1"}


def test_resize_sends_size_nodes_and_the_name():
    dbs, s = make([ok({"status": "resizing", "from": "a x1", "to": "b x1"}, 202)])
    assert dbs.resize("c-1", size="db-s-2vcpu-4gb", num_nodes=1, confirm_name="pg1")["status"] == "resizing"
    assert sent(s) == [("POST", f"{C}/resize")]
    assert s.calls[0]["json"] == {"size": "db-s-2vcpu-4gb", "num_nodes": 1, "confirm_name": "pg1"}


def test_resize_errors_carry_the_message():
    dbs, _ = make([FakeResponse(409, {"error": True, "ui_message": "It is already resizing."})])
    with pytest.raises(OperationsError, match="already resizing") as exc:
        dbs.resize("c-1", size="x", num_nodes=1, confirm_name="pg1")
    assert exc.value.status_code == 409


def test_pools_create_and_delete():
    dbs, s = make([ok({"pool": {"name": "p"}, "uri_shown_once": "postgresql://u:pw@h/p"}, 201),
                   ok(), ok()])
    out = dbs.create_pool("c-1", name="p", db="app", user="u", size=6, confirm_name="pg1")
    assert out["uri_shown_once"].startswith("postgresql://")
    dbs.delete_pool("c-1", "p", confirm_name="p")
    dbs.delete_pool("c-1", "p", confirm_name="p", force=True)
    assert sent(s) == [("POST", f"{C}/pools"), ("DELETE", f"{C}/pools/p"), ("DELETE", f"{C}/pools/p")]
    assert s.calls[0]["json"] == {"name": "p", "db": "app", "user": "u", "size": 6,
                                  "mode": "transaction", "confirm_name": "pg1"}
    assert s.calls[1]["params"] == {"confirm_name": "p"}
    assert s.calls[2]["params"] == {"confirm_name": "p", "force": "1"}


def test_delete_pool_in_use_keeps_used_by_on_the_error():
    dbs, _ = make([FakeResponse(409, {"error": True, "ui_message": "app uses this pool",
                                      "data": {"used_by": [{"client_name": "app"}]}})])
    with pytest.raises(OperationsError) as exc:
        dbs.delete_pool("c-1", "p", confirm_name="p")
    assert exc.value.status_code == 409
    assert exc.value.payload["data"]["used_by"] == [{"client_name": "app"}]


def test_update_settings_is_a_patch_with_the_name():
    dbs, s = make([ok({"changed": [], "settings": {}})])
    dbs.update_settings("c-1", confirm_name="pg1", maintenance={"day": "sunday", "hour": "03:00"})
    assert sent(s) == [("PATCH", f"{C}/settings")]
    assert s.calls[0]["json"] == {"confirm_name": "pg1",
                                  "maintenance": {"day": "sunday", "hour": "03:00"}}


def test_plan_then_create_user_with_the_protocol():
    dbs, s = make([ok({"shape": "A", "statements": ["GRANT"]}),
                   ok({"user": "app_u", "shape": "A", "probes": {}, "password_shown_once": "pw"}, 201)])
    assert dbs.plan_user("c-1", name="app_u", db="app")["shape"] == "A"
    dbs.create_user("c-1", "app_u", db="app", plan_shape="A", confirm_name="pg1", via="cli")
    assert sent(s) == [("POST", f"{C}/users/plan"), ("POST", f"{C}/users/protocol")]
    assert s.calls[0]["json"] == {"name": "app_u", "db": "app"}
    assert s.calls[1]["json"] == {"name": "app_u", "db": "app", "plan_shape": "A",
                                  "confirm_name": "pg1", "via": "cli"}


def test_create_user_leaves_via_out_unless_given():
    dbs, s = make([ok({}, 201)])
    dbs.create_user("c-1", "u", db="app", plan_shape="0", confirm_name="pg1")
    assert "via" not in s.calls[0]["json"]


def test_plain_create_user_and_delete_user():
    dbs, s = make([ok({"user": {"name": "u"}}, 201), ok()])
    dbs.add_user("c-1", "u")
    dbs.delete_user("c-1", "u")
    assert s.calls[0]["json"] == {"name": "u"}
    assert sent(s) == [("POST", f"{C}/users"), ("DELETE", f"{C}/users/u")]


def test_rotate_password():
    dbs, s = make([ok({"user": "doadmin", "password_shown_once": "pw", "used_by": []}),
                   ok({"user": "doadmin", "password_shown_once": "pw", "used_by": []})])
    dbs.rotate_password("c-1", "doadmin", confirm="doadmin", confirm_name="pg1")
    dbs.rotate_password("c-1", "doadmin", confirm="doadmin", confirm_name="pg1", via="cli")
    assert sent(s) == [("POST", f"{C}/users/doadmin/rotate")] * 2
    assert s.calls[0]["json"] == {"confirm": "doadmin", "confirm_name": "pg1"}
    assert s.calls[1]["json"] == {"confirm": "doadmin", "confirm_name": "pg1", "via": "cli"}


def test_reveal_password_says_where_it_was_asked_from():
    dbs, s = make([ok({"user": "u", "password": "pw", "uri": "postgresql://u:pw@h/app"}),
                   ok({"user": "u", "password": "pw", "uri": "x"})])
    dbs.reveal_password("c-1", "u", confirm="u")
    dbs.reveal_password("c-1", "u", confirm="u", via="cli", db="app")
    assert sent(s) == [("POST", f"{C}/users/u/reveal")] * 2
    assert s.calls[0]["json"] == {"confirm": "u", "via": "sdk"}
    assert s.calls[1]["json"] == {"confirm": "u", "via": "cli", "db": "app"}


def test_a_key_without_the_secrets_scope_gets_an_auth_error():
    dbs, _ = make([FakeResponse(403, {"error": True, "ui_message": "Insufficient scope"})])
    with pytest.raises(OperationsAuthError, match="Insufficient scope"):
        dbs.reveal_password("c-1", "doadmin", confirm="doadmin")
