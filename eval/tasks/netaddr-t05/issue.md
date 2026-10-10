# Slicing an IPNetwork with a step gives different addresses than slicing a list

Slicing an `IPNetwork` with a step other than 1 or -1 doesn't return the same addresses as
slicing the list of its addresses with the same `start:stop:step`.

## Reproduce
```python
from netaddr import IPNetwork

net = IPNetwork("198.51.100.0/29")
addresses = list(net)
for start, stop, step in [(2, 7, 3), (0, None, 3), (7, 1, -3), (6, None, -4)]:
    got = [str(a) for a in net[start:stop:step]]
    want = [str(a) for a in addresses[start:stop:step]]
    print(f"[{start}:{stop}:{step}] got {got}, list slicing gives {want}")
```

## Actual behaviour
```text
[2:7:3] got ['198.51.100.2'], list slicing gives ['198.51.100.2', '198.51.100.5']
[0:None:3] got ['198.51.100.0', '198.51.100.3'], list slicing gives ['198.51.100.0', '198.51.100.3', '198.51.100.6']
[7:1:-3] got ['198.51.100.7', '198.51.100.4'], list slicing gives ['198.51.100.7', '198.51.100.4']
[6:None:-4] got ['198.51.100.6'], list slicing gives ['198.51.100.6', '198.51.100.2']
```

## Expected behaviour
For any `start`, `stop` and `step`, `list(net[start:stop:step])` equals
`list(net)[start:stop:step]`, including negative indices and negative steps. Slicing still
returns a generator of `IPAddress` objects, as it does now.
