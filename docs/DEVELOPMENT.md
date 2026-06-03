# Development Pipeline

## Source/runtime separation

This repository is portable source. Keep installation state outside it:

- no Firefly tokens or `.env` files;
- no Hermes profile `config.yaml` files;
- no ledger exports or raw transaction dumps;
- no host-specific absolute paths in source defaults.

Local deployments may reference this checkout from their MCP client config, but secrets must live in external local files.

## Workflow

1. Create a feature branch.
2. Add or update synthetic tests first when practical.
3. Implement the smallest bounded change.
4. Run local quality gates:

```bash
FIREFLY_MCP_MOCK=1 firefly-iii-mcp --smoke
python -m pytest -q
python -m compileall -q src tests
python -m ruff check .
python -m build
```

5. Run the audit checklist in `docs/AUDIT_CHECKLIST.md`.
6. Request independent review using `docs/REVIEW_PIPELINE.md`.
7. Push only after checks pass and no secrets/local paths are present.

## Improvement lanes

- Read coverage: add bounded summary/search tools for Firefly report surfaces.
- Write coverage: add only narrow named local-ledger correction tools with tests and allow-list entries.
- Data minimization: prefer summaries and IDs over raw dumps.
- Installation UX: improve examples, package metadata, and MCP client snippets.
- Reliability: add retries/backoff where safe and explicit error messages where failures are common.
