"""Claude Code hook that appends its JSON input to a log file: ``hook_log.py LOG``.

The eval runs it for ``InstructionsLoaded``, ``SessionStart`` and ``PreToolUse``, so every run
has an independent record of which instruction files loaded, the effort level and every tool
call. It prints nothing (a ``SessionStart`` hook's stdout becomes context for Claude) and always
exits 0, so it can never block or change a run. Standard library only.
"""

import json
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> int:
    log = Path(argv[1])
    raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    entry: dict = {"logged_at": time.time()}
    try:
        entry["input"] = json.loads(raw)
    except json.JSONDecodeError:
        entry["raw"] = raw
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as out:
            out.write(json.dumps(entry) + "\n")
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
