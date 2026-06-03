# Security Policy

This project exposes finance-ledger tools, so security issues should be treated as high priority.

Do not include secrets, tokens, credentials, raw account numbers, raw transaction dumps, or installation-specific profile config in issues or pull requests.

## Report privately

For this early private repository, report security concerns directly to the repository owner via the agreed private channel. Public disclosure guidance can be added when the project becomes public.

## Design constraints

- Read tools summarize and bound output.
- Live writes require `FIREFLY_MCP_ENABLE_WRITES=1` plus per-call `confirm_write=True`.
- No generic arbitrary endpoint write tools.
- No bank/provider/source-system mutations.
