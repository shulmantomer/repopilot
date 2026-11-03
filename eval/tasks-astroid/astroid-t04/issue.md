# Instance from a classmethod's returned tuple is inferred as the calling class

When a classmethod returns a tuple that contains `cls()`, and the method is called from inside
a method of an unrelated class, astroid infers the tuple's element as an instance of the
calling class instead of the class the classmethod belongs to.

## Reproduce
```python
import astroid

node = astroid.extract_node("""
class Shape:
    def area(self):
        return 0

    @classmethod
    def create(cls):
        return cls(), "created"

class Canvas:
    def draw(self):
        self.shape = Shape.create()[0]
        self.shape  #@
""")
print(next(node.infer()))
```

## Actual behaviour
```text
Instance of .Canvas
```

## Expected behaviour
`self.shape` is inferred as an instance of `Shape`, the class whose classmethod was called:
the script prints `Instance of .Shape`. The class of the method that makes the call (`Canvas`)
has nothing to do with what `cls` is inside `Shape.create`.
