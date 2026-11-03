"""RepoPilot: a Claude Code kit that gives Claude a working knowledge of a repository.

``repopilot.index`` turns a repository into chunks (code, tests, docs, config, history),
``repopilot.search`` ranks them for a query, and ``repopilot.mcp_server`` serves both to Claude
Code as the ``repo-knowledge`` MCP server. This package is the product; ``repopilot_eval`` is
the separate harness that measures it.
"""

__version__ = "1.1.0"
