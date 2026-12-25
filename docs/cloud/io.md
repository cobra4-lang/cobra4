# Smart `read` and `save`

```cobra4
users = read("./users.csv")                       # → list[dict]
config = read("https://example.com/config.json")  # → dict (auto from Content-Type)

save(users, "./users.json")
```

## Built-in handlers

| Source                                              | Output                       |
|-----------------------------------------------------|------------------------------|
| `*.csv` (file or HTTP `text/csv`)                   | `list[dict]`                 |
| `*.json` (file or HTTP `application/json`)          | `dict` or `list`             |
| `*.jsonl`                                           | `list[Any]`                  |
| `*.txt`, `*.md`, anything else local                | `str`                        |

## Atomicity

`save()` is **atomic**: it writes to a temp file in the target's
directory, fsyncs, then `os.replace()`s into place. A crash mid-write
leaves either the old file or the new file — never a half-written one.

## Adding your own

See [Smart dispatch](../language/smart-dispatch.md#extending-a-built-in).
