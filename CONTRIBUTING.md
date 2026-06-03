# Contributing

## Local setup

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
```

## Contributor workflow

1. Start from a feature branch and keep changes scoped.
2. Prefer synthetic tests and mock-mode checks; do not call a live Firefly instance for routine contribution work.
3. Update user-facing docs when behavior, configuration, safety controls, or client setup changes.
4. Review the diff for source/runtime separation before opening a PR.
5. Run the required checks below and include notable results in the PR description.

## Required checks before proposing changes

```bash
FIREFLY_MCP_MOCK=1 firefly-iii-mcp --smoke
python -m pytest -q
python -m compileall -q src tests
python -m ruff check .
python -m build
python scripts/contamination_scan.py
```

## Documentation checks

- Keep MCP client examples generic and portable; use placeholders such as `/path/to/firefly-iii-mcp/src` and `/path/to/firefly-token`.
- Do not add installation-specific absolute paths, profile config, `.env` files, or real token values.
- For client setup changes, update [`docs/CLIENTS.md`](docs/CLIENTS.md) and link from README when needed.

## Security rules

- Do not commit Firefly tokens, `.env` files, profile configs, ledger exports, account numbers, or raw transaction dumps.
- Use synthetic fixtures only.
- New write tools must be named, narrow, tested, documented, and added to the explicit allow-list.
- Never add generic POST/PUT/PATCH/DELETE endpoint tools.

See `docs/REVIEW_PIPELINE.md` before opening a PR.
