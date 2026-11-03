# Inference crashes on a functional Enum whose member names are bytes

Inferring a call to the functional `Enum` API whose names argument is a bytes literal raises an
exception from inside astroid, instead of giving up on the call.

## Reproduce
```python
import astroid

node = astroid.extract_node("""
from enum import Enum
Enum("Color", b"RED GREEN")  #@
""")
print(next(node.infer()))
```

## Actual behaviour
```text
TypeError: a bytes-like object is required, not 'str'
```

## Expected behaviour
Inference does not raise. Bytes are not valid member names, so astroid can't build the enum
class; it falls back to its default and the call infers as `Uninferable`, as it does for other
names arguments it can't use. The script prints `Uninferable`.
