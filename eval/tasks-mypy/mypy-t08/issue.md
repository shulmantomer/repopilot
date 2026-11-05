# Crash on a match statement whose subject unpacks a tuple

mypy crashes with an internal error when the subject of a `match` statement is a tuple display
that unpacks another tuple (`match first, *rest:`) and a case uses a sequence pattern.

## Reproduce
Running mypy (`mypy example.py`) on this file:

```python
import os
import tempfile

from mypy import api

SOURCE = """
first: int = 1
rest: tuple[int, int] = (2, 3)

match first, *rest:
    case a, b, c:
        reveal_type(a)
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
example.py:5: error: INTERNAL ERROR -- Please try using mypy master on GitHub:
[... mypy's standard request to try mypy master and report the bug ...]
example.py:5: note: please use --show-traceback to print a traceback when reporting a bug
```

## Expected behaviour
No crash. The case's capture patterns get the tuple's item types: `a`, `b` and `c` are all
`int`, so the script prints `example.py:7: note: Revealed type is "int"` and mypy finds no
issues.
