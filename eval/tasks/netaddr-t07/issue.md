# valid_ipv4 raises AttributeError instead of TypeError for non-string input

Given an argument that isn't a string, `netaddr.valid_ipv4()` fails with an `AttributeError`,
while `netaddr.valid_ipv6()` rejects the same argument with a `TypeError`. Passing a list, a
tuple, a dict, a bool or an int to a function that validates address strings is a programming
error and should be reported as one, consistently.

## Reproduce
```python
import netaddr

for value in (["127.0.0.1"], ("10.0.0.1",), {"ip": "10.0.0.1"}, True, 3232235777):
    for name in ("valid_ipv4", "valid_ipv6"):
        try:
            outcome = repr(getattr(netaddr, name)(value))
        except Exception as exc:
            outcome = f"raised {type(exc).__name__}"
        print(f"{name}({value!r}): {outcome}")
```

## Actual behaviour
```text
valid_ipv4(['127.0.0.1']): raised AttributeError
valid_ipv6(['127.0.0.1']): raised TypeError
valid_ipv4(('10.0.0.1',)): raised AttributeError
valid_ipv6(('10.0.0.1',)): raised TypeError
valid_ipv4({'ip': '10.0.0.1'}): raised AttributeError
valid_ipv6({'ip': '10.0.0.1'}): raised TypeError
valid_ipv4(True): raised AttributeError
valid_ipv6(True): raised TypeError
valid_ipv4(3232235777): raised AttributeError
valid_ipv6(3232235777): raised TypeError
```

## Expected behaviour
`valid_ipv4()` raises `TypeError` for any argument that isn't a `str`, including lists, tuples,
dicts, `True`/`False` and integers, as `valid_ipv6()` does. For strings, both functions keep
returning `True` or `False` as now.
