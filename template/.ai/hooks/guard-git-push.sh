#!/usr/bin/env bash
# PreToolUse hook on Bash — see guard_git_push.py for the rules.
set -euo pipefail
exec python3 "$(dirname "$0")/guard_git_push.py"
