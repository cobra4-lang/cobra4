# Secrets

```cobra4
db_pass = secret("postgres/prod/password")
api_key = secret("stripe/api_key")
```

Backends, selected via `COBRA4_SECRETS_BACKEND`:

| Backend          | Lookup                                                       |
|------------------|--------------------------------------------------------------|
| `env` (default)  | `COBRA4_SECRET_<UPPER_PATH>` (slashes → underscores)         |
| `file`           | `~/.cobra4/secrets/<path>` or `secrets.toml`                 |
| `vault`          | HashiCorp Vault KV v2 (`pip install hvac`, `VAULT_*` env)    |
| `aws-sm`         | AWS Secrets Manager (`cobra4[aws]`)                          |
| `gcp-sm`         | GCP Secret Manager (`google-cloud-secret-manager`, ADC)      |
