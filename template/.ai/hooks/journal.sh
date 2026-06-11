#!/usr/bin/env bash
# SubagentStop hook: append a machine-written line to .ai/state/journal.md
# every time a subagent finishes. Gives features an auditable dispatch
# trail without relying on agents remembering to log anything.
set -euo pipefail

payload="$(cat)"

line="$(printf '%s' "$payload" | python3 -c '
import json, sys
from datetime import datetime, timezone

try:
    data = json.load(sys.stdin)
except json.JSONDecodeError:
    sys.exit(0)

stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
agent = (
    data.get("agent_type")
    or data.get("subagent_type")
    or data.get("agent_name")
    or "subagent"
)
session = data.get("session_id", "")[:8]
print(f"- {stamp} `{agent}` finished (session {session})")
' 2>/dev/null || true)"

[ -z "$line" ] && exit 0

root="${CLAUDE_PROJECT_DIR:-.}"
journal="$root/.ai/state/journal.md"
mkdir -p "$(dirname "$journal")"
if [ ! -f "$journal" ]; then
  printf '# Dispatch journal\n\nMachine-written by the SubagentStop hook. One line per subagent run.\n\n' > "$journal"
fi
printf '%s\n' "$line" >> "$journal"
exit 0
