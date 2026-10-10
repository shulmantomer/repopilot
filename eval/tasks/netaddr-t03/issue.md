# EUI ignores the dialect argument when copying another EUI

Creating an `EUI` from an existing `EUI` object ignores the `dialect` argument. The copy keeps
the formatting of the original instead of the dialect that was asked for.

## Reproduce
```python
from netaddr import EUI, mac_unix_expanded

original = EUI("0A-1B-2C-3D-4E-5F")
print(str(EUI("0A-1B-2C-3D-4E-5F", dialect=mac_unix_expanded)))
print(str(EUI(original, dialect=mac_unix_expanded)))
```

## Actual behaviour
```text
0a:1b:2c:3d:4e:5f
0A-1B-2C-3D-4E-5F
```

## Expected behaviour
When a dialect is passed, the new `EUI` uses it, whether the input is a string or another
`EUI`: both lines above print `0a:1b:2c:3d:4e:5f`. Without a `dialect` argument, a copy keeps
the original's dialect, as it does today.
