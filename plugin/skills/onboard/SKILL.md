---
name: onboard
description: Give a cited tour of this repository for someone new to it. What it does, how it's laid out, its key modules, its conventions, and how to run its tests.
when_to_use: Use when asked to explain, summarize or get oriented in this codebase, or asked where to start, how it's organized or how to run its tests.
---

# Onboard to this repository

Build the tour from the repository itself, and cite every claim (path:start-end, or
commit <sha>).

1. Call `get_conventions` for the Python versions, the test command and layout, the style
   settings and the changelog.
2. Read the README and the top of the changelog. `search` with kinds ["doc"] finds the docs
   on each topic.
3. Find the main modules: `search` for the public API and the entry points, and `find_symbol`
   for the central classes and functions. Read their docstrings.
4. `search` with kinds ["commit"] shows the history: what changed recently, and why.

Then answer with these sections, short and cited:
- **What it is:** its purpose, in two or three sentences.
- **Layout:** the top-level packages and folders, one line each.
- **Key modules:** the five to eight most important modules, classes or functions, and what
  each does.
- **Conventions:** Python versions, style, how tests are written, how the changelog is kept.
- **How to test:** the exact commands.
- **Where to start:** two or three files to read first.

Say when something is unclear, rather than guessing.
