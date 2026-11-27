"""Deprecated import name — use `operationsdo_sdk`. Kept, unchanged, until 1.0.

`import operations_sdk` and `from operations_sdk.errors import ...` both resolve to the SAME objects
as `operationsdo_sdk`, so `except operations_sdk.OperationsError` still catches what the new package
raises.
"""

import importlib as _importlib
import sys as _sys

from operationsdo_sdk import *  # noqa: F401,F403
from operationsdo_sdk import __all__, __version__  # noqa: F401

for _name in ("client", "dns", "errors", "gitlab", "http", "machines", "namespace"):
    _sys.modules[f"{__name__}.{_name}"] = _importlib.import_module(f"operationsdo_sdk.{_name}")
