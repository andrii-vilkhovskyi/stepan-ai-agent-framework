"""PreToolUse hook on Bash: machine-enforce the worst-case git rules.

Blocks (exit 2):
- any force push (--force / -f / --force-with-lease)
- any --no-verify commit or push
- any push to a protected branch (main, master, develop, production, staging)

Plain feature-branch pushes stay allowed - the CTO's documented
implementation-to-review transition push depends on them.
"""

import json
import re
import shlex
import sys

PROTECTED = {"main", "master", "develop", "production", "staging"}
FORCE_FLAGS = {"--force", "-f", "--force-with-lease"}


def block(reason: str) -> None:
    print(f"Blocked: {reason}", file=sys.stderr)
    sys.exit(2)


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.exit(0)

    command = data.get("tool_input", {}).get("command", "")
    if not command:
        sys.exit(0)

    # Inspect each shell segment whose first token is git, so quoted
    # strings like echo "git push --force" do not false-positive.
    for segment in re.split(r"&&|\|\||[;|]", command):
        try:
            tokens = shlex.split(segment)
        except ValueError:
            tokens = segment.split()
        # skip leading env assignments (FOO=bar git push ...)
        while tokens and "=" in tokens[0] and not tokens[0].startswith("-"):
            tokens = tokens[1:]
        if not tokens or tokens[0] != "git":
            continue
        args = tokens[1:]
        is_push = "push" in args
        is_commit = "commit" in args
        if is_push and FORCE_FLAGS.intersection(args):
            block("force pushes are forbidden by the git-workflow rules.")
        if (is_push or is_commit) and "--no-verify" in args:
            block("--no-verify is forbidden - fix the underlying hook failure instead.")
        if is_push:
            for arg in args:
                ref = arg.split(":")[-1] if ":" in arg else arg
                if ref in PROTECTED and not arg.startswith("-"):
                    block(
                        "pushing to a protected branch. Push the feature "
                        "branch and open a PR/MR instead."
                    )

    sys.exit(0)


if __name__ == "__main__":
    main()
