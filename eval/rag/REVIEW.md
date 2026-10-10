# Golden set review

25 questions about `netaddr` at `d340feab54`; 0 errors, 0 warnings. Each target shows the first lines it points at, so it can be checked against the question.

## g01 · code

**Which function merges a list of IP addresses and networks into the smallest equivalent list of CIDR blocks?**

- `netaddr/ip/__init__.py:1652-1700` (cidr_merge)

```text
def cidr_merge(ip_addrs):
    """
    A function that accepts an iterable sequence of IP addresses and subnets
    merging them into the smallest possible list of CIDRs. It merges adjacent
    subnets where possible, those contained within others and also removes
    any duplicates.

    :param ip_addrs: an iterable sequence of IP addresses, subnets or ranges.

    :return: a summarized list of `IPNetwork` objects.
    """
    # The algorithm is quite simple: For each CIDR we create an IP range.
... (37 more lines)
```

No findings.

## g02 · code

**How do I remove one CIDR network from another and get the blocks that remain?**

- `netaddr/ip/__init__.py:1703-1715` (cidr_exclude)

```text
def cidr_exclude(target, exclude):
    """
    Removes an exclude IP address or subnet from target IP subnet.

    :param target: the target IP address or subnet to be divided up.

    :param exclude: the IP address or subnet to be removed from target.

    :return: list of `IPNetwork` objects remaining after exclusion.
    """
    left, _, right = cidr_partition(target, exclude)

... (1 more lines)
```

No findings.

## g03 · code

**Which function finds the smallest single network that contains every address in a list?**

- `netaddr/ip/__init__.py:1778-1821` (spanning_cidr)

```text
def spanning_cidr(ip_addrs):
    """
    Function that accepts a sequence of IP addresses and subnets returning
    a single `IPNetwork` subnet that is large enough to span the lower and
    upper bound IP addresses with a possible overlap on either end.

    :param ip_addrs: sequence of IP addresses and subnets.

    :return: a single spanning `IPNetwork` subnet.
    """
    ip_addrs_iter = iter(ip_addrs)
    try:
... (32 more lines)
```

No findings.

## g04 · code

**How is the intersection of two IP sets computed?**

- `netaddr/ip/sets.py:510-550` (IPSet.intersection)

```text
    def intersection(self, other):
        """
        :param other: an IP set.

        :return: the intersection of this IP set and another as a new IP set.
            (IP addresses and subnets common to both sets).
        """
        result_cidrs = {}

        own_nets = sorted(self._cidrs)
        other_nets = sorted(other._cidrs)
        own_idx = 0
... (29 more lines)
```

No findings.

## g05 · code

**Where is a start-to-end address range converted into the CIDR networks that exactly cover it?**

- `netaddr/ip/__init__.py:1870-1903` (iprange_to_cidrs)

```text
def iprange_to_cidrs(start, end):
    """
    A function that accepts an arbitrary start and end IP address or subnet
    and returns a list of CIDR subnets that fit exactly between the boundaries
    of the two with no overlap.

    :param start: the start IP address or subnet.

    :param end: the end IP address or subnet.

    :return: a list of one or more IP addresses and subnets.
    """
... (22 more lines)
```

No findings.

## g06 · code

**How does netaddr turn a wildcard pattern such as 192.0.2.* into a first and last address?**

- `netaddr/ip/glob.py:99-126` (glob_to_iprange)

```text
def glob_to_iprange(ipglob):
    """
    A function that accepts a glob-style IP range and returns the equivalent
    IP range.

    :param ipglob: an IP address range in a glob-style format.

    :return: an IPRange object.
    """
    if not valid_glob(ipglob):
        raise AddrFormatError('not a recognised IP glob range: %r!' % (ipglob,))

... (16 more lines)
```

- `netaddr/ip/glob.py:69-96` (glob_to_iptuple)

```text
def glob_to_iptuple(ipglob):
    """
    A function that accepts a glob-style IP range and returns the component
    lower and upper bound IP address.

    :param ipglob: an IP address range in a glob-style format.

    :return: a tuple contain lower and upper bound IP objects.
    """
    if not valid_glob(ipglob):
        raise AddrFormatError('not a recognised IP glob range: %r!' % (ipglob,))

... (16 more lines)
```

