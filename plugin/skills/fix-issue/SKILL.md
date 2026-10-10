---
name: fix-issue
description: Fix a reported bug or issue in this repository with a minimal, tested change. Reproduce it, find the cause with the repo-knowledge tools, fix it, and run the related tests.
when_to_use: Use when asked to fix, resolve or debug a bug report, an issue, a failing test, or behaviour that is wrong, crashes or raises. Not for new features or refactoring.
---

# Fix an issue

Work through these steps in order. Keep the change minimal: fix the reported problem and
nothing else.

1. **Understand it.** State the expected and the actual behaviour in a sentence or two.
   Reproduce the problem with a short script or a failing test, and run it to see it fail.
2. **Find the cause.** Call the repo-knowledge `search` tool with the issue's own words and
   any names it mentions, and `find_symbol` for exact names. Read the cited lines, and follow
   the code until you know why it fails. Fix the cause, not the symptom.
3. **Find the tests.** Call `related_tests` on the file or function you will change.
   `get_conventions` shows how this project runs its tests and which Python versions it
   supports.
4. **Fix it.** Make the smallest change that fixes the cause, in the style of the surrounding
   code. Add a test that fails before your fix and passes after it, next to the related tests.
5. **Verify.** Run the related tests with the command `related_tests` gives you, then the whole
   suite. If something else broke, change your fix, not the other tests.
6. **Check the diff.** Read `git diff`: no debugging code, no unrelated edits, and no files you
   don't need, such as a reproduction script.
7. **Don't commit** unless you were asked to.

If the repo-knowledge tools aren't available, do the same with Grep, Glob and Read.
