# Sentinel types lose their identity through dict.get, in error messages, and through reassignment

With PEP 661 sentinels (`typing_extensions.sentinel`), mypy forgets which sentinel a value is in
several places and falls back to the generic `sentinel` class:

- the default of `dict.get(key, SENTINEL)` comes back as `typing_extensions.sentinel`, not as the
  sentinel passed in;
- error messages say `sentinel` instead of the sentinel's name;
- a sentinel assigned to another name (`DEFAULT = UNSET`) is no longer accepted where `UNSET`
  is expected.

## Reproduce
Running mypy (`mypy example.py`) on this file:

```python
import os
import tempfile

from mypy import api

SOURCE = """
from typing_extensions import sentinel

NotFound = sentinel("NotFound")

def lookup(settings: dict[str, str]) -> None:
    value = settings.get("timeout", NotFound)
    reveal_type(value)
    count: int = value

UNSET = sentinel("UNSET")
DEFAULT = UNSET

def configure(timeout: int | UNSET = UNSET) -> None: ...

configure(DEFAULT)
def uses_default(x: DEFAULT) -> None: ...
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
example.py:8: note: Revealed type is "str | typing_extensions.sentinel"
example.py:9: error: Incompatible types in assignment (expression has type "str | sentinel", variable has type "int")  [assignment]
example.py:16: error: Argument 1 to "configure" has incompatible type "sentinel"; expected "int | UNSET"  [arg-type]
example.py:17: error: Variable "example.DEFAULT" is not valid as a type  [valid-type]
example.py:17: note: See https://mypy.readthedocs.io/en/stable/common_issues.html#variables-vs-type-aliases
Found 3 errors in 1 file (checked 1 source file)
```

## Expected behaviour
A sentinel keeps its identity wherever its value goes:

- `value` has the type `str | NotFound` (so `assert_type(value, str | NotFound)` passes), and the
  assignment error says `expression has type "str | NotFound"`.
- `DEFAULT` is still the `UNSET` sentinel: `assert_type(DEFAULT, UNSET)` passes and
  `configure(DEFAULT)` is accepted, with no error.
- Reassigning a sentinel doesn't make the new name a type alias: `x: DEFAULT` is still an error,
  `Variable "example.DEFAULT" is not valid as a type`, as today.
