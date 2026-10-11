# Run set `test-haiku-r3` (TEST)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `bafc4de3b0`, arm-order seed 20261010.

## Resolved
- kit 9 of 9, vanilla 8 of 9.
- both: netaddr-t02, netaddr-t03, netaddr-t04, netaddr-t06, netaddr-t07, netaddr-t08, netaddr-t09, netaddr-t10; kit only: netaddr-t05; vanilla only: none; neither: none

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| netaddr-t02 | kit | yes | completed | 14 | 8 | 228251 | 0.0063 | 43 | 3 | yes | yes | search 1, repopilot:fix-issue 1 |
| netaddr-t02 | vanilla | yes | completed | 13 | 9 | 239728 | 0.0066 | 37.5 | 2 | yes | yes | - |
| netaddr-t03 | kit | yes | completed | 13 | 10 | 284336 | 0.0064 | 31.4 | 1 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t03 | vanilla | yes | completed | 5 | 4 | 92532 | 0.0025 | 17.8 | 1 | yes | yes | - |
| netaddr-t04 | kit | yes | completed | 15 | 9 | 257716 | 0.0067 | 34.5 | 1 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t04 | vanilla | yes | completed | 4 | 4 | 97712 | 0.003 | 22.3 | 0 | yes | yes | - |
| netaddr-t05 | kit | yes | completed | 14 | 10 | 286531 | 0.0073 | 36.7 | 2 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| netaddr-t05 | vanilla | no | completed | 10 | 9 | 227236 | 0.0057 | 161.1 | 1 | yes | no | - |
| netaddr-t06 | kit | yes | completed | 12 | 7 | 202171 | 0.0069 | 34.7 | 3 | yes | yes | find_symbol 1 |
| netaddr-t06 | vanilla | yes | completed | 10 | 6 | 178272 | 0.0069 | 27.4 | 1 | yes | yes | - |
| netaddr-t07 | kit | yes | completed | 14 | 10 | 299531 | 0.0076 | 33.9 | 1 | yes | yes | find_symbol 2, related_tests 1, repopilot:fix-issue 1 |
| netaddr-t07 | vanilla | yes | completed | 7 | 6 | 153840 | 0.0048 | 22.8 | 1 | yes | yes | - |
| netaddr-t08 | kit | yes | completed | 15 | 11 | 330260 | 0.008 | 32.2 | 1 | yes | yes | find_symbol 1, related_tests 1, search 2, repopilot:fix-issue 1 |
| netaddr-t08 | vanilla | yes | completed | 6 | 6 | 141599 | 0.0035 | 20.7 | 1 | yes | yes | - |
| netaddr-t09 | kit | yes | completed | 13 | 9 | 264621 | 0.0069 | 30.3 | 2 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| netaddr-t09 | vanilla | yes | completed | 6 | 4 | 109880 | 0.0044 | 20 | 2 | yes | yes | - |
| netaddr-t10 | kit | yes | completed | 28 | 17 | 608268 | 0.015 | 58.8 | 2 | yes | yes | find_symbol 3, get_conventions 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-t10 | vanilla | yes | completed | 14 | 10 | 285378 | 0.0083 | 35.2 | 2 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 14 | 7 | 7 | 7.5 |
| api_requests | 10 | 6 | 5 | 5 |
| total_tokens | 284336 | 153840 | 154741 | 157372.5 |
| cost_usd | 0.0069 | 0.0048 | 0.0028 | 0.0032 |
| wall_time_s | 34.5 | 22.8 | 11.1 | 11.3 |
| files_read_before_first_edit | 2 | 1 | 0 | 0 |
