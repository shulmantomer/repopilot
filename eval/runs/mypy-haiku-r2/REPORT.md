# Run set `mypy-haiku-r2` (TEST)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `8aa6b97971`, arm-order seed 20261104.

## Resolved
- kit 2 of 6, vanilla 4 of 6.
- both: mypy-t06, mypy-t22; kit only: none; vanilla only: mypy-t09, mypy-t13; neither: mypy-t04, mypy-t08

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mypy-t04 | kit | no | completed | 32 | 18 | 777885 | 0.0198 | 74.6 | 7 | yes | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| mypy-t04 | vanilla | no | completed | 14 | 8 | 282615 | 0.0122 | 47.5 | 6 | yes | yes | - |
| mypy-t06 | kit | yes | completed | 17 | 15 | 474412 | 0.0117 | 44.4 | 1 | yes | yes | find_symbol 1, search 2, repopilot:fix-issue 1 |
| mypy-t06 | vanilla | yes | completed | 8 | 8 | 198918 | 0.0058 | 33.8 | 0 | yes | yes | - |
| mypy-t08 | kit | no | completed | 14 | 10 | 334448 | 0.0107 | 42.9 | 1 | no | yes | find_symbol 1, search 1, repopilot:fix-issue 1 |
| mypy-t08 | vanilla | no | completed | 10 | 9 | 253728 | 0.0083 | 34.2 | 1 | no | yes | - |
| mypy-t09 | kit | no | completed | 11 | 7 | 192808 | 0.0059 | 22.5 | 1 | - | yes | find_symbol 1, search 2, repopilot:fix-issue 1 |
| mypy-t09 | vanilla | yes | completed | 16 | 13 | 387359 | 0.0113 | 42.8 | 1 | yes | yes | - |
| mypy-t13 | kit | no | completed | 19 | 15 | 490110 | 0.0122 | 41.3 | 3 | - | yes | find_symbol 3, search 4, repopilot:fix-issue 1 |
| mypy-t13 | vanilla | yes | completed | 33 | 26 | 1280284 | 0.0325 | 132.5 | 5 | yes | yes | - |
| mypy-t22 | kit | yes | completed | 15 | 9 | 263812 | 0.0088 | 34.9 | 1 | yes | yes | search 1, repopilot:fix-issue 1 |
| mypy-t22 | vanilla | yes | completed | 18 | 15 | 546178 | 0.0149 | 53.5 | 1 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 16 | 15 | 0.5 | 3 |
| api_requests | 12.5 | 11 | -2.5 | 0.5 |
| total_tokens | 404430 | 334987 | -56915.5 | -3436 |
| cost_usd | 0.0112 | 0.0118 | -0.0014 | -0.0001 |
| wall_time_s | 42.1 | 45.15 | -4.95 | -4 |
| files_read_before_first_edit | 1 | 1 | 0 | 0.5 |
