# Testora custom checker protocol

Protocol version 1 runs as a separate process. Testora passes four positional paths:

1. Input data (`input.txt`)
2. Reference answer (`answer.txt`)
3. Student output (`output.txt`)
4. Checker options JSON (`config.json`)

The checker writes exactly one JSON object to stdout and exits with code 0. The
object must contain `protocol: 1`, a `status`, a finite `score` from 0 to 1,
and an optional short string `message`:

```json
{"protocol":1,"status":"accepted","score":1.0,"message":"Kết quả hợp lệ"}
```

Allowed statuses are `accepted` (score must be 1), `wrong_answer` (score must
be 0), `partial` (any score), and `format_error` (any score). Invalid JSON,
unknown fields required by the protocol, invalid score values, nonzero exit,
timeout, or excessive stdout are reported as Checker Error. Stderr is retained
as a bounded diagnostic. The checker runs in a temporary working directory;
the process is isolated from the GUI, but OS level memory and filesystem
isolation depend on the host and are not currently enforced for custom checkers.
