# Run set `mypy-haiku-r3` (TEST)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `8aa6b97971`, arm-order seed 20261104.

## Resolved
- kit 5 of 6, vanilla 5 of 6.
- both: mypy-t06, mypy-t08, mypy-t09, mypy-t22; kit only: mypy-t04; vanilla only: mypy-t13; neither: none

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mypy-t04 | kit | yes | completed | 42 | 32 | 1627878 | 0.0347 | 848.3 | 4 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| mypy-t04 | vanilla | no | completed | 40 | 27 | 1554901 | 0.0426 | 169.4 | 13 | yes | yes | - |
| mypy-t06 | kit | yes | completed | 10 | 8 | 219037 | 0.0063 | 27.5 | 1 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| mypy-t06 | vanilla | yes | completed | 21 | 19 | 688470 | 0.0181 | 64.7 | 4 | yes | yes | - |
| mypy-t08 | kit | yes | completed | 23 | 19 | 656328 | 0.0154 | 51.2 | 3 | yes | yes | find_symbol 4, related_tests 1, search 4, repopilot:fix-issue 1 |
| mypy-t08 | vanilla | yes | completed | 14 | 14 | 441185 | 0.0124 | 47.9 | 3 | yes | yes | - |
| mypy-t09 | kit | yes | completed | 27 | 18 | 685046 | 0.0185 | 742.7 | 1 | yes | yes | search 2, repopilot:fix-issue 1 |
| mypy-t09 | vanilla | yes | completed | 17 | 14 | 421700 | 0.0122 | 61.8 | 1 | yes | yes | - |
| mypy-t13 | kit | no | completed | 14 | 11 | 361508 | 0.011 | 46.4 | 2 | - | yes | find_symbol 2, search 2, repopilot:fix-issue 1 |
| mypy-t13 | vanilla | yes | completed | 34 | 32 | 1312651 | 0.0314 | 121.3 | 4 | yes | yes | - |
| mypy-t22 | kit | yes | completed | 30 | 22 | 890202 | 0.0204 | 72.1 | 1 | yes | yes | find_symbol 1, search 2, repopilot:fix-issue 1 |
| mypy-t22 | vanilla | yes | completed | 11 | 8 | 203416 | 0.0065 | 36.2 | 1 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 25 | 19 | 5.5 | 9.5 |
| api_requests | 18.5 | 16.5 | 4.5 | 4.5 |
| total_tokens | 670687 | 564827.5 | 144060 | 239244.5 |
| cost_usd | 0.017 | 0.0152 | -0.0024 | 0.0046 |
| wall_time_s | 61.65 | 63.25 | 19.6 | 19.6 |
| files_read_before_first_edit | 1.5 | 3.5 | -1 | 0 |
