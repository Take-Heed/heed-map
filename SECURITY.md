# Security

## Reporting a vulnerability

Email **security@takeheed.ai** with the details and how to reproduce. Please don't open a public
issue for security problems.

- We acknowledge reports within 2 business days and send a plan within 7.
- We credit reporters in the changelog unless you'd rather we didn't.

## What heed-map does with your data

- It reads agent logs on your computer and writes one HTML file. It makes no network requests,
  and neither does the page it writes (the fonts are embedded).
- `heed-map listen` accepts OpenTelemetry events on `127.0.0.1` only, unless you pass `--host`.
- Secrets are scrubbed from commands and prompts by pattern (API keys, tokens, emails, passwords
  in URLs, home folder names). Pattern scrubbing can miss things, so review a map before sharing
  it, or build it with `--redact`.

## Supported versions

Security fixes go into the latest release.
