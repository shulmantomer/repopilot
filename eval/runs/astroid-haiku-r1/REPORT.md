# Run set `astroid-haiku-r1` (TEST)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `94ce3b1570`, arm-order seed 20261104.

## Resolved
- kit 5 of 6, vanilla 6 of 6.
- both: astroid-t05, astroid-t06, astroid-t07, astroid-t11, astroid-t19; kit only: none; vanilla only: astroid-t04; neither: none

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| astroid-t04 | kit | no | completed | 16 | 10 | 308551 | 0.0105 | 43.9 | 5 | no | yes | search 1 |
| astroid-t04 | vanilla | yes | completed | 23 | 21 | 722316 | 0.0238 | 86.7 | 6 | yes | yes | - |
| astroid-t05 | kit | yes | completed | 15 | 11 | 307851 | 0.0077 | 186.7 | 1 | yes | yes | related_tests 1, search 1, repopilot:fix-issue 1 |
| astroid-t05 | vanilla | yes | completed | 9 | 8 | 197417 | 0.0056 | 44.2 | 1 | yes | yes | - |
| astroid-t06 | kit | yes | completed | 18 | 12 | 341728 | 0.009 | 210.6 | 1 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| astroid-t06 | vanilla | yes | completed | 6 | 6 | 139793 | 0.0042 | 29.1 | 1 | yes | yes | - |
| astroid-t07 | kit | yes | completed | 14 | 9 | 257698 | 0.0073 | 155.2 | 1 | yes | yes | related_tests 1, search 1, repopilot:fix-issue 1 |
| astroid-t07 | vanilla | yes | completed | 10 | 8 | 201998 | 0.0057 | 184.6 | 1 | yes | yes | - |
| astroid-t11 | kit | yes | completed | 10 | 8 | 205614 | 0.0054 | 20.8 | 1 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| astroid-t11 | vanilla | yes | completed | 11 | 9 | 362940 | 0.0111 | 115.1 | 2 | yes | yes | - |
| astroid-t19 | kit | yes | completed | 11 | 9 | 264181 | 0.0073 | 43.7 | 1 | yes | yes | - |
| astroid-t19 | vanilla | yes | completed | 13 | 12 | 358342 | 0.0108 | 37.4 | 2 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 14.5 | 10.5 | 1.5 | 4 |
| api_requests | 9.5 | 8.5 | 0 | 1 |
| total_tokens | 286016 | 280170 | -19230.5 | 55700 |
| cost_usd | 0.0075 | 0.0082 | -0.001 | 0.0015 |
| wall_time_s | 99.55 | 65.45 | -11.55 | 6.3 |
| files_read_before_first_edit | 1 | 1.5 | -0.5 | 0 |
