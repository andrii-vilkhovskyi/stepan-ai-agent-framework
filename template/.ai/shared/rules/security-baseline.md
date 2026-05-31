# Security baseline

- Never read or echo files containing secrets (`.env`, `id_rsa`, `*.pem`,
  credential JSONs).
- Never paste API keys, tokens, or passwords into a task body or transcript.
- If you discover a secret in a place it should not be, create a `priority:
  high` task and stop.
- Treat all user-supplied paths as untrusted: refuse `..` traversal outside
  the configured `repos:` directories.
