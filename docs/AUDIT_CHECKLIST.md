# Audit Checklist

Run this before commit, push, release, or installation updates.

## Secret and local-state scan

```bash
git status --short
git diff -- . ':(exclude)docs/AUDIT_CHECKLIST.md' | grep -iE 'token|secret|password|credential|api[_-]?key' || true
grep -RInE 'FIREFLY_PAT=|Bearer |gh[pousr]_|/home/hermes|firefly-mcp-access-token|\.env|config\.yaml' .   --exclude-dir=.git --exclude='AUDIT_CHECKLIST.md' || true
```

Expected: no actual token values, no installation-specific profile config, no local token paths in portable source except generic examples/docs.

## Write-surface scan

```bash
grep -RInE '@mcp\.tool|def (post|put|delete|patch|request)|ALLOWED_WRITE_PATTERNS' src tests
grep -RInE 'firefly_(post|put|delete|patch|request)|write_endpoint|generic' src tests || true
```

Expected: only named write tools and explicit allow-list entries.

## Quality gates

```bash
FIREFLY_MCP_MOCK=1 firefly-iii-mcp --smoke
python -m pytest -q
python -m compileall -q src tests
python -m ruff check .
python -m build
```

## Live deployment gate

Before updating a live MCP client config:

- confirm the target checkout path;
- confirm the token file stays outside the repo and is chmod `0600`;
- run a mock smoke test from the checkout;
- run a live read-only `firefly_status` or small list call;
- verify write guardrails block calls lacking the required controls;
- document backout.
