# Inference crashes on a typing.NamedTuple class whose body assigns to something other than a name

Inferring an instance of a class-form `typing.NamedTuple` crashes when the class body contains
an assignment whose target is not a single plain name: tuple unpacking (`a, b = ...`), an
attribute (`obj.attr = ...`) or a subscript (`items[0] = ...`).

## Reproduce
```python
import astroid

node = astroid.extract_node("""
from typing import NamedTuple

class Pair(NamedTuple):
    left, right = 1, 2

Pair()  #@
""")
print(next(node.infer()))
```

## Actual behaviour
```text
KeyError: 'tuple'
```
An attribute or subscript target in the body (for example `cache.size = 3` or
`slots[0] = "x"`) also makes inference raise.

## Expected behaviour
Inference does not raise for any of these targets: `Pair()` infers as an instance of `Pair`.
Names bound by unpacking are still class attributes: on the inferred instance, `left` infers as
`1` and `right` as `2`. Attribute and subscript targets define no class attribute.
