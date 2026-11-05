# type: ignore[type-var] doesn't silence the note about an unbound TypeVar

When a function's return type is a TypeVar that appears nowhere in its arguments, mypy reports it
and adds a note suggesting the TypeVar's upper bound. A `# type: ignore[type-var]` comment
silences the error but not the note: the note is reported under the `misc` code.

## Reproduce
Running mypy (`mypy example.py`) on this file:

```python
import os
import tempfile

from mypy import api

SOURCE = """
from typing import TypeVar

N = TypeVar("N", bound=int)

def make() -> N:  # type: ignore[type-var]
    raise NotImplementedError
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
example.py:6: note: Consider using the upper bound "int" instead
example.py:6: note: Error code "misc" not covered by "type: ignore[type-var]" comment
Success: no issues found in 1 source file
```

## Expected behaviour
The note belongs to the same `type-var` problem, so `# type: ignore[type-var]` silences it too:
mypy prints only `Success: no issues found in 1 source file`.
