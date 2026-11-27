"""What can go wrong, as types rather than as strings.

Typed because callers act differently on each: a 401 is a misconfiguration and should stop the
process, a 502 from the provider is usually worth retrying, and a timeout on a long action means
"still running", NOT "failed" — treating it as failure is how a caller ends up creating a second
machine while the first is still booting.
"""

from __future__ import annotations


class OperationsError(Exception):
    """Base for everything this package raises."""

    def __init__(self, message: str, *, status_code: int | None = None, payload: dict | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.payload = payload or {}


class OperationsAuthError(OperationsError):
    """401/403 — the API key is wrong, inactive, expired, or lacks the scope.

    Not retryable. A retry loop on this hammers the API and never succeeds.
    """


class OperationsNotFound(OperationsError):
    """404 — no such machine, key or action."""


class OperationsProviderError(OperationsError):
    """502 — operations.do reached the cloud provider and the provider refused or failed.

    The distinction from `OperationsError` matters: this one is usually transient (rate limit,
    provider incident) and is the one case where retrying is the right move.
    """


class OperationsTimeout(OperationsError):
    """A wait_* helper gave up.

    IMPORTANT: this does not mean the operation failed. Provider actions are asynchronous, so a
    timeout means "not finished yet, and I stopped watching". A caller that treats it as failure and
    creates a replacement machine will be paying for two.
    """
