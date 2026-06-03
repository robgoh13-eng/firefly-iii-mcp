# Firefly III API Schema Audit

## Purpose and scope

This document records a documentation-only audit of Firefly III API coverage in this MCP and the remaining schema gaps to validate before adding more tools. It is intended to guide implementation-independent review; it does not authorize new live calls or write-surface expansion.

Sources consulted:

- Current MCP implementation and mock tests in this repository.
- Public Firefly III API documentation landing page and the Firefly III API v6.5.5 OpenAPI documentation summary.
- Public Firefly III API reference notes about currencies, configuration, and webhooks.

No live Firefly instance was called for this audit. Live validation requires a separate approval-gated fixture/token/live-Firefly step, preferably against a disposable test administration with no real ledger data.

## Current MCP coverage

The server currently exposes summarized read tools plus a narrow allow-listed write surface. The client builds URLs as `/api/v1/{path}` at runtime, so endpoint names below are listed as relative API paths.

| MCP tool | Method/path currently targeted | Current parameters/body shape | Coverage status |
| --- | --- | --- | --- |
| `firefly_status` | No Firefly API call | Reports non-secret runtime capability flags | MCP-local only |
| `list_accounts` | `GET /accounts` | Query: `type`, `limit`, `page` | Covered as summarized list |
| `get_account` | `GET /accounts/{id}` | Path ID only | Covered as summarized get |
| `list_transactions` | `GET /transactions` or `GET /accounts/{id}/transactions` | Query: `start`, `end`, `type`, `limit`, `page` | Covered as summarized list; account-scoped path included |
| `get_transaction` | `GET /transactions/{id}` | Path ID named `transaction_group_id` | Covered as summarized get; ID semantics need validation |
| `list_budgets` | `GET /budgets` | Query: `limit`, `page` | Covered as summarized list |
| `list_categories` | `GET /categories` | Query: `limit`, `page` | Covered as summarized list |
| `list_tags` | `GET /tags` | Query: `limit`, `page` | Covered as summarized list |
| `list_bills` | `GET /bills` | Query: `limit`, `page` | Covered as summarized read-only list; mock-tested |
| `list_subscriptions` | `GET /recurring` | Query: `limit`, `page` | Covered as summarized read-only recurring/subscription list; endpoint naming needs live/OpenAPI validation |
| `list_piggy_banks` | `GET /piggy-banks` | Query: `limit`, `page` | Covered as summarized read-only list; mock-tested |
| `list_rules` | `GET /rules` | Query: `limit`, `page` | Covered as summarized read-only list; mock-tested |
| `list_attachments` | `GET /attachments` | Query: `limit`, `page` | Covered as summarized read-only list; download/upload/binary handling intentionally not exposed |
| `search_transactions` | `GET /search/transactions` | Query: `query`, `limit`, `page` | Covered as summarized read-only search; query length and pagination bounded; mock-tested |
| `autocomplete_firefly` | `GET /autocomplete/{kind}` | Path kind allow-list; query: `query`, `limit` | Covered as summarized read-only autocomplete for OpenAPI 6.5.5 documented kinds; mock-tested |
| `get_configuration` | `GET /configuration` | No parameters | Covered as summarized read-only configuration; mock-tested; configuration writes not exposed |
| `list_currencies` | `GET /currencies` | Query: `limit`, `page` | Covered as summarized read-only currency list; mock-tested; currency writes not exposed |
| `get_primary_currency` | `GET /currencies/primary` | No parameters | Covered as summarized read-only primary currency; mock-tested |
| `chart_account_overview` | `GET /chart/account/overview` | Query: `start`, `end`, optional allow-listed `period`, optional allow-listed `preselected` | Covered as bounded date-range chart summary; mock-tested |
| `chart_budget_overview` | `GET /chart/budget/overview` | Query: `start`, `end` | Covered as bounded date-range chart summary; mock-tested |
| `chart_category_overview` | `GET /chart/category/overview` | Query: `start`, `end` | Covered as bounded date-range chart summary; mock-tested |
| `insight_total` | `GET /insight/{expense,income,transfer}/total` | Path insight type allow-list; query: `start`, `end`, optional `accounts[]` safe IDs | Covered as bounded date-range total insight summary; mock-tested |
| `basic_summary` | `GET /summary/basic` | Query: `start`, `end`, `currency_code` | Covered as raw API response |
| `create_transaction` | `POST /transactions` | Body: `{transactions: [split]}` with type/date/description/amount/source/destination/category/budget/tags/external_id/notes | Guarded write tool; mock-tested only |
| `update_transaction` | `PUT /transactions/{id}` | Body: `{transactions: [partial split]}` | Guarded write tool; mock-tested only; update schema uncertain |
| `delete_transaction` | `DELETE /transactions/{id}` | Path ID only | Guarded write tool; mock-tested only |
| `create_category` | `POST /categories` | Body: `name`, optional `notes` | Guarded write tool; mock-tested only |
| `create_tag` | `POST /tags` | Body: `tag`, optional date/description/latitude/longitude/zoom_level | Guarded write tool; mock-tested only |
| `create_budget` | `POST /budgets` | Body: `name`, `active`, optional `order`, `notes` | Guarded write tool; mock-tested only |
| `create_budget_limit` | `POST /budgets/{id}/limits` | Body: `start`, `end`, `amount`, optional `currency_code` or `currency_id` | Guarded write tool; mock-tested only |

