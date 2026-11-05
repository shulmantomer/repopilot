# Crash on *args unpacking a tuple that uses a value-constrained TypeVar

A function whose `*args` is annotated as `Unpack[tuple[...]]` crashes mypy when the tuple uses a
TypeVar with value constraints (`TypeVar("V", int, str)`).

## Reproduce
Running mypy (`mypy example.py`) on this file:

```python
import os
import tempfile

from mypy import api

SOURCE = """
from typing import TypeVar, Unpack

V = TypeVar("V", int, str)

def pair(*args: Unpack[tuple[int, V]]) -> None:
    reveal_type(args)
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
example.py: error: INTERNAL ERROR -- Please try using mypy master on GitHub:
[... mypy's standard request to try mypy master and report the bug ...]
example.py: note: please use --show-traceback to print a traceback when reporting a bug
```

## Expected behaviour
No crash. As with any function using a value-constrained TypeVar, the body is checked once per
value, so `reveal_type(args)` reports both expansions:

```text
example.py:7: note: Revealed type is "tuple[int, int]"
example.py:7: note: Revealed type is "tuple[int, str]"
Success: no issues found in 1 source file
```
