# Crash when a class's metaclass is a function

Python accepts any callable as a metaclass, for example `class Plugin(metaclass=print)`. astroid
then infers the class's type as that function. Code that checks the type hierarchy of such a
class crashes, for example inferring `Plugin | None`.

## Reproduce
```python
import astroid

node = astroid.extract_node("""
class Plugin(metaclass=print):
    pass

Plugin | None  #@
""")
print(next(node.infer()))
```

## Actual behaviour
```text
AttributeError: 'FunctionDef' object has no attribute 'bases'
```

## Expected behaviour
Inference does not raise: `Plugin | None` infers as `Uninferable`, and the script prints
`Uninferable`. A function has no base classes, so the type hierarchy can't be deduced:
`astroid.helpers.is_subtype` and `astroid.helpers.is_supertype`, given the type of such a class
(`astroid.helpers.object_type(...)`) and `type`, raise the same error they raise for any other
type hierarchy they can't deduce.
