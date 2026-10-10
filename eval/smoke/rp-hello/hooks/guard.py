"""PreToolUse hook (shell form) for ``git commit``: blocks it by exiting 2."""

import sys

sys.stdin.read()  # the hook input; not needed
print("rp-hello guard: commits are blocked during the smoke test", file=sys.stderr)
sys.exit(2)
