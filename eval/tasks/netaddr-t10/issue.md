# Provide a way to parse abbreviated IPv4 networks such as '172.16/12' again

Older netaddr releases accepted abbreviated IPv4 addresses in `IPNetwork`, so `'172.16/12'`
meant `172.16.0.0/12`. Current releases reject them with `AddrFormatError`. Strict parsing is a
good default, but some callers depend on the old behaviour and need a way to ask for it
explicitly.

## Reproduce
```python
from netaddr import AddrFormatError, IPNetwork

for text in ("172.16/12", "192.168.4/22"):
    try:
        print(repr(IPNetwork(text)))
    except AddrFormatError as exc:
        print(f"IPNetwork({text!r}) raised AddrFormatError: {exc}")
    try:
        print(repr(IPNetwork(text, expand=True)))
    except Exception as exc:
        print(f"IPNetwork({text!r}, expand=True) raised {type(exc).__name__}: {exc}")
```

## Actual behaviour
```text
IPNetwork('172.16/12') raised AddrFormatError: invalid IPNetwork 172.16/12
IPNetwork('172.16/12', expand=True) raised TypeError: IPNetwork.__init__() got an unexpected keyword argument 'expand'
IPNetwork('192.168.4/22') raised AddrFormatError: invalid IPNetwork 192.168.4/22
IPNetwork('192.168.4/22', expand=True) raised TypeError: IPNetwork.__init__() got an unexpected keyword argument 'expand'
```

## Expected behaviour
- `IPNetwork` accepts a new keyword argument, `expand`, which defaults to `False`.
- With `expand=True`, an IPv4 address written with only one, two or three octets is completed
  with zero octets before the prefix is applied: `IPNetwork('172.16/12', expand=True) ==
  IPNetwork('172.16.0.0/12')` and `IPNetwork('192.168.4/22', expand=True) ==
  IPNetwork('192.168.4.0/22')`.
- Without `expand=True`, abbreviated addresses keep raising `AddrFormatError`, exactly as now.
