# Crash when Concatenate appears inside a Callable's argument list

`Concatenate` is only valid as the first argument to `Callable` (`Callable[Concatenate[int, P],
None]`). Writing it inside the argument list instead, as `Callable[[Concatenate[int, ...]],
None]`, and then passing such a callable to a function that takes `Callable[P, object]` crashes
mypy with an internal error instead of reporting the mistake.

## Reproduce
Running mypy (`mypy example.py`) on this file:

```python
import os
import tempfile

from mypy import api

SOURCE = """
from typing import Callable
from typing_extensions import Concatenate, ParamSpec

P = ParamSpec("P")

def accepts(f: Callable[P, object]) -> None: ...

def register(handler: Callable[[Concatenate[int, ...]], None]) -> None:
    accepts(handler)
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
example.py:10: error: INTERNAL ERROR -- Please try using mypy master on GitHub:
[... mypy's standard request to try mypy master and report the bug ...]
example.py:10: note: please use --show-traceback to print a traceback when reporting a bug
```

## Expected behaviour
No crash. mypy reports the misplaced `Concatenate` where it is written, as a `valid-type`
error, and checks the rest of the file:

```text
example.py:9: error: Concatenate is only valid as the first argument to Callable  [valid-type]
Found 1 error in 1 file (checked 1 source file)
```
