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

## Releasing

**Push to GitLab only. GitLab pushes to GitHub.** The private GitLab repo is the home of this code; the public
GitHub repo (https://github.com/pamfilico/operationsdo-sdk-python) is a copy that GitLab CI writes. Never push,
tag or commit on GitHub yourself: the next release replaces its files.

A release is a version tag pushed to GitLab:

1. Bump `version` in `pyproject.toml` and add the CHANGELOG entry (same commit).
2. Tag it and check what will become public: `git tag v0.12.0 && scripts/publish-github.sh --dry-run` must say
   `scan clean`. It refuses secrets and internal project names, so keep examples generic (`shop`, `example.com`).
3. Push the branch, then the tag: `git push origin main && git push origin v0.12.0`.
4. The tag's pipeline runs `test`, then `publish:github`: one commit with that release's files and no history,
   tagged the same. If the job is missing, the `GITHUB_DEPLOY_KEY` file variable is not available to the tag.
5. Check that it arrived:
   `git ls-remote --tags https://github.com/pamfilico/operationsdo-sdk-python v0.12.0`.

**SDK before CLI.** The CLI installs this SDK from GitHub by tag. When a CLI release needs a new SDK, wait for
step 5, then raise the tag in the CLI's `pyproject.toml`.
