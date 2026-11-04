# Run set `astroid-haiku-r3` (TEST)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `94ce3b1570`, arm-order seed 20261104.

## Resolved
- kit 6 of 6, vanilla 5 of 6.
- both: astroid-t05, astroid-t06, astroid-t07, astroid-t11, astroid-t19; kit only: astroid-t04; vanilla only: none; neither: none

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| astroid-t04 | kit | yes | completed | 22 | 14 | 460679 | 0.0135 | 51.4 | 5 | no | yes | search 1, repopilot:fix-issue 1 |
| astroid-t04 | vanilla | no | completed | 20 | 15 | 487145 | 0.0145 | 61.9 | 4 | no | yes | - |
| astroid-t05 | kit | yes | completed | 15 | 13 | 360987 | 0.0078 | 179.5 | 1 | yes | yes | find_symbol 2, related_tests 1, search 1, repopilot:fix-issue 1 |
| astroid-t05 | vanilla | yes | completed | 9 | 7 | 175175 | 0.0051 | 62.8 | 1 | yes | yes | - |
| astroid-t06 | kit | yes | completed | 6 | 5 | 126548 | 0.0041 | 22.5 | 1 | yes | yes | search 1 |
| astroid-t06 | vanilla | yes | completed | 7 | 7 | 162261 | 0.0042 | 27.1 | 1 | yes | yes | - |
| astroid-t07 | kit | yes | completed | 8 | 6 | 157468 | 0.0045 | 39.1 | 1 | yes | yes | find_symbol 1, related_tests 1 |
| astroid-t07 | vanilla | yes | completed | 10 | 8 | 216414 | 0.006 | 111.2 | 3 | yes | yes | - |
| astroid-t11 | kit | yes | completed | 18 | 14 | 401484 | 0.009 | 120.1 | 2 | yes | yes | related_tests 1, search 1, repopilot:fix-issue 1 |
| astroid-t11 | vanilla | yes | completed | 9 | 7 | 176390 | 0.005 | 25 | 2 | yes | yes | - |
| astroid-t19 | kit | yes | completed | 15 | 12 | 425605 | 0.0136 | 52.7 | 2 | yes | yes | find_symbol 1, search 1 |
| astroid-t19 | vanilla | yes | completed | 10 | 9 | 238902 | 0.007 | 27.8 | 2 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 15 | 9.5 | 3.5 | 5 |
| api_requests | 12.5 | 7.5 | 1 | 3 |
| total_tokens | 381235.5 | 196402 | 79673 | 185812 |
| cost_usd | 0.0084 | 0.0056 | 0.0013 | 0.0027 |
| wall_time_s | 52.05 | 44.85 | 10.15 | 24.9 |
| files_read_before_first_edit | 1.5 | 2 | 0 | 0 |
