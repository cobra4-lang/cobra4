# Secrets

`secret(name)` returns a secret as a string, so that no password or key
has to be written in a program:

```cobra4
db_pass = secret("postgres/prod/password")
api_key = secret("stripe/api_key")
```

A secret that does not exist raises `SecretNotFound`.

## Backends

| Backend         | Lookup                                                                                             |
|-----------------|----------------------------------------------------------------------------------------------------|
| `env` (default) | The environment variable `COBRA4_SECRET_<UPPER_PATH>`; slashes, dashes and dots become underscores |
| `file`          | The file `<path>` in `~/.cobra4/secrets`, or the nested keys of `secrets.toml` in that directory   |

`COBRA4_SECRETS_DIR` replaces `~/.cobra4/secrets` with another directory.

Select a backend with the environment variable `COBRA4_SECRETS_BACKEND`,
or in the project's `cobra4.toml`:

```toml
[secrets]
backend = "file"
```

The environment variable wins when both are set.
