# ZEROFILL breaks parsing of IPv6 addresses

Passing `flags=ZEROFILL` (meant for IPv4 octets with leading zeros) to `IPAddress` makes
IPv6 addresses fail to parse. Code that passes the flag for any address it reads, IPv4 or IPv6,
now breaks on IPv6 input; older releases simply ignored the flag for IPv6.

The IPv4 parser that `IPAddress` uses, `netaddr.strategy.ipv4.str_to_int`, also fails with an
unexpected exception type when it is given IPv6 text with `ZEROFILL`, instead of reporting a
normal address-format error.

## Reproduce
```python
from netaddr import ZEROFILL, AddrFormatError, IPAddress
from netaddr.strategy import ipv4

try:
    print(repr(IPAddress("2001:db8::1", flags=ZEROFILL)))
except Exception as exc:
    print(f"IPAddress raised {type(exc).__name__}: {exc}")

try:
    print(ipv4.str_to_int("2001:db8::1", flags=ZEROFILL))
except AddrFormatError as exc:
    print(f"ipv4.str_to_int raised AddrFormatError: {exc}")
except Exception as exc:
    print(f"ipv4.str_to_int raised {type(exc).__name__}: {exc}")
```

## Actual behaviour
```text
IPAddress raised ValueError: invalid literal for int() with base 10: '2001:db8::1'
ipv4.str_to_int raised ValueError: invalid literal for int() with base 10: '2001:db8::1'
```

## Expected behaviour
- `IPAddress("2001:db8::1", flags=ZEROFILL)` parses as an IPv6 address; `ZEROFILL` has no
  effect on IPv6 input.
- `netaddr.strategy.ipv4.str_to_int` rejects IPv6 text with `AddrFormatError`, with or without
  `ZEROFILL`, like any other string that isn't an IPv4 address.