Implementation notes:

- Responses use typed summary/request helper classes, not complete generated Firefly response models.
- The summarizers intentionally copy only a small set of `attributes` fields and omit most relationships, links, `included` resources, and currency conversion fields.
- Synthetic mock responses are useful for guardrail tests but should not be treated as authoritative schema fixtures.
- The current write allow-list is internal-only and deliberately much smaller than Firefly III's full CRUD API.

## Firefly API surfaces not currently covered

Public Firefly API documentation describes many surfaces beyond the current MCP. Endpoint names below are likely validation targets and should be checked against the selected Firefly/OpenAPI version before implementation.

### Account-related endpoints

Current coverage includes account list/get and account-scoped transaction listing. Remaining account surfaces likely include:

- `POST /accounts`, `PUT /accounts/{id}`, `DELETE /accounts/{id}`.
- `GET /accounts/{id}/attachments`.
- `GET /accounts/{id}/piggy-banks`.
- Account balance/date-range query variants, including current balance and balance-difference semantics.

Audit concerns: account deletion can remove related ledger data; any account write/delete tool would need an explicit safety review and probably should remain out of scope until there is a clear use case.

### Transactions and journals

Current coverage includes transaction group list/get/create/update/delete. Remaining transaction surfaces likely include:

- Search/filter variants on `GET /transactions` beyond the current date/type/account filters.
- `GET /transaction-journals/{id}` and journal delete/split-specific behavior.
- `GET /transaction-journals/{id}/links`.
- Transaction link CRUD under `transaction-links` and link type CRUD under `link-types`.

Audit concerns: Firefly distinguishes transaction groups, transaction journals, split transactions, and transaction links. The current tool name `transaction_group_id` is probably correct for `/transactions/{id}`, but live/OpenAPI validation must confirm when group IDs versus journal IDs are required.

### Budgets and available budgets

Current coverage includes budget list/create and create budget limit. Remaining surfaces likely include:

- `GET /budgets/{id}`, `PUT /budgets/{id}`, `DELETE /budgets/{id}`.
- `GET /budgets/{id}/limits`, `GET /budgets/{id}/limits/{limitId}`, `PUT /budgets/{id}/limits/{limitId}`, `DELETE /budgets/{id}/limits/{limitId}`.
- `GET /budget-limits` date-range listing.
- Available budget endpoints.
- Budget transactions, attachments, and spent/remaining report variants.

Audit concerns: budget limit schema may require currency selection rules, date-range constraints, and handling of spent/remaining fields returned by Firefly.

### Categories and tags

Current coverage includes list/create only. Remaining surfaces likely include:

- `GET /categories/{id}`, `PUT /categories/{id}`, `DELETE /categories/{id}`.
- Category transaction listing and any related attachments/events.
- `GET /tags/{tagOrId}`, `PUT /tags/{tagOrId}`, `DELETE /tags/{tagOrId}`.
- Tag transaction listing and tag attachment endpoints.

Audit concerns: tag path identifiers may be names rather than numeric IDs in some endpoints; path escaping and lookup behavior need validation before exposing more tag tools.

### Bills/subscriptions

Current MCP read coverage includes `GET /bills` and `GET /recurring` through summarized list tools. Remaining surfaces likely include:

- `GET /bills`, `POST /bills`, `GET /bills/{id}`, `PUT /bills/{id}`, `DELETE /bills/{id}`.
- Bill attachments, related rules, and bill transaction listing.

