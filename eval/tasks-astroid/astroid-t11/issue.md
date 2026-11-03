# Inference crashes on super() in a classmethod defined outside a class

A function decorated with `@classmethod` at module level (for example one later attached to a
class) can contain a `super()` call. Inferring that call crashes astroid with an internal
assertion.

## Reproduce
```python
import astroid

node = astroid.extract_node("""
@classmethod
def build(cls, value):
    parent = super()  #@
    return parent.build(value)
""")
print(next(node.value.infer()))
```

## Actual behaviour
```text
AssertionError
```

## Expected behaviour
Inference does not raise. With no enclosing class, a zero-argument `super()` has nothing to
refer to, so astroid falls back to its default inference for the call: the script prints
`Instance of builtins.super`. The two-argument form in the same kind of function, such as
`super(Base, cls)` with a module-level `class Base`, crashes the same way today; it names its
class explicitly, so it should infer as a super object whose MRO pointer is `Base`.
