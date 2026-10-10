# IPNetwork is not "in" an IPRange that covers it exactly

Checking whether a network is inside a range gives `False` when the range starts at the
network's first address and ends at its last address, even though every single address of
the network is in the range.

## Reproduce
```python
from netaddr import IPNetwork, IPRange

net = IPNetwork("192.0.2.0/28")
covering = IPRange(net.first, net.last)
print(net in covering)
print(all(address in covering for address in net))
```

## Actual behaviour
```text
False
True
```

## Expected behaviour
`network in iprange` is `True` whenever the range contains every address of the network,
including when the range ends exactly at the network's last address. Both lines above print
`True`.
