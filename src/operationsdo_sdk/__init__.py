"""operations.do SDK — provision machines without holding a cloud credential.

The point of this package is what an application using it does NOT have: a DigitalOcean token, an
AWS key, or any knowledge of which cloud is underneath. It holds one operations.do API key, scoped to
one client, and asks operations.do for a machine. Which provider answers is operations.do's business.

That is not tidiness. A provider token that can create a machine can usually also read DNS, managed
databases and object-store credentials — so an application holding one turns a single compromised
container into a compromised account. Holding an ops key scoped to `droplets` instead means the worst
case is machines created and destroyed.

    from operationsdo_sdk import OperationsClient

    ops = OperationsdoApiClient.cloud(api_key="...")
    machine = ops.machines.create(name="harvest-1", size="s-1vcpu-1gb", tags=["harvest"])
    ops.machines.wait_until_active(machine["id"])
    ...
    ops.machines.destroy(machine["id"])

Nothing in the public surface names a cloud. When operations.do moves to AWS, this package and every
caller stay as they are.
"""

from operationsdo_sdk.client import CLOUD_URL, LOCAL_URL, OperationsClient, OperationsdoApiClient
from operationsdo_sdk.errors import (
    OperationsAuthError,
    OperationsError,
    OperationsNotFound,
    OperationsProviderError,
    OperationsTimeout,
)
from operationsdo_sdk.client import safe_name
from operationsdo_sdk.dns import Dns
from operationsdo_sdk.gitlab import Gitlab
from operationsdo_sdk.machines import MachineKeys, Machines, Snapshots

__version__ = "0.6.2"

__all__ = [
    "OperationsdoApiClient",
    "OperationsClient",
    "CLOUD_URL",
    "LOCAL_URL",
    "Machines",
    "MachineKeys",
    "Snapshots",
    "Gitlab",
    "Dns",
    "safe_name",
    "OperationsError",
    "OperationsAuthError",
    "OperationsNotFound",
    "OperationsProviderError",
    "OperationsTimeout",
]
