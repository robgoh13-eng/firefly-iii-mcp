# Firefly III MCP

A guarded [Model Context Protocol](https://modelcontextprotocol.io/) server for [Firefly III](https://www.firefly-iii.org/).

It gives an agent a bounded Firefly III ledger interface: summarized read tools by default, plus a small allow-listed set of local-ledger correction tools that fail closed unless explicitly enabled and confirmed per call.

## Status

Alpha. Built from a working local prototype, packaged as a standalone repository so installation-specific paths, profile config, local tokens, and ledger data stay out of source control.

## Safety model

- No hardcoded secrets.
- `FIREFLY_PAT_FILE` is preferred for local token storage; `FIREFLY_PAT` is supported for development-only environments.
- `firefly_status` reports capability and token source only; it never prints token contents.
- Read tools can run in live mode when a token is configured.
- Live writes fail closed unless both controls are present:
  1. `FIREFLY_MCP_ENABLE_WRITES=1` is set in the MCP runtime, and
  2. the individual named write tool call passes `confirm_write=True`.
- `FIREFLY_MCP_MOCK=1` enables synthetic read responses and simulated write responses for tests and dry-run wiring checks without reading a token or touching Firefly.
- There are no generic arbitrary endpoint write tools. The write surface is limited to named tools and an internal path allow-list.

See [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md) for the full contract.

## Tools exposed

### Read/status tools

- `firefly_status` — non-secret configuration and read/write guard status.
- `list_accounts` / `get_account` — summarized account data.
- `list_transactions` / `get_transaction` — summarized transaction groups.
- `list_budgets` — summarized budgets.
- `list_categories` — summarized categories.
- `list_tags` — summarized tags.
- `list_bills` — summarized bills/subscriptions.
- `list_subscriptions` — summarized recurring transactions/subscriptions.
- `list_piggy_banks` — summarized piggy banks.
- `list_rules` — summarized rules.
- `list_attachments` — summarized attachment metadata; no binary download/upload.
- `search_transactions` — bounded `/search/transactions` summaries.
- `autocomplete_firefly` — allow-listed `/autocomplete/{kind}` lookups for Firefly object kinds.
- `get_configuration` — read-only configuration values summarized without secrets.
- `list_currencies` / `get_primary_currency` — summarized currency metadata.
- `chart_account_overview` / `chart_budget_overview` / `chart_category_overview` — bounded date-range chart summaries.
- `insight_total` — bounded date-range total insights for expense, income, or transfer.
- `basic_summary` — Firefly `/summary/basic` date-range summary.
- `preview_update_transaction` — dry-run-only transaction update target and payload preview; no HTTP write.

### Guarded write tools

All live write tools require `FIREFLY_MCP_ENABLE_WRITES=1` and `confirm_write=True`. In mock mode, they return `write_simulated: true` and never call Firefly.

- `create_transaction`
- `update_transaction`
- `delete_transaction`
- `create_category`
- `create_tag`
- `create_budget`
- `create_budget_limit`

## Requirements

- Python 3.11 or newer; CI currently tests 3.11 and 3.12.
- A reachable Firefly III instance.
- A Firefly III Personal Access Token stored outside this repository.

## Install

Until packaged release artifacts are published, install directly from the GitHub repository:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install 'git+https://github.com/robgoh13-eng/firefly-iii-mcp.git'
```

For an isolated command-line install, `pipx` is also suitable:

```bash
pipx install 'git+https://github.com/robgoh13-eng/firefly-iii-mcp.git'
```

After install, launch the MCP server with the console script:

```bash
firefly-iii-mcp --help
```

## Install for local development

```bash
git clone https://github.com/robgoh13-eng/firefly-iii-mcp.git
cd firefly-iii-mcp
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
```

## Mock smoke test

```bash
FIREFLY_MCP_MOCK=1 firefly-iii-mcp --smoke
python -m pytest -q
python -m compileall -q src tests
```

The smoke command forces mock mode, uses synthetic data only, and does not need or read a Firefly token.

## Live MCP configuration

Create a Firefly III Personal Access Token in Firefly, store it in a local `0600` file outside this repo, then configure your MCP client.

See [`docs/CLIENTS.md`](docs/CLIENTS.md) for Claude Desktop, Cursor, VS Code extension, Cline/Roo Code, generic stdio, installed-package, mock-mode, and write-capable examples.

Example installed-package config:

```json
{
  "mcpServers": {
    "firefly": {
      "command": "firefly-iii-mcp",
      "args": [],
      "env": {
        "FIREFLY_BASE_URL": "https://firefly.example.test",
        "FIREFLY_PAT_FILE": "/path/to/firefly-token"
      }
    }
  }
}
```

Optional write-capable config. Even with this env var, each write tool still requires `confirm_write: true`:

```json
{
  "mcpServers": {
    "firefly": {
      "command": "firefly-iii-mcp",
      "args": [],
      "env": {
        "FIREFLY_BASE_URL": "https://firefly.example.test",
        "FIREFLY_PAT_FILE": "/path/to/firefly-token",
        "FIREFLY_MCP_ENABLE_WRITES": "1"
      }
    }
  }
}
```

## Backout / rollback

If this MCP causes problems in a live client configuration:

1. Remove the `firefly` MCP server entry from the client config, or restore the previous config backup.
2. If only writes are problematic, unset `FIREFLY_MCP_ENABLE_WRITES` first and restart/reload the MCP client.
3. Restart or reload the MCP client so tool discovery is refreshed.
4. Verify `mcp_firefly_*` tools are no longer discovered, or `firefly_status` reports `write_mode: disabled` if only writes were disabled.
5. If installed in editable mode, point `PYTHONPATH` back to the previous checkout or uninstall the package from that environment.
6. Leave the Firefly token file untouched unless you are deliberately rotating credentials; token revocation is a separate credential-change operation.
7. This MCP should not require Firefly ledger rollback unless an explicitly confirmed write tool call was performed. For any such write, use the operation-specific audit note, object IDs, and Firefly backup/restore plan.

## Development and review pipeline

- Development workflow: [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)
- MCP client configuration examples: [`docs/CLIENTS.md`](docs/CLIENTS.md)
- Security/audit model: [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md)
- Audit checklist: [`docs/AUDIT_CHECKLIST.md`](docs/AUDIT_CHECKLIST.md)
- Review pipeline: [`docs/REVIEW_PIPELINE.md`](docs/REVIEW_PIPELINE.md)
- Known gaps and roadmap: [`docs/GAPS_AND_ROADMAP.md`](docs/GAPS_AND_ROADMAP.md)

## Non-goals

This MCP does not perform payments, transfers, trades, bank/provider contacts, BankSync/source-bank mutations, scheduled imports, Firefly credential changes, Docker operations, or profile/gateway restarts.
