# Crash computing a method's type when it is decorated with a local with_metaclass function

A method decorated with a `with_metaclass` helper that is defined inside another function makes
astroid crash when it computes the method's type (`FunctionDef.type`), which pylint does for
every method. It happens when the enclosing function has a parameter with the same name as the
helper's first parameter.

## Reproduce
```python
import astroid

node = astroid.extract_node("""
def configure(kind=type):
    def with_metaclass(kind, *parents):
        return kind

    class Service:
        @with_metaclass
        def run(self):  #@
            pass
""")
print(node.type)
```

## Actual behaviour
```text
TypeError: 'Arguments' object is not subscriptable
```

## Expected behaviour
No exception: the script prints `method`, as it does when the decorator is an ordinary
function.
