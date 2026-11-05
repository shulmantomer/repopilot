# Crash writing the cache after an invalid starred assignment target

A starred name on its own as an assignment target (`*items = values`) is invalid, and mypy
reports it. But when the right-hand side is undefined too, mypy then crashes while writing its
incremental cache.

## Reproduce
Running mypy (`mypy example.py`, with the default incremental cache) on this file:

```python
import os
import tempfile

from mypy import api

SOURCE = """
*items = values
items
"""

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    os.chdir(tmp)
    with open("example.py", "w") as f:
        f.write(SOURCE)
    for run in (1, 2):
        stdout, stderr, status = api.run(["example.py"])
        print((stdout + stderr).strip()[-300:])
```

## Actual behaviour
The first run fails with a traceback that ends:
```text
NotImplementedError: Cannot serialize PlaceholderNode instance
```

## Expected behaviour
No crash. mypy reports the three errors in the file, and reports the same three again on a
second run that reads the cache:

```text
example.py:2: error: Starred assignment target must be in a list or tuple  [misc]
example.py:2: error: Name "values" is not defined  [name-defined]
example.py:3: error: Name "items" is not defined  [name-defined]
Found 3 errors in 1 file (checked 1 source file)
```
