# Security Model

## Trust boundaries

- Firefly III is the local ledger API.
- The MCP client/agent is an operator and must not receive token contents.
- Source control is portable code only, not installation state.
- Mock mode is the only mode used in CI.

## Credentials

Use one of:

- `FIREFLY_PAT_FILE` pointing to a local chmod `0600` token file outside the repo; preferred.
- `FIREFLY_PAT` for development-only environments where env handling is controlled.

`firefly_status` reports only whether auth is configured and which source is used. It never returns token contents.

## Read tools

Read tools should:

- bound pagination, valid ordered date ranges up to 366 days, and search/autocomplete query sizes;
- summarize Firefly resources;
- avoid raw transaction dumps, binary attachment payloads, raw export URLs, upload/download URLs, or sensitive configuration values in logs or docs;
- validate user-provided dates, IDs, endpoint-kinds, insight types, and limits before API calls.

## Write tools

Live writes require both:

1. `FIREFLY_MCP_ENABLE_WRITES=1` in the MCP runtime; and
2. `confirm_write=True` in the individual tool call.

Allowed write endpoints are internal only and currently limited to:

- `POST /transactions`
- `PUT /transactions/{id}`
- `DELETE /transactions/{id}`
- `POST /categories`
- `POST /tags`
- `POST /budgets`
- `POST /budgets/{id}/limits`

Forbidden capabilities:

- generic arbitrary endpoint writes;
- Firefly credential/OAuth changes;
- BankSync/source-bank/provider mutations;
- payments, transfers outside local ledger representation, trades, bank/provider contacts;
- scheduled imports, cron creation, service restarts, Docker operations, or profile/gateway edits.
