# netaddr.fbsocket.inet_pton raises different exceptions than socket.inet_pton

`netaddr.fbsocket` is netaddr's pure-Python fallback for the `socket` functions, and is used
interchangeably with them. Its `inet_pton` raises different exception types than the standard
library's `socket.inet_pton`, so code that handles errors from one doesn't handle the other.

## Reproduce
```python
import socket

from netaddr import fbsocket

cases = [("AF_INET", "300.1.2.3"), ("AF_INET6", "1::2::3"), ("AF_INET", 42), ("AF_INET6", 42)]
for family, value in cases:
    for name, module in (("socket", socket), ("netaddr.fbsocket", fbsocket)):
        try:
            module.inet_pton(getattr(module, family), value)
            outcome = "no error"
        except Exception as exc:
            outcome = type(exc).__name__
        print(f"{name}.inet_pton({family}, {value!r}): {outcome}")
```

## Actual behaviour
```text
socket.inet_pton(AF_INET, '300.1.2.3'): OSError
netaddr.fbsocket.inet_pton(AF_INET, '300.1.2.3'): ValueError
socket.inet_pton(AF_INET6, '1::2::3'): OSError
netaddr.fbsocket.inet_pton(AF_INET6, '1::2::3'): ValueError
socket.inet_pton(AF_INET, 42): TypeError
netaddr.fbsocket.inet_pton(AF_INET, 42): ValueError
socket.inet_pton(AF_INET6, 42): TypeError
netaddr.fbsocket.inet_pton(AF_INET6, 42): ValueError
```

## Expected behaviour
`netaddr.fbsocket.inet_pton` raises the same exception types as `socket.inet_pton`, for both
`AF_INET` and `AF_INET6`:
- `OSError` for a string that isn't a valid address of that family;
- `TypeError` when the address argument isn't a string.
