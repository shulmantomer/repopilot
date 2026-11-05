# Run set `mypy-haiku-r1` (TEST)

Model `claude-haiku-5-5`, 2.1.283 (Claude Code), kit `8aa6b97971`, arm-order seed 20261104.

## Resolved
- kit 3 of 6, vanilla 6 of 6.
- both: mypy-t06, mypy-t09, mypy-t22; kit only: none; vanilla only: mypy-t04, mypy-t08, mypy-t13; neither: none

## Runs
| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) | Files read before first edit | First edit in fix files | Audit ok | Kit usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mypy-t04 | kit | no | completed | 17 | 9 | 319422 | 0.012 | 45.8 | 4 | yes | yes | find_symbol 1, search 2, repopilot:fix-issue 1 |
| mypy-t04 | vanilla | yes | completed | 29 | 21 | 954994 | 0.0291 | 87 | 9 | yes | yes | - |
| mypy-t06 | kit | yes | completed | 15 | 10 | 308191 | 0.0091 | 51.2 | 1 | yes | yes | get_conventions 1, related_tests 1, search 1, repopilot:fix-issue 1 |
| mypy-t06 | vanilla | yes | completed | 9 | 9 | 260410 | 0.0085 | 35.5 | 2 | yes | yes | - |
| mypy-t08 | kit | no | completed | 14 | 12 | 378666 | 0.0111 | 44.8 | 2 | - | yes | find_symbol 1, search 2, repopilot:fix-issue 1 |
| mypy-t08 | vanilla | yes | completed | 12 | 11 | 336987 | 0.0103 | 53 | 3 | yes | yes | - |
| mypy-t09 | kit | yes | completed | 26 | 20 | 761006 | 0.0194 | 67.6 | 1 | yes | yes | search 2, repopilot:fix-issue 1 |
| mypy-t09 | vanilla | yes | completed | 18 | 16 | 478875 | 0.0126 | 45.5 | 1 | yes | yes | - |
| mypy-t13 | kit | no | completed | 15 | 10 | 292219 | 0.0082 | 36.8 | 2 | - | yes | search 2, repopilot:fix-issue 1 |
| mypy-t13 | vanilla | yes | completed | 23 | 18 | 706776 | 0.0212 | 82.2 | 3 | yes | yes | - |
| mypy-t22 | kit | yes | completed | 23 | 18 | 709012 | 0.0183 | 68.2 | 1 | yes | yes | related_tests 1, search 2, repopilot:fix-issue 1 |
| mypy-t22 | vanilla | yes | completed | 26 | 22 | 779943 | 0.0192 | 99.7 | 1 | yes | yes | - |

## Medians and differences (kit minus vanilla)
| Metric | kit median | vanilla median | median difference | both resolved |
|---|---|---|---|---|
| turns | 16 | 20.5 | -0.5 | 6 |
| api_requests | 11 | 17 | -1.5 | 1 |
| total_tokens | 349044 | 592825.5 | -14626 | 47781 |
| cost_usd | 0.0116 | 0.0159 | -0.0001 | 0.0006 |
| wall_time_s | 48.5 | 67.6 | -19.85 | 15.7 |
| files_read_before_first_edit | 1.5 | 2.5 | -1 | 0 |
