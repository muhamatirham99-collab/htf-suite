# Security Policy

## Supported versions

| Version | Supported |
| --- | --- |
| 1.0.x | ✅ security fixes and best-effort patches |
| < 1.0 | ❌ |

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's
private vulnerability reporting:

1. Open the repository's **Security** tab → **Report a vulnerability**.
2. Describe the affected component (`python/`, `web/`, `go/`, `docker/`),
   impact, reproduction steps or a proof of concept, and any suggested fix.

If private reporting is unavailable, open a minimal issue asking the
maintainer for a private channel without disclosing details.

We aim to acknowledge reports within **3 business days**, agree on a
disclosure timeline, and credit reporters in the release notes unless
anonymity is requested. Please give us a reasonable window to release a fix
before public disclosure.

## Scope and threat model

HTF Trading Suite is research software. Typical deployments expose a local
FastAPI service and dashboard; common risks to consider:

- **API access** — set `HTF_API_KEY` and restrict CORS in any non-local
  deployment. Authentication is a static shared key, not multi-tenant.
- **`csv_path` inputs** — `/analyze`, `/backtest` and `/grid` read
  server-local paths. Do not expose the API directly to untrusted clients;
  restrict accessible files with OS permissions or a dedicated data volume.
- **Rate limiting** — `HTF_RATE_LIMIT` is an in-process safeguard, not a DDoS
  defence. Use a reverse proxy with request limits for public endpoints.
- **Outbound market data** — the Go gateway calls public exchange APIs. Treat
  upstream data as untrusted input (validated and bounded before use).
- **Dependencies** — report vulnerable third-party packages via private
  disclosure as well; Dependabot and the security workflow help track them.
- **Research outputs** — no component places orders or holds funds/keys.

## Hardening quick checklist

- [ ] `HTF_API_KEY` set to a long random value; TLS terminated by a trusted proxy.
- [ ] `HTF_CORS_ORIGINS` lists only trusted dashboard origins.
- [ ] API and dashboard not reachable directly from the public internet.
- [ ] Containers run as non-root with limited filesystem access.
- [ ] Secrets supplied through environment/secret manager, never committed.
- [ ] Dependencies and base images pinned and updated regularly.

## Safe harbor

We support good-faith security research that respects privacy, avoids service
disruption, does not access data that isn't yours, and gives us reasonable
time to remediate before disclosure. Do not test against third-party exchanges
or infrastructure you do not own or have permission to test.
