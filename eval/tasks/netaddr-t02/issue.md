# valid_ipv4 and valid_ipv6 raise on an empty string instead of returning False

The validity checks `netaddr.valid_ipv4()` and `netaddr.valid_ipv6()` raise an exception when
they are given an empty string. A validity check should simply answer the question: an empty
string is not a valid IP address.

## Reproduce
```python
import netaddr

for name in ("valid_ipv4", "valid_ipv6"):
    check = getattr(netaddr, name)
    try:
        print(f"{name}('') -> {check('')!r}")
    except Exception as exc:
        print(f"{name}('') raised {type(exc).__name__}: {exc}")
```

## Actual behaviour
```text
valid_ipv4('') raised AddrFormatError: Empty strings are not supported!
valid_ipv6('') raised AddrFormatError: Empty strings are not supported!
```

## Expected behaviour
Both `valid_ipv4('')` and `valid_ipv6('')` return `False` and don't raise, as they do for any
other invalid address string. Valid and invalid non-empty strings keep their current results.
