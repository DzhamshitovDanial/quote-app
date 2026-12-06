# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 1.x     | :white_check_mark: |

## Reporting a Vulnerability

If you discover a security vulnerability, please **do not** open a public issue.
Instead, report it privately via the repository's GitHub Security Advisories
("Security" tab → "Report a vulnerability") or by contacting the maintainers
directly.

Please include:

- A description of the vulnerability and its impact
- Steps to reproduce
- Affected version(s)
- Any suggested mitigation

We aim to acknowledge reports within 72 hours and to provide a fix or mitigation
plan as soon as reasonably possible.

## Handling of Secrets

FocusQuote optionally uses a DeepSeek API key. The key is stored **locally** in a
`.env` file next to the application and is never transmitted anywhere except to
the official DeepSeek API endpoint (`https://api.deepseek.com`). The `.env` file
is excluded from version control via `.gitignore`.

Never commit your `.env` file or API key to the repository. If you believe a key
has been exposed, revoke it immediately in your DeepSeek account dashboard.
