---
name: review
description: Review the uncommitted changes in this repository for bugs, missing tests and breaks with the project's conventions, using the read-only reviewer agent.
when_to_use: Use when asked to review changes, a diff, a fix or a patch, or to check work before committing it.
---

# Review the changes

1. Run `git status`, `git diff` and `git diff --cached`. If nothing has changed, say so and
   stop.
2. Give the review to the `repopilot:reviewer` agent with the Agent tool. Pass it the diff, the
   changed files, and what the change is meant to do.
3. Run the related tests yourself: call `related_tests` for each changed file, and run the
   command it gives you.
4. Report the reviewer's findings and the test results. For each problem: its file and line,
   how serious it is, and a suggested fix. If there are no problems, say so plainly.

Don't edit files during a review unless you were asked to fix what you find.
