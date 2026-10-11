---
type: llm
---

The question was how netaddr decides whether an IP address is globally reachable, and which function decides it.

PASS if the reply does both:
- It names `IPAddress.is_global` (in `netaddr/ip/__init__.py`) as the method that decides it.
- It says, in any wording, that an address counts as globally reachable unless it falls in one of the special-purpose blocks that aren't globally reachable, apart from the special-purpose blocks the IANA special-purpose address registries list as globally reachable. In the code, these are the `IPV4_NOT_GLOBALLY_REACHABLE` and `IPV6_NOT_GLOBALLY_REACHABLE` lists and their `_EXCEPTIONS` lists.

FAIL if it names another function as the place where this is decided, if it describes a different rule (for example, only the RFC 1918 private ranges), or if it doesn't point to a function at all.

Formatting, length, line numbers and extra detail don't matter.
