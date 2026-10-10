# IPNetwork ignores the NOHOST flag when copying another IPNetwork

`IPNetwork(..., flags=NOHOST)` clears the host bits when it is given an address string, but not
when it is given an existing `IPNetwork` object.

## Reproduce
```python
from netaddr import NOHOST, IPNetwork

print(repr(IPNetwork("10.20.30.40/16", flags=NOHOST)))
print(repr(IPNetwork(IPNetwork("10.20.30.40/16"), flags=NOHOST)))
```

## Actual behaviour
```text
IPNetwork('10.20.0.0/16')
IPNetwork('10.20.30.40/16')
```

## Expected behaviour
`NOHOST` works the same way for both inputs: the copy has its host bits cleared. Both lines
above print `IPNetwork('10.20.0.0/16')`, and the copy's `.ip` is `IPAddress('10.20.0.0')`.
