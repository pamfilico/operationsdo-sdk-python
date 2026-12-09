"""The HTTP layer: one session, one key, typed errors, and retries only where they help.

Modelled on the ops CLI's own `OpsApiClient` so the two speak to operations.do identically — but a
LIBRARY cannot do what a CLI does. The CLI raises `click.ClickException` and prints; a library that
imports click to raise an error has made every caller depend on a CLI framework. So this raises the
typed errors in `errors.py` instead, and that is the only real difference.
"""

from __future__ import annotations

import time
from typing import Any

import requests

from operationsdo_sdk.errors import (
    OperationsAuthError,
    OperationsError,
    OperationsNotFound,
    OperationsProviderError,
)

#: Retried statuses. 502 is the provider refusing or wobbling and 429 is a rate limit; both pass.
#: 4xx other than 429 never does — a bad request retried is a bad request twice.
_RETRY_STATUS = frozenset({429, 502, 503, 504})

DEFAULT_TIMEOUT = 60
DEFAULT_RETRIES = 3


class Transport:
    """Talks to `<base_url>/api/v1/...` with an operations.do API key."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: int = DEFAULT_TIMEOUT,
        retries: int = DEFAULT_RETRIES,
        session: requests.Session | None = None,
        auth_header: str | None = None,
        extra_headers: dict | None = None,
        on_response=None,
    ):
        """``auth_header``: where the credential goes. Default: ``X-API-Key`` for an operations.do
        API key (``ops_…``), ``SAAS-TOKEN`` for anything else (a dashboard session token).

        ``on_response(method, path, status, elapsed_ms)``: called after every HTTP response, for
        callers that log or time requests. Exceptions it raises are not swallowed.
        """
        if not base_url:
            raise OperationsError("base_url is required (e.g. https://api.operations.do)")
        if not api_key:
            raise OperationsError("api_key is required — an operations.do key scoped to `droplets`")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = max(1, retries)
        self._session = session or requests.Session()
        header = auth_header or ("X-API-Key" if api_key.startswith("ops_") else "SAAS-TOKEN")
        self._session.headers.update({
            header: api_key,
            "Content-Type": "application/json",
            "User-Agent": "operationsdo-sdk-python",
        })
        if extra_headers:
            self._session.headers.update(extra_headers)
        self._on_response = on_response

    def _url(self, path: str) -> str:
        return f"{self.base_url}/api/v1{path}"

    def request(self, method: str, path: str, *, json_body: dict | None = None,
                params: dict | None = None, timeout: int | None = None) -> Any:
        """One call, with retries on the statuses where a retry can help.

        Returns the envelope's `data`, because every operations.do endpoint answers in the standard
        envelope and making each caller reach through it is a bug waiting to happen.
        """
        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            started = time.perf_counter()
            try:
                response = self._session.request(
                    method, self._url(path), json=json_body, params=params,
                    timeout=timeout or self.timeout,
                )
            except requests.RequestException as exc:
                # A connection-level failure is indistinguishable from a provider wobble from here,
                # so it retries — but it must NOT retry forever on a genuinely unreachable host.
                last_error = OperationsError(f"could not reach operations.do: {exc}")
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 8))
                    continue
                raise last_error from exc

            if self._on_response is not None:
                self._on_response(method, path, response.status_code,
                                  round((time.perf_counter() - started) * 1000, 1))
            if response.status_code in _RETRY_STATUS and attempt < self.retries:
                time.sleep(min(2 ** attempt, 8))
                continue
            return self._handle(response)

        raise last_error or OperationsError("request failed")

    @staticmethod
    def _handle(response: requests.Response) -> Any:
        # The GitLab proxy (`/gitlab/clients/<c>/api/v4/...`) passes GitLab's own answer through:
        # an empty 204 for a DELETE, a bare JSON list for a listing. Neither is an error.
        content = getattr(response, "content", None)
        if content is not None and not content and response.status_code < 400:
            return None
        try:
            body = response.json()
        except ValueError:
            raise OperationsError(
                f"non-JSON response ({response.status_code}): {response.text[:200]}",
                status_code=response.status_code,
            ) from None
        if not isinstance(body, dict):
            body = {"data": body}

        message = body.get("ui_message") or body.get("message") or ""
        status = response.status_code

        if status in (401, 403):
            raise OperationsAuthError(
                message or "operations.do rejected the API key (wrong, inactive, or missing the "
                           "`droplets` scope)",
                status_code=status, payload=body,
            )
        if status == 404:
            raise OperationsNotFound(message or "not found", status_code=status, payload=body)
        if status == 502:
            raise OperationsProviderError(
                message or "the cloud provider refused or failed", status_code=status, payload=body,
            )
        # The envelope carries `error: true` on some 200s, so the status code alone is not the check.
        if status >= 400 or body.get("error"):
            raise OperationsError(
                message or f"request failed ({status})", status_code=status, payload=body,
            )

        return body.get("data", body)

    # Thin verbs, so call sites read as the URL they hit.
    def get(self, path: str, **kw):
        return self.request("GET", path, **kw)

    def post(self, path: str, json_body: dict | None = None, **kw):
        return self.request("POST", path, json_body=json_body or {}, **kw)

    def put(self, path: str, json_body: dict | None = None, **kw):
        return self.request("PUT", path, json_body=json_body or {}, **kw)

    def patch(self, path: str, json_body: dict | None = None, **kw):
        return self.request("PATCH", path, json_body=json_body or {}, **kw)

    def delete(self, path: str, **kw):
        return self.request("DELETE", path, **kw)
