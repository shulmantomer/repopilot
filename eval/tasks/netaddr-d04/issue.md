# IPAddress and IPNetwork silently accept flags that don't apply to them

`IPAddress` and `IPNetwork` accept any `flags` value, including flags that only make sense for
the other class. Passing the wrong flag is ignored silently, which hides mistakes in the
calling code.

## Reproduce
```python
from netaddr import NOHOST, ZEROFILL, IPAddress, IPNetwork

for label, make in (
    ("IPAddress('192.0.2.7', flags=NOHOST)", lambda: IPAddress("192.0.2.7", flags=NOHOST)),
    ("IPNetwork('192.0.2.0/24', flags=ZEROFILL)", lambda: IPNetwork("192.0.2.0/24", flags=ZEROFILL)),
):
    try:
        print(f"{label} -> {make()!r}")
    except Exception as exc:
        print(f"{label} raised {type(exc).__name__}: {exc}")
```

## Actual behaviour
```text
IPAddress('192.0.2.7', flags=NOHOST) -> IPAddress('192.0.2.7')
IPNetwork('192.0.2.0/24', flags=ZEROFILL) -> IPNetwork('192.0.2.0/24')
```

## Expected behaviour
A flag the class doesn't support raises `ValueError`:
- `NOHOST` is an `IPNetwork` flag, so `IPAddress(..., flags=NOHOST)` raises `ValueError`.
- `INET_PTON` and `ZEROFILL` are `IPAddress` parsing flags, so `IPNetwork(..., flags=INET_PTON)`
  and `IPNetwork(..., flags=ZEROFILL)` raise `ValueError`.

Valid flags keep working as they do now.
