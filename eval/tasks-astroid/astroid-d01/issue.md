# Slice nodes have no qname()

Most astroid nodes that stand for a value can report the qualified name of their type, but a
slice node (the `1:5` in `items[1:5]`) can't: calling `qname()` on it fails.

## Reproduce
```python
import astroid

node = astroid.extract_node("items[1:5]")
print(node.slice.qname())
```

## Actual behaviour
```text
AttributeError: 'Slice' object has no attribute 'qname'. Did you mean: 'frame'?
```

## Expected behaviour
`qname()` on a slice node returns `"builtins.slice"`, the qualified name of the type it
represents, so the script prints `builtins.slice`.
