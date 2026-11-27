"""`ops.dns` — what each call sends. No network: the server's grant checks are tested in operations.do."""

from __future__ import annotations

import pytest

from operationsdo_sdk import OperationsClient, OperationsError
from operationsdo_sdk.dns import Dns
from operationsdo_sdk.http import Transport

from test_sdk import FakeResponse, FakeSession


def ok(data, status=200):
    return FakeResponse(status, {"error": False, "data": data})


def dns(responses, client_id="example-app"):
    session = FakeSession(responses)
    ops = OperationsClient("https://ops.example", "key-123", client_id=client_id)
    ops.dns = Dns(Transport("https://ops.example", "key-123", retries=1, session=session), client_id)
    return ops, session


REC = {"id": 7, "zone": "example.com", "type": "A", "name": "api", "fqdn": "api.example.com",
       "data": "1.1.1.1", "ttl": 300, "writable": True}


def test_zones_default_to_the_sdk_client():
    ops, s = dns([ok({"client": "example-app", "zones": [{"zone": "example.com"}]})])
    assert ops.dns.zones() == [{"zone": "example.com"}]
    assert s.calls[0]["url"] == "https://ops.example/api/v1/sdk/dns/clients/example-app/zones"


def test_records_passes_only_given_filters():
    ops, s = dns([ok({"records": [REC]})])
    assert ops.dns.records(type="A") == [REC]
    assert s.calls[0]["params"] == {"type": "A"}


def test_no_client_is_a_clear_error():
    ops, _ = dns([], client_id=None)
    with pytest.raises(OperationsError, match="OPERATIONS_CLIENT_ID"):
        ops.dns.zones()


def test_upsert_creates_when_absent():
    ops, s = dns([ok({"records": []}), ok(REC, 201)])
    assert ops.dns.upsert("A", "api", "1.1.1.1")["id"] == 7
    assert s.calls[1]["method"] == "POST"
    assert s.calls[1]["json"] == {"type": "A", "name": "api", "data": "1.1.1.1", "ttl": 300}


def test_upsert_is_a_noop_when_it_matches():
    ops, s = dns([ok({"records": [REC]})])
    assert ops.dns.upsert("A", "api", "1.1.1.1") == REC
    assert len(s.calls) == 1


def test_upsert_updates_when_data_differs():
    ops, s = dns([ok({"records": [REC]}), ok({**REC, "data": "2.2.2.2"})])
    ops.dns.upsert("A", "api", "2.2.2.2")
    assert s.calls[1]["method"] == "PUT"
    assert s.calls[1]["url"].endswith("/sdk/dns/clients/example-app/records/7")


def test_upsert_refuses_to_guess_between_several():
    ops, _ = dns([ok({"records": [REC, {**REC, "id": 8}]})])
    with pytest.raises(OperationsError, match="upsert changes one"):
        ops.dns.upsert("A", "api", "3.3.3.3")


def test_delete_sends_the_zone_as_a_query_param():
    ops, s = dns([ok({"deleted": 7})])
    ops.dns.delete(7, domain="example.com")
    assert s.calls[0]["method"] == "DELETE" and s.calls[0]["params"] == {"domain": "example.com"}
