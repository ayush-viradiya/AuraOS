# Security Policy

## Supported Versions

Aura OS actively receives security and reliability updates on the `main` branch.

| Branch / Version | Supported |
| :--- | :--- |
| `main` (latest) | Yes |
| Older commits | No |

## Reporting a Vulnerability

If you discover a security issue in Aura OS (for example in Face Lock, Voice ID, remote Telegram/dashboard controls, or secret handling):

1. **Do not** open a public issue with exploit details, API keys, or personal data.
2. Report it privately using **GitHub Security Advisories** (`Security → Report a vulnerability`) or by contacting the maintainer directly via GitHub (`@ayush-viradiya`).
3. Include a concise description, reproduction steps, and impact if known.

## Security Hygiene for Users

- Never commit `config/api_keys.json`, `config/mcp_servers.json`, `config/certs/`, `memory/*.json`, `memory/*.sqlite3*`, `uploads/`, or `reports/`.
- Always set an **Unlock PIN** in Settings before enabling Face Lock or walk-away auto-lock.
- Review your active AI provider and remote integration destinations before sharing screens, files, or messages.
