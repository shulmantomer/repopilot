# Run set `pilot-haiku` (DEV)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `708fd19960`, arm-order seed 20261011.
Dev results are reported separately and never pooled with test results.

## Resolved
- kit 4 of 4, vanilla 4 of 4.
- both: netaddr-d01, netaddr-d02, netaddr-d03, netaddr-d04; kit only: none; vanilla only: none; neither: none

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| netaddr-d01 | kit | yes | completed | 16 | 13 | 359457 | 0.0115 | 50.9 | 1 | yes | yes | find_symbol 1, related_tests 1, repopilot:fix-issue 1 |
| netaddr-d01 | vanilla | yes | completed | 4 | 3 | 69331 | 0.0058 | 27.6 | 0 | yes | yes | - |
| netaddr-d02 | kit | yes | completed | 17 | 9 | 258906 | 0.0073 | 51.6 | 1 | yes | yes | find_symbol 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| netaddr-d02 | vanilla | yes | completed | 10 | 8 | 196549 | 0.0057 | 43.4 | 1 | yes | yes | - |
| netaddr-d03 | kit | yes | completed | 20 | 13 | 463762 | 0.0128 | 65 | 2 | yes | yes | find_symbol 1, related_tests 1, search 2, repopilot:fix-issue 1 |
| netaddr-d03 | vanilla | yes | completed | 12 | 8 | 220803 | 0.0077 | 52.8 | 1 | yes | yes | - |
| netaddr-d04 | kit | yes | completed | 21 | 13 | 477304 | 0.0122 | 49.9 | 1 | yes | yes | find_symbol 1, get_conventions 1, search 1, repopilot:fix-issue 1 |
| netaddr-d04 | vanilla | yes | completed | 10 | 6 | 163015 | 0.0054 | 31.5 | 1 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 18.5 | 10 | 9.5 | 9.5 |
| api_requests | 13 | 7 | 6 | 6 |
| total_tokens | 411609.5 | 179782 | 266542.5 | 266542.5 |
| cost_usd | 0.0118 | 0.0058 | 0.0054 | 0.0054 |
| wall_time_s | 51.25 | 37.45 | 15.3 | 15.3 |
| files_read_before_first_edit | 1 | 1 | 0.5 | 0.5 |
