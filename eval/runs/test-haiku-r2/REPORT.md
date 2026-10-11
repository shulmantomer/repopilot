# Run set `test-haiku-r2` (TEST)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `92d25cebe8`, arm-order seed 20261010.

## Resolved
- kit 9 of 9, vanilla 8 of 9.
- both: netaddr-t02, netaddr-t03, netaddr-t04, netaddr-t06, netaddr-t07, netaddr-t08, netaddr-t09, netaddr-t10; kit only: netaddr-t05; vanilla only: none; neither: none

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| netaddr-t02 | kit | yes | completed | 22 | 15 | 486371 | 0.0145 | 43.3 | 1 | yes | yes | find_symbol 2, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t02 | vanilla | yes | completed | 13 | 8 | 201197 | 0.009 | 36.2 | 2 | yes | yes | - |
| netaddr-t03 | kit | yes | completed | 10 | 8 | 210243 | 0.0049 | 28.3 | 1 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| netaddr-t03 | vanilla | yes | completed | 5 | 4 | 92339 | 0.0027 | 20.4 | 1 | yes | yes | - |
| netaddr-t04 | kit | yes | completed | 14 | 10 | 283194 | 0.0071 | 36.5 | 1 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t04 | vanilla | yes | completed | 5 | 5 | 123871 | 0.0037 | 17.9 | 1 | yes | yes | - |
| netaddr-t05 | kit | yes | completed | 12 | 8 | 222848 | 0.0064 | 28.8 | 2 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| netaddr-t05 | vanilla | no | completed | 9 | 9 | 220349 | 0.0055 | 156.6 | 1 | yes | no | - |
| netaddr-t06 | kit | yes | completed | 16 | 9 | 268802 | 0.008 | 32.2 | 2 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t06 | vanilla | yes | completed | 13 | 9 | 251632 | 0.0077 | 37 | 3 | yes | yes | - |
| netaddr-t07 | kit | yes | completed | 14 | 11 | 341084 | 0.0086 | 45.3 | 1 | yes | yes | find_symbol 2, related_tests 1, repopilot:fix-issue 1 |
| netaddr-t07 | vanilla | yes | completed | 8 | 6 | 155662 | 0.0053 | 23.3 | 2 | yes | yes | - |
| netaddr-t08 | kit | yes | completed | 16 | 13 | 405453 | 0.0092 | 36.5 | 1 | yes | yes | find_symbol 2, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t08 | vanilla | yes | completed | 5 | 5 | 118686 | 0.0035 | 19.4 | 1 | yes | yes | - |
| netaddr-t09 | kit | yes | completed | 13 | 10 | 309060 | 0.008 | 34.8 | 1 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t09 | vanilla | yes | completed | 8 | 5 | 125917 | 0.0043 | 21 | 2 | yes | yes | - |
| netaddr-t10 | kit | yes | completed | 15 | 11 | 365280 | 0.0107 | 47.9 | 2 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t10 | vanilla | yes | completed | 11 | 9 | 245925 | 0.0076 | 34.1 | 1 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 14 | 8 | 5 | 5.5 |
| api_requests | 10 | 6 | 5 | 5 |
| total_tokens | 309060 | 155662 | 159323 | 171233 |
| cost_usd | 0.008 | 0.0053 | 0.0033 | 0.0034 |
| wall_time_s | 36.5 | 23.3 | 13.8 | 13.8 |
| files_read_before_first_edit | 1 | 1 | 0 | -0.5 |
