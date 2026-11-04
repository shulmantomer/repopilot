# Run set `astroid-haiku-r2` (TEST)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `94ce3b1570`, arm-order seed 20261104.

## Resolved
- kit 6 of 6, vanilla 6 of 6.
- both: astroid-t04, astroid-t05, astroid-t06, astroid-t07, astroid-t11, astroid-t19; kit only: none; vanilla only: none; neither: none

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| astroid-t04 | kit | yes | completed | 12 | 10 | 292955 | 0.0084 | 28.5 | 3 | yes | yes | search 3 |
| astroid-t04 | vanilla | yes | completed | 9 | 7 | 191445 | 0.0064 | 28.2 | 2 | yes | yes | - |
| astroid-t05 | kit | yes | completed | 11 | 10 | 275809 | 0.0068 | 47.8 | 1 | yes | yes | related_tests 1 |
| astroid-t05 | vanilla | yes | completed | 7 | 6 | 139013 | 0.004 | 32.7 | 1 | yes | yes | - |
| astroid-t06 | kit | yes | completed | 8 | 6 | 156585 | 0.0049 | 24.5 | 1 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| astroid-t06 | vanilla | yes | completed | 7 | 6 | 136837 | 0.004 | 26.9 | 1 | yes | yes | - |
| astroid-t07 | kit | yes | completed | 14 | 12 | 385095 | 0.0103 | 28.2 | 2 | yes | yes | search 1, repopilot:fix-issue 1 |
| astroid-t07 | vanilla | yes | completed | 7 | 6 | 150611 | 0.0051 | 108.1 | 1 | yes | yes | - |
| astroid-t11 | kit | yes | completed | 18 | 12 | 339435 | 0.0086 | 129.2 | 2 | yes | yes | find_symbol 2, related_tests 1, search 1, repopilot:fix-issue 1 |
| astroid-t11 | vanilla | yes | completed | 12 | 12 | 294409 | 0.0064 | 123.1 | 1 | yes | yes | - |
| astroid-t19 | kit | yes | completed | 20 | 18 | 704942 | 0.0176 | 67.9 | 3 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| astroid-t19 | vanilla | yes | completed | 20 | 17 | 564582 | 0.0157 | 64.4 | 5 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 13 | 8 | 3.5 | 3.5 |
| api_requests | 11 | 6.5 | 2 | 2 |
| total_tokens | 316195 | 171028 | 119153 | 119153 |
| cost_usd | 0.0085 | 0.0058 | 0.0021 | 0.0021 |
| wall_time_s | 38.15 | 48.55 | 1.9 | 1.9 |
| files_read_before_first_edit | 2 | 1 | 0.5 | 0.5 |
