# spanning_cidr fails on a mix of IPAddress objects and address strings

`netaddr.spanning_cidr()` is documented to take a sequence of IP addresses and networks, but it
fails when the sequence mixes `IPAddress` objects with plain address strings.

## Reproduce
```python
from netaddr import IPAddress, spanning_cidr

for mixed in (
    [IPAddress("192.0.2.9"), "192.0.2.12", IPAddress("192.0.2.14"), "192.0.2.10"],
    ["192.0.2.12", "192.0.2.10", IPAddress("192.0.2.9"), IPAddress("192.0.2.14")],
):
    try:
        print(repr(spanning_cidr(mixed)))
    except Exception as exc:
        print(f"spanning_cidr raised {type(exc).__name__}: {exc}")
```

## Actual behaviour
```text
spanning_cidr raised TypeError: '<' not supported between instances of 'IPAddress' and 'str'
spanning_cidr raised TypeError: '<' not supported between instances of 'IPNetwork' and 'str'
```

## Expected behaviour
`spanning_cidr` accepts any mix of `IPAddress` objects and address strings, in any order, and
returns the smallest network that contains all of them: `IPNetwork('192.0.2.8/29')` for both
lists above.
