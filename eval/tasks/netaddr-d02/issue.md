# IPNetwork.is_loopback() is False for the IPv6 loopback network

`is_loopback()` treats IPv4 and IPv6 networks differently: an IPv4 loopback network reports
`True`, but the IPv6 loopback network reports `False`, although the single address it contains
is the loopback address.

## Reproduce
```python
from netaddr import IPAddress, IPNetwork

for value in (IPAddress("127.0.0.1"), IPNetwork("127.10.0.0/16"), IPAddress("::1"), IPNetwork("::1/128")):
    print(f"{value!r}.is_loopback() -> {value.is_loopback()}")
```

## Actual behaviour
```text
IPAddress('127.0.0.1').is_loopback() -> True
IPNetwork('127.10.0.0/16').is_loopback() -> True
IPAddress('::1').is_loopback() -> True
IPNetwork('::1/128').is_loopback() -> False
```

## Expected behaviour
`IPNetwork("::1/128").is_loopback()` returns `True`, like `IPAddress("::1").is_loopback()` and
like IPv4 loopback networks.
