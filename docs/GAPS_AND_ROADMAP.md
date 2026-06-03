# Gaps and Roadmap

## Current gaps

- No typed Firefly response models yet; responses are summarized dictionaries.
- No dedicated retry/backoff policy beyond httpx timeout handling.
- Limited read coverage: no subscriptions, bills, rules, piggy banks, attachments, or full report surfaces.
- Limited write coverage by design; each new write tool needs a separate safety review.
- CI uses mock mode only and does not validate against a live Firefly instance.
- No packaged release artifacts yet beyond source checkout and editable install.

## Near-term improvements

1. Add typed request/response helpers for current summaries.
2. Add richer read-only reporting tools for budgets, categories, tags, and subscriptions.
3. Add more synthetic fixtures for pagination and API error handling.
4. Add optional dry-run preview helpers for transaction updates.
5. Add documentation for common MCP clients beyond Hermes.

## Audit backlog

- Verify Firefly API payload schemas against the current Firefly III API docs.
- Add contract tests for all write payload builders.
- Add automated secret scanning in CI if a suitable action is approved.
- Add package build check and optional publish workflow, with publish disabled until separately approved.
