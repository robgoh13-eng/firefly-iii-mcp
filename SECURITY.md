# Security Policy

This project exposes finance-ledger tools, so security issues should be treated as high priority.

Do not include secrets, tokens, credentials, raw account numbers, raw transaction dumps, or installation-specific profile config in issues or pull requests.

## Report privately

Please do not disclose vulnerabilities in a public issue, pull request, discussion, or chat transcript.

Use GitHub's private vulnerability reporting / Security Advisory flow for this repository when available. If that flow is not available to you, contact the maintainer privately through the repository owner's GitHub profile or another trusted private channel and include only enough detail to establish contact; share exploit details only after a private channel is established.

Expected process:

1. The maintainer acknowledges receipt privately.
2. The issue is triaged against supported versions.
3. A fix, mitigation, or documented non-applicability decision is prepared before public disclosure.
4. Security-sensitive reports should avoid real Firefly tokens, raw account numbers, raw transaction dumps, and live endpoint URLs unless the maintainer explicitly asks for a sanitized reproduction.

## Supported versions

This project is currently alpha. Security fixes target the latest `main` branch until tagged releases are published.

| Version | Supported |
| --- | --- |
| `main` | Yes |
| tagged releases | Not yet published |

## Design constraints

- Read tools summarize and bound output.
- Live writes require `FIREFLY_MCP_ENABLE_WRITES=1` plus per-call `confirm_write=True`.
- No generic arbitrary endpoint write tools.
- No bank/provider/source-system mutations.