No findings.

## g07 · code

**Where are nmap-style target specifications such as 192.0.2.1-10 expanded into individual addresses?**

- `netaddr/ip/nmap.py:105-118` (iter_nmap_range)

```text
def iter_nmap_range(*nmap_target_spec):
    """
    An generator that yields IPAddress objects from defined by nmap target
    specifications.

    See https://nmap.org/book/man-target-specification.html for details.

    :param nmap_target_spec: one or more nmap IP range target specification.

    :return: an iterator producing IPAddress objects for each IP in the target spec(s).
    """
    for target_spec in nmap_target_spec:
... (2 more lines)
```

- `netaddr/ip/nmap.py:69-88` (_parse_nmap_target_spec)

```text
def _parse_nmap_target_spec(target_spec):
    if '/' in target_spec:
        _, prefix = target_spec.split('/', 1)
        if not (0 < int(prefix) < 33):
            raise AddrFormatError('CIDR prefix expected, not %s' % (prefix,))
        net = IPNetwork(target_spec)
        if net.version != 4:
            raise AddrFormatError('CIDR only support for IPv4!')
        for ip in net:
            yield ip
    elif ':' in target_spec:
        #   nmap only currently supports IPv6 addresses without prefixes.
... (8 more lines)
```

No findings.

## g08 · code

**How is an IPv6 link-local address derived from a MAC address?**

- `netaddr/eui/__init__.py:700-708` (EUI.ipv6_link_local)

```text
    def ipv6_link_local(self):
        """
        .. note:: This poses security risks in certain scenarios. \
            Please read RFC 4941 for details. Reference: RFCs 4291 and 4941.

        :return: new link local IPv6 `IPAddress` object based on this `EUI` \
            using the technique described in RFC 4291.
        """
        return self.ipv6(0xFE800000000000000000000000000000)
```

- `netaddr/eui/__init__.py:671-685` (EUI.modified_eui64)

```text
    def modified_eui64(self):
        """
        - create a new EUI object with a modified EUI-64 as described in RFC 4291 section 2.5.1

        :return: a new and modified 64-bit EUI object.
        """
        # Modified EUI-64 format interface identifiers are formed by inverting
        # the "u" bit (universal/local bit in IEEE EUI-64 terminology) when
        # forming the interface identifier from IEEE EUI-64 identifiers.  In
        # the resulting Modified EUI-64 format, the "u" bit is set to one (1)
        # to indicate universal scope, and it is set to zero (0) to indicate
        # local scope.
... (3 more lines)
```

No findings.

## g09 · code

**Where does netaddr look up the organisation registered for a MAC address prefix?**

- `netaddr/eui/__init__.py:38-165` (OUI)

```text
class OUI(BaseIdentifier):
    """
    An individual IEEE OUI (Organisationally Unique Identifier).

    For online details see - http://standards.ieee.org/regauth/oui/

    """

    __slots__ = ('records',)

    def __init__(self, oui):
        """
... (116 more lines)
```

No findings.

## g10 · code

**How does netaddr decide whether an IP address is globally reachable?**

- `netaddr/ip/__init__.py:704-741` (IPAddress.is_global)

```text
    def is_global(self):
        """
        Returns ``True`` if this address is considered globally reachable, ``False`` otherwise.

        An address is considered globally reachable if it's not a special-purpose address
        or it's a special-purpose address listed as globally reachable in the relevant
        registries:

        * |iana_special_ipv4|
        * |iana_special_ipv6|

        Addresses for which the ``Globally Reachable`` value is ``N/A`` are not considered
... (26 more lines)
```

No findings.

## g11 · tests

**Which tests cover merging lists of networks into CIDR blocks?**

- `netaddr/tests/ip/test_cidr_v4.py:97-141` (test_cidr_merge_v4)

