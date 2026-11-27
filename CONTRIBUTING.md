# Contributing

```bash
make install   # editable install with test dependencies
make test      # the whole suite; no network, no operations.do account needed
```

- Tests use a fake transport (`tests/test_sdk.py`): they pin what each call SENDS — method, URL,
  body, query — and how the response envelope is unwrapped. Add one for every new method.
- Namespaces mirror operations.do's backend domains and call each family's domain URL
  (`/api/v1/<domain>/<family>/…`). See `docs/PLAN-api-parity.md`.
- Errors are typed (`errors.py`); never raise a bare `Exception` or print from library code.
- Public names stay importable until 1.0 — add aliases rather than renaming in place.
- Keep commits small and the CHANGELOG current.