Audit concerns: Firefly documentation increasingly refers to bills as subscriptions. Schema fields may include repeat frequency, active status, expected amount ranges, currency fields, and date windows. Validate naming/version drift before adding tools.

### Piggy banks

Current MCP read coverage includes `GET /piggy-banks` through a summarized list tool. Remaining surfaces likely include:

- `GET /piggy-banks`, `POST /piggy-banks`, `GET /piggy-banks/{id}`, `PUT /piggy-banks/{id}`, `DELETE /piggy-banks/{id}`.
- Piggy bank events and attachments.
- Account-scoped piggy bank listings.

Audit concerns: piggy banks have balances/goals and account relationships; write operations may change savings state and need separate review.

### Attachments and binary content

Current MCP read coverage includes `GET /attachments` through a metadata-only summarized list tool. Remaining surfaces likely include:

- `GET /attachments`, `POST /attachments`, `GET /attachments/{id}`, `PUT /attachments/{id}`, `DELETE /attachments/{id}`.
- `GET /attachments/{id}/download` for binary file content.
- `POST /attachments/{id}/upload` for binary file upload/overwrite.

Audit concerns: binary data, filenames, MIME types, and ledger document contents are high-sensitivity. Prefer metadata-only reads first. Downloads/uploads should require separate data-handling and storage review.

### Rules, rule groups, recurrences, and automation

Current MCP read coverage includes `GET /rules` and `GET /recurring` as summarized list tools. Remaining surfaces likely include CRUD for:

- `rule-groups` and related rules.
- `rules` and related triggers/actions.
- `recurrences`.

Audit concerns: these surfaces can automate ledger changes. Writes should be treated as higher-risk than ordinary local correction tools and should remain approval-gated until semantics are fully understood.

### Reports, summaries, charts, insights, search, and autocomplete

Current coverage includes `GET /summary/basic`, `GET /search/transactions`, allow-listed `GET /autocomplete/{kind}`, `GET /chart/account/overview`, `GET /chart/budget/overview`, `GET /chart/category/overview`, and `GET /insight/{expense,income,transfer}/total`. Remaining read-oriented surfaces likely include:

- Additional summary/report endpoints.
- More chart endpoints and schema-specific chart fixture variants.
- More insight endpoints beyond total expense/income/transfer.
- Additional search endpoints if documented beyond transaction search.
- Additional autocomplete kinds only after OpenAPI validation and result minimization review.

Audit concerns: these are comparatively safe read-only surfaces, but query parameters and result minimization still need live/schema validation. Search/autocomplete may reveal broad ledger metadata, so summaries should remain bounded.

### Currencies and exchange rates

Current coverage includes `GET /currencies` and `GET /currencies/primary` as summarized read-only tools. Remaining endpoints likely include:

- Currency create/get/update/delete by code.
- Enable/disable/make-primary operations and additional primary-currency diagnostics.
- Currency-scoped lists of accounts, budgets, bills, budget limits, recurrences, rules, and transactions.
- Exchange rate CRUD by ID, currency pair, and date; bulk exchange-rate storage.

Audit concerns: currency writes can affect interpretation of ledger amounts and primary-currency conversion fields. Read-only currency tools are lower risk; write tools need separate approval.

### Configuration, preferences, users, user groups, and administration

Current coverage includes `GET /configuration` as a summarized read-only tool. Remaining likely surfaces include:

- `GET /configuration/{name}`.
- Preferences list/create/get/update.
- User and user-group/financial-administration endpoints.
- Data export and data destruction endpoints.

Audit concerns: owner-level/admin operations, data destruction, user management, and configuration writes should be considered out of scope unless explicitly approved. Read-only configuration may be useful for version/capability diagnostics.

### Webhooks

No current MCP coverage. Likely endpoints include:

- Webhook list/create/get/update/delete.
- Webhook message and failed-attempt list/get/delete surfaces.
- Webhook submit/trigger operations.
- Configuration keys for webhook triggers, responses, and delivery formats.

Audit concerns: webhook secrets can be generated or reset by write calls, and message/attempt payloads may contain ledger data. Keep webhook work out of scope until a separate security review exists.

### Object groups and miscellaneous resources

No current MCP coverage. Likely endpoints include object-group CRUD and related resource lists. These should be mapped from the selected OpenAPI document before implementation.

## Schema uncertainties to resolve

