# Security and privacy
v0.1 is local-only. There is no authentication or durable storage. Do not expose it via a public reverse proxy, tunnel or public server port. Use only synthetic tasks; browser memory is not a secure vault.

Before server deployment: authenticate every private endpoint, implement session expiry and CSRF protection, encrypted transport, authorization, secret management, PostgreSQL migrations, backups and restoration tests, audit logging, rate limits and data-retention controls. Do not send private content to AI providers automatically. All cross-project integrations begin read-only and use scoped credentials. Never include personal data, tokens, or real database dumps in git, issues or CI logs.

Dependency ranges and container tags are provisional; lock and scan them before deployment. No security certification or production-readiness claim is made.
