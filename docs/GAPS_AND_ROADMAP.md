# Gaps and Roadmap

## Current gaps

- No full typed Firefly response model layer yet; current code has typed summary/request helpers but not complete generated/OpenAPI models.
- Retry/backoff is implemented for GET/read calls only; there is no broader idempotency policy, circuit breaker, or live retry validation.
- Read coverage expanded to accounts, transactions, budgets, categories, tags, bills/subscriptions, piggy banks, rules, attachments, search, autocomplete, configuration, currencies, charts, insights, and basic summary, but still lacks full report/export surfaces.
- Limited write coverage by design; each new write tool needs a separate safety review.
- CI uses mock mode only and does not validate against a live Firefly instance.
- No tagged release or PyPI artifact yet. Users can install from the GitHub source repository with `pip`, `pipx`, or editable checkout.

## Near-term improvements

1. Replace/augment typed summary helpers with schema-validated models after OpenAPI audit.
2. Add richer read-only reporting tools for budget/category/tag report snapshots and export metadata.
3. Add more synthetic fixtures for schema variants and edge cases from the API schema audit.
4. Expand dry-run preview helpers for other guarded write payloads before any live write expansion.

## Recently addressed

- Typed summary/request helpers now cover collection, resource, transaction group, basic-summary request, and transaction-update preview shapes.
- GET/read calls now use a bounded retry/backoff policy for transient request failures and retryable HTTP status codes.
- Read-only tools were added for bills, subscriptions/recurring transactions, piggy banks, rules, and attachments.
- Read-only tools were added for transaction search, allow-listed autocomplete, configuration, currencies/primary currency, account/budget/category charts, and expense/income/transfer total insights.
- Chart and insight tools enforce valid, ordered date ranges of 366 days or fewer.
- New mock fixtures cover search/autocomplete/configuration/currency/chart/insight summaries with validation tests for bounds and allow-lists.
- Mock fixtures now include pagination metadata/links and tests cover transient read retry plus no write retry.
- `preview_update_transaction` provides a dry-run-only transaction update payload preview without an HTTP write.
- Common MCP client documentation beyond Hermes is now covered in [`docs/CLIENTS.md`](CLIENTS.md).

## Audit backlog

- Use `docs/API_SCHEMA_AUDIT.md` to drive the remaining Firefly endpoint/schema coverage audit.
- Verify Firefly API payload schemas against the current Firefly III API docs.
- Add contract tests for all write payload builders.
- Add automated secret scanning in CI if a suitable action is approved.
- Add package build check and optional publish workflow, with publish disabled until separately approved.