```text
def test_cidr_merge_v4():
    assert cidr_merge(['192.0.128.0/24', '192.0.129.0/24']) == [IPNetwork('192.0.128.0/23')]
    assert cidr_merge(['192.0.129.0/24', '192.0.130.0/24']) == [
        IPNetwork('192.0.129.0/24'),
        IPNetwork('192.0.130.0/24'),
    ]
    assert cidr_merge(['192.0.2.112/30', '192.0.2.116/31', '192.0.2.118/31']) == [
        IPNetwork('192.0.2.112/29')
    ]
    assert cidr_merge(['192.0.2.112/30', '192.0.2.116/32', '192.0.2.118/31']) == [
        IPNetwork('192.0.2.112/30'),
        IPNetwork('192.0.2.116/32'),
... (33 more lines)
```

- `netaddr/tests/ip/test_cidr_v4.py:144-161` (test_extended_cidr_merge)

```text
def test_extended_cidr_merge():
    orig_cidr_ipv4 = IPNetwork('192.0.2.0/23')
    orig_cidr_ipv6 = IPNetwork('::192.0.2.0/120')

    cidr_subnets = (
        [str(c) for c in orig_cidr_ipv4.subnet(28)]
        + list(orig_cidr_ipv4.subnet(28))
        + [str(c) for c in orig_cidr_ipv6.subnet(124)]
        + list(orig_cidr_ipv6.subnet(124))
        + ['192.0.2.1/32', '192.0.2.128/25', '::192.0.2.92/128']
    )

... (6 more lines)
```

No findings.

## g12 · tests

**Where are unions, intersections and differences of IP sets tested?**

- `netaddr/tests/ip/test_ip_sets.py:186-233` (test_ipset_unions_intersections_differences)

```text
def test_ipset_unions_intersections_differences():
    adj_cidrs = list(IPNetwork('192.0.2.0/24').subnet(28))
    even_cidrs = adj_cidrs[::2]
    evens = IPSet(even_cidrs)

    assert evens == IPSet(
        [
            '192.0.2.0/28',
            '192.0.2.32/28',
            '192.0.2.64/28',
            '192.0.2.96/28',
            '192.0.2.128/28',
... (36 more lines)
```

No findings.

## g13 · tests

**Which tests exercise splitting a network into smaller subnets with the subnet splitter?**

- `netaddr/tests/ip/test_ip_splitter.py:7-48` (test_ip_splitter)

```text
def test_ip_splitter():
    splitter = SubnetSplitter('172.24.0.0/16')
    assert splitter.available_subnets() == [IPNetwork('172.24.0.0/16')]

    assert splitter.extract_subnet(23, count=4) == [
        IPNetwork('172.24.0.0/23'),
        IPNetwork('172.24.2.0/23'),
        IPNetwork('172.24.4.0/23'),
        IPNetwork('172.24.6.0/23'),
    ]

    assert splitter.available_subnets() == [
... (30 more lines)
```

No findings.

## g14 · tests

**Where are the parsers for the IEEE OUI and IAB registry files tested?**

- `netaddr/tests/eui/test_ieee_parsers.py:8-14` (test_oui_parser)

```text
def test_oui_parser():
    outfile = StringIO()
    with contextlib.closing(_open_binary(__package__, 'sample_oui.txt')) as infile:
        iab_parser = OUIIndexParser(infile)
        iab_parser.attach(FileIndexer(outfile))
        iab_parser.parse()
    assert outfile.getvalue() == '51966,1,138\n'
```

- `netaddr/tests/eui/test_ieee_parsers.py:17-23` (test_iab_parser)

```text
def test_iab_parser():
    outfile = StringIO()
    with contextlib.closing(_open_binary(__package__, 'sample_iab.txt')) as infile:
        iab_parser = IABIndexParser(infile)
        iab_parser.attach(FileIndexer(outfile))
        iab_parser.parse()
    assert outfile.getvalue() == '84683452,1,181\n'
```

No findings.

## g15 · docs

**How do I install netaddr from the Python Package Index?**

- `docs/source/installation.rst:8-27` (Installing from the Python Package Index)

