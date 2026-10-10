# IPv6 /127 and /128 networks should follow RFC 6164

RFC 6164 makes IPv6 /127 networks usable for point-to-point links, with both addresses usable,
just as RFC 3021 does for IPv4 /31 networks, which netaddr already supports. netaddr still
treats IPv6 /127 and /128 networks as if they had a reserved first address.

## Reproduce
```python
from netaddr import IPNetwork

for text in ("2001:db8::/127", "2001:db8::5/128"):
    net = IPNetwork(text)
    hosts = [str(a) for a in net.iter_hosts()]
    print(f"{text}: hosts={hosts} network={net.network} broadcast={net.broadcast}")
```

## Actual behaviour
```text
2001:db8::/127: hosts=['2001:db8::1'] network=2001:db8:: broadcast=2001:db8::1
2001:db8::5/128: hosts=[] network=2001:db8::5 broadcast=2001:db8::5
```

## Expected behaviour
- `iter_hosts()` of an IPv6 /127 network yields both of its addresses, and that of an IPv6 /128
  network yields its single address.
- For both prefix lengths, `network` is the first address and `broadcast` is `None`.
