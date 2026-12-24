# Environment variables

| Var                              | Effect                                                                                  |
|----------------------------------|-----------------------------------------------------------------------------------------|
| `COBRA4_TRACE_DISPATCH=1`        | Log every `SmartFn` resolution to stderr.                                               |
| `COBRA4_HTTP_BIND=0.0.0.0`       | Override daemon HTTP bind (default `127.0.0.1`).                                        |
| `COBRA4_LOG_FORMAT=json`         | Switch `log()` from `key=value` to JSON-line.                                           |
| `COBRA4_SECRETS_BACKEND`         | `env` \| `file`.                                                                        |
| `COBRA4_SECRETS_DIR`             | Override the file-backend root (default `~/.cobra4/secrets/`).                          |
| `COBRA4_SECRET_<UPPER_PATH>`     | With backend `env`: lookup destination for `secret("foo/bar")` (slashes → underscores). |
| `COBRA4_QUEUE_BACKEND`           | `memory` \| `file`.                                                                     |
| `COBRA4_FILE_QUEUE_DIR`          | Where the `FileQueue` stores events (default `~/.cobra4/queues/`).                      |
| `COBRA4_SQL_URL`                 | Default SQLAlchemy URL for the `sql` plugin.                                            |
