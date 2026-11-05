# Callable enum member reported as "not callable" after match narrowing

An enum whose members are callable (the enum class defines `__call__`) can be called normally,
but once a `match` statement narrows a variable to one member, mypy reports that member as not
callable.

## Reproduce
Running mypy (`mypy example.py`) on this file:

```python
import os
import tempfile

from mypy import api

SOURCE = """
import enum

class Command(enum.Enum):
    START = enum.auto()
    STOP = enum.auto()

    def __call__(self, verbose: bool = False) -> str:
        return self.name

cmd = Command.START

match cmd:
    case Command.START:
        cmd()
    case _:
        cmd()
"""

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    os.chdir(tmp)
    with open("example.py", "w") as f:
        f.write(SOURCE)
    stdout, stderr, status = api.run(["example.py"])
    print((stdout + stderr).strip())
```

## Actual behaviour
```text
example.py:15: error: "Literal[Command.START]" not callable  [misc]
example.py:17: error: "Literal[Command.STOP]" not callable  [misc]
Found 2 errors in 1 file (checked 1 source file)
```

## Expected behaviour
Calling a narrowed enum member uses the enum's `__call__`, as calling the member does without
narrowing: mypy reports no error (`Success: no issues found in 1 source file`). The narrowing
itself stays as it is: in each branch, `reveal_type(cmd)` still shows the narrowed literal
(`Literal[example.Command.START]`, then `Literal[example.Command.STOP]`).
