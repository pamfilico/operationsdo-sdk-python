"""The base every namespace hangs off: one transport, and the client it addresses by default.

Namespaces mirror operations.do's backend domains (`app/domains/<domain>/subdomains/<family>`) and
call each family's DOMAIN TWIN URL (`/api/v1/<domain>/<family>/...`), so `operationsdo.do.spaces`
and the server's `do/spaces` family are the same thing by name.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from operationsdo_sdk.errors import OperationsError


def seg(value: Any) -> str:
    """One URL path segment, encoded (a slug, an id, a project path)."""
    return quote(str(value), safe="")


class Namespace:
    def __init__(self, transport, default_client: str | None = None):
        self._t = transport
        self._default_client = default_client

    def _client(self, client: str | None) -> str:
        ref = client or self._default_client
        if not ref:
            raise OperationsError(
                "no client given and the OperationsdoApiClient has no client_id — pass client= or "
                "set OPERATIONS_CLIENT_ID"
            )
        return seg(ref)


class Group:
    """A domain that only groups families (`operationsdo.sdk`, `operationsdo.do`)."""

    def __init__(self, **families):
        for name, family in families.items():
            setattr(self, name, family)

    def __repr__(self) -> str:
        names = ", ".join(k for k in vars(self) if not k.startswith("_"))
        return f"<{type(self).__name__}: {names}>"