```text
Installing from the Python Package Index
----------------------------------------

The easiest way to install netaddr is to use pip.

Download and install the latest version from PyPI -
https://pypi.org/project/pip and run the following command ::

    pip install netaddr

If you want better the :ref:`interactive-shell`  experience you can install the extra
IPython dependency like ::
... (8 more lines)
```

No findings.

## g16 · docs

**Where does the documentation explain unions and intersections of IP sets?**

- `docs/source/tutorial_03.rst:168-210` (Unions, intersections and differences)

```text
Unions, intersections and differences
-------------------------------------

Here are some examples of union operations performed on `IPSet` objects.

>>> IPSet(['192.0.2.0'])
IPSet(['192.0.2.0/32'])

>>> IPSet(['192.0.2.0']) | IPSet(['192.0.2.1'])
IPSet(['192.0.2.0/31'])

>>> IPSet(['192.0.2.0']) | IPSet(['192.0.2.1']) | IPSet(['192.0.2.3'])
... (31 more lines)
```

No findings.

## g17 · docs

**How do I start the interactive shell that comes with the netaddr command-line tool?**

- `docs/source/reference/cli.rst:33-66` (Interactive shell)

```text
Interactive shell
-----------------

Calling ``netaddr`` without any arguments will launch an interactive shell.

The shell uses `IPython`_ if available or the built-in Python REPL otherwise. The IPython REPL
has more features and offers nicer experience overall.

The shell comes with all parts of :doc:`the netaddr API <../api>` pre-imported so you can
interact with it right away, with minimal friction:

::
... (22 more lines)
```

No findings.

## g18 · docs

**Which Python versions does netaddr support?**

- `docs/source/reference/compatibility.rst:4-25` (Supported Python versions)

```text
Supported Python versions
-------------------------

netaddr supports the following Python versions (CPython and PyPy):

* 3.7
* 3.8
* 3.9
* 3.10
* 3.11
* 3.12

... (10 more lines)
```

No findings.

## g19 · docs

**What changed in the 0.10.0 release?**

- `CHANGELOG.rst:161-209` (Release: 0.10.0)

```text
Release: 0.10.0
---------------

Date: 2023-12-31

Added:

* Add an :data:`INET_ATON` flag to explicitly request ``inet_aton()`` IPv4 parsing semantics
  from :class:`IPAddress`.
* Add an :meth:`IPAddress.is_ipv4_private_use` convenience method.
* Add an :meth:`IPAddress.is_global` convenience method to allow determining if an address is
  considered globally reachable.
... (37 more lines)
```

No findings.

## g20 · history

**When did the project move its packaging from setup.py to pyproject.toml?**

- commit: 095b0af 2024-01-03 Migrate from setup.{py,cfg} to pyproject.toml (#309)

No findings.

## g21 · history

**Which change reformatted the whole code base with Ruff?**

- commit: 5defa63 2024-01-03 Format the code with Ruff (#344)

No findings.

## g22 · history

**Why does IPAddress no longer have an is_private method?**

- commit: 6790fa7 2023-12-31 Deprecate IPAddress.is_private (#324)

- commit: 9062109 2024-02-10 Remove the IPAddress.is_private method (#363)

No findings.

## g23 · history

**When was the subnet splitter added, and for which issue?**

- commit: aa3d8fc 2016-09-17 - fixed issue #133 by adding a new SubnetSplitter class

No findings.

## g24 · conventions

**How do I run the test suite, and which pytest options does the project use?**

- `pytest.ini:1-2` (addopts)

```text
[pytest]
addopts = --doctest-modules --doctest-glob="*.rst"
```

- `Makefile:70-72` (test:)

```text
test:
	@echo 'running test suite'
	pytest
```

No findings.

## g25 · conventions

**Which formatter and code style does the project use?**

- `pyproject.toml:115-119` ([tool.ruff])

```text
[tool.ruff]
line-length = 100

[tool.ruff.format]
quote-style = 'single'
```

- `Makefile:62-68` (ruff format)

```text
ci: lint test-ci

lint:
	ruff format --check

fix:
	ruff format
```

No findings.
