# Run set `test-haiku` (TEST)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `c94c6710ff`, arm-order seed 20261010.

## Resolved
- kit 9 of 9, vanilla 8 of 9.
- both: netaddr-t03, netaddr-t04, netaddr-t05, netaddr-t06, netaddr-t07, netaddr-t08, netaddr-t09, netaddr-t10; kit only: netaddr-t02; vanilla only: none; neither: none

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| netaddr-t02 | kit | yes | completed | 18 | 10 | 294805 | 0.0083 | 40.7 | 3 | yes | yes | find_symbol 2, search 1, repopilot:fix-issue 1 |
| netaddr-t02 | vanilla | no | completed | 10 | 9 | 236365 | 0.0067 | 32.6 | 1 | no | yes | - |
| netaddr-t03 | kit | yes | completed | 9 | 7 | 186261 | 0.0047 | 24.6 | 1 | yes | yes | find_symbol 1, related_tests 1 |
| netaddr-t03 | vanilla | yes | completed | 6 | 4 | 92222 | 0.0029 | 18.7 | 1 | yes | yes | - |
| netaddr-t04 | kit | yes | completed | 12 | 9 | 241780 | 0.0062 | 31.5 | 1 | yes | yes | related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t04 | vanilla | yes | completed | 6 | 5 | 114573 | 0.0031 | 21.6 | 1 | yes | yes | - |
| netaddr-t05 | kit | yes | completed | 13 | 9 | 265875 | 0.008 | 42.4 | 2 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| netaddr-t05 | vanilla | yes | completed | 5 | 5 | 117380 | 0.0036 | 24.4 | 1 | yes | yes | - |
| netaddr-t06 | kit | yes | completed | 12 | 6 | 188939 | 0.0088 | 44.8 | 2 | yes | yes | find_symbol 1, related_tests 1 |
| netaddr-t06 | vanilla | yes | completed | 8 | 7 | 201991 | 0.0077 | 39.2 | 1 | yes | yes | - |
| netaddr-t07 | kit | yes | completed | 16 | 11 | 310770 | 0.0078 | 46.9 | 2 | yes | yes | find_symbol 3, repopilot:fix-issue 1 |
| netaddr-t07 | vanilla | yes | completed | 11 | 9 | 225943 | 0.006 | 33.6 | 3 | yes | yes | - |
| netaddr-t08 | kit | yes | completed | 16 | 11 | 346015 | 0.0084 | 38.9 | 1 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t08 | vanilla | yes | completed | 7 | 7 | 163632 | 0.0038 | 24.9 | 1 | yes | yes | - |
| netaddr-t09 | kit | yes | completed | 14 | 10 | 305874 | 0.008 | 35.2 | 2 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t09 | vanilla | yes | completed | 7 | 5 | 128127 | 0.0042 | 23.4 | 2 | yes | yes | - |
| netaddr-t10 | kit | yes | completed | 25 | 14 | 529251 | 0.0139 | 69.1 | 3 | yes | yes | find_symbol 3, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t10 | vanilla | yes | completed | 11 | 6 | 182623 | 0.0074 | 37.9 | 2 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 14 | 7 | 7 | 6.5 |
| api_requests | 10 | 6 | 4 | 4 |
| total_tokens | 294805 | 163632 | 127207 | 137851 |
| cost_usd | 0.008 | 0.0042 | 0.0031 | 0.0034 |
| wall_time_s | 40.7 | 24.9 | 11.8 | 12.55 |
| files_read_before_first_edit | 2 | 1 | 0 | 0 |
