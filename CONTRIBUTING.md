# Contributing

## Local setup

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
```

## Required checks before proposing changes

```bash
FIREFLY_MCP_MOCK=1 firefly-iii-mcp --smoke
python -m pytest -q
python -m compileall -q src tests
python -m ruff check .
python -m build
```

## Security rules

- Do not commit Firefly tokens, `.env` files, profile configs, ledger exports, account numbers, or raw transaction dumps.
- Use synthetic fixtures only.
- New write tools must be named, narrow, tested, documented, and added to the explicit allow-list.
- Never add generic POST/PUT/PATCH/DELETE endpoint tools.

See `docs/REVIEW_PIPELINE.md` before opening a PR.