1. **OpenAPI version target**: the public docs expose multiple Firefly versions. Choose and record a target version for generated fixtures and tests.
2. **ID semantics**: confirm which endpoints require transaction group IDs, transaction journal IDs, internal numeric IDs, codes, names, or slugs.
3. **Path identifier safety**: current validation allows alphanumeric, underscore, and hyphen IDs only. Some Firefly endpoints may accept currency codes or tag names; validate whether those need separate path encoding/lookup tools rather than loosening path rules globally.
4. **Transaction create/update payloads**: validate required fields for withdrawal/deposit/transfer splits, source/destination rules, optional foreign amount fields, bill IDs, category IDs/names, budget IDs/names, tags, external IDs, notes, and `transaction_journal_id` on update.
5. **Date and datetime fields**: current inputs use `YYYY-MM-DD`; transaction responses may return datetimes. Validate exact accepted input formats and timezone behavior.
6. **Amount representation**: Firefly amounts are commonly decimal strings. Confirm validation rules for zero/negative values, foreign amounts, currency-specific precision, and budget limit amounts.
7. **Currency fields**: account/transaction/bill/budget/piggy-bank resources may expose `currency_*`, `primary_currency_*`, and `pc_*` fields. Decide which fields should appear in MCP summaries.
8. **Pagination and filtering**: validate default and maximum `limit`, `page` behavior, `start`/`end` requirements, array query parameter names, `explode` behavior, and sorting/filter options.
9. **Response envelopes**: confirm when responses return JSON:API `data`, `links`, `meta`, `included`, empty bodies, binary content, or asynchronous job/message objects.
10. **Error handling**: current client maps any HTTP error to a short runtime error. Validate how to expose 400/401/404/409/422/500 responses without leaking sensitive details.
11. **Permission boundaries**: identify endpoints requiring owner/admin permissions and mark them out of scope or read-only before exposing tools.
12. **Delete semantics**: document cascade behavior for any delete endpoint before considering a tool. Account, bill, budget, attachment, and transaction deletion semantics differ.
13. **Binary and export schemas**: attachment download/upload and data export endpoints require separate handling outside ordinary JSON summary tools.
14. **Webhook secret behavior**: updating webhooks may reset secrets; never expose secret values in summaries.

## Safe next audit steps

1. **Freeze an API-doc version**: select a Firefly/OpenAPI version and note it in this document or a generated endpoint matrix.
2. **Generate a static endpoint matrix**: from the public OpenAPI file, produce a table of method, path, operation ID, tags, request schema, response schema, and risk class. This can be done without credentials or a live Firefly instance.
3. **Diff current MCP coverage against the matrix**: label endpoints as covered, read-candidate, write-candidate, admin/high-risk, binary/export, or out-of-scope.
4. **Add schema fixtures before implementation**: create sanitized synthetic fixtures for each new read surface and contract tests for any payload builder. Do not use real ledger exports.
5. **Prefer low-risk read expansions first**: reports/summaries, autocomplete, search, configuration read, currency read, and object metadata reads are better early candidates than writes or deletes.
6. **Keep writes named and allow-listed**: every new write must have a narrow tool, explicit validation, mock tests, security-model update, and independent review.
7. **Plan live validation separately**: when approved, use a disposable Firefly fixture instance, a short-lived test token or fixture token file kept outside the repo, read-only checks first, and explicit write confirmations only against disposable data.
8. **Record validation results without secrets**: capture endpoint/version, request shape, response field names, status codes, and fixture object IDs only if they are synthetic. Do not store tokens, local paths, raw personal ledger rows, binary attachments, or host-specific config.

## Backlog candidates by risk

### Lower-risk read-only candidates

- Additional summaries/reports beyond the currently covered basic summary, chart overviews, and total insights.
- Schema-variant fixtures for current search/autocomplete/configuration/currency/chart/insight tools.
- Bill/subscription, piggy-bank, recurrence, and budget-limit get/detail summaries.
- Currency-scoped resource list summaries and read-only exchange-rate summaries after schema review.

### Medium-risk reads requiring data minimization

- Attachment metadata reads.
- Rule/rule-group reads.
- Transaction-journal reads and transaction links.
- Webhook metadata reads that omit secrets and payload bodies.

### High-risk or separate-review candidates

- Account, bill, budget, piggy-bank, rule, recurrence, webhook, currency, exchange-rate, preference, user, user-group, data-destruction, and export writes.
- Attachment download/upload.
- Webhook submit/trigger/message handling.
- Any delete endpoint beyond the current transaction delete tool.
- Any generic endpoint proxy, generic write tool, scheduled automation, credential management, or Firefly administration mutation.
