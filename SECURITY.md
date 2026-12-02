# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| 2.x     | ✅        |
| 1.x     | ⚠️  Critical fixes only |
| < 1.0   | ❌        |

## Reporting a Vulnerability

Please **do not** open public issues for security vulnerabilities.

Report privately via GitHub's **Security Advisories** ("Report a vulnerability")
or email the maintainers. You can expect an acknowledgement within 72 hours and
a remediation plan within 7 working days for confirmed issues.

## Handling of Secrets

- No secrets are committed to the repository. `.env` is git-ignored; use
  `.env.example` as the template.
- Container images run as a non-root user and ship no credentials.
- CI secrets live in GitHub Actions encrypted secrets and are never echoed.
- Dependency and container-image vulnerabilities are scanned on every push
  (Dependabot + Trivy).
