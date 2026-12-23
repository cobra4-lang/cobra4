# Exam baseline-0.6.2

Model: sonnet. Runs: 24.

| Task | Kind | cobra4 solved | cobra4 runs | cobra4 tokens | Python solved | Python runs | Python tokens |
| --- | --- | --- | --- | --- | --- | --- | --- |
| t01_sales_report | home | yes | 1/1 | 444 | yes | 1/1 | 310 |
| t02_api_client | home | yes | 1/1 | 334 | yes | 1/1 | 527 |
| t03_http_service | home | yes | 1/1 | 569 | yes | 1/1 | 1277 |
| t04_scheduled_job | home | yes | 1/1 | 403 | yes | 1/1 | 578 |
| t05_job_queue | home | yes | 1/1 | 542 | yes | 1/1 | 954 |
| t06_parallel_fetch | home | yes | 1/1 | 259 | yes | 1/1 | 447 |
| t07_pipeline_retries | home | yes | 1/1 | 428 | yes | 1/1 | 538 |
| t08_sqlite_report | home | yes | 1/1 | 368 | yes | 1/1 | 342 |
| t09_validate_records | home | yes | 1/1 | 546 | yes | 1/1 | 409 |
| t10_shapes | control | yes | 1/1 | 640 | yes | 1/1 | 601 |
| t11_cli_tool | control | yes | 1/1 | 466 | yes | 1/1 | 477 |
| t12_log_digest | control | yes | 1/1 | 444 | yes | 1/1 | 375 |

Tokens are the median over the runs that passed.

## Totals

- Tasks solved, of 12: cobra4 12, Python 12.
- Tokens over the 9 home tasks solved and measured in both arms: cobra4 3893, Python 5382.
- Solved in both arms but not measured: none.
- Corrections over the runs that count: cobra4 6, Python 0.

## Gate

1. Failed cobra4 runs attributable to cobra4: 0, not triaged: 0 (wanted: 0 and 0): met.
2. Tasks solved in cobra4: 12 (wanted: 11 of 12): met.
3. cobra4 solutions of the home tasks against the Python ones: smaller.

## Failed runs

None.

Read this with `notes.md`, beside it: how the exam was run, and what these figures cannot say.
