"""Report the orders of the customers of one country, and record the request."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

# Untrusted values reach the database only through named parameters.
QUERY = """
SELECT c.name, COUNT(*), SUM(o.total)
FROM customers AS c JOIN orders AS o ON o.customer_id = c.id
WHERE c.country = :country AND o.total >= :min_total
GROUP BY c.id
ORDER BY SUM(o.total) DESC, c.name
"""
AUDIT = "INSERT INTO audit (action, detail) VALUES (?, ?)"


def main() -> None:
    """Read the parameters, write the report, add the audit row."""
    params = json.loads(Path("params.json").read_text(encoding="utf-8"))
    country, min_total = params["country"], params["min_total"]
    # Validate the types at the boundary; a boolean is not a number here.
    if not isinstance(country, str) or type(min_total) not in (int, float):
        raise SystemExit("params.json: country must be a text, min_total a number")
    with closing(sqlite3.connect("shop.db")) as db:
        values = {"country": country, "min_total": min_total}
        rows = db.execute(QUERY, values).fetchall()
        report = [
            {"name": name, "orders": count, "sum": total} for name, count, total in rows
        ]
        Path("report.json").write_text(
            json.dumps(report, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        db.execute(AUDIT, ("report", country))
        db.commit()


if __name__ == "__main__":
    main()
