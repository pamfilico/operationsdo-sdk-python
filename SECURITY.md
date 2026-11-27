# Security

Please report vulnerabilities privately, not in a public issue: open a **confidential issue** on the
repository (GitLab: tick "This issue is confidential") with what you found, how to reproduce it,
and the version (`operationsdo_sdk.__version__`).
You will get an answer within a few working days.

This package holds one thing worth protecting — the operations.do API key you give it. It never
logs or prints that key (`repr()` of the client omits it), sends it only to the base URL you
configure, over HTTPS for the hosted service. A key is scoped on the operations.do side; give an
application the narrowest key it needs (e.g. one client's DNS, not the account).
