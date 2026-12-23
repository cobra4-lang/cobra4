# Sales report from a database

Write the program in `{{SOLUTION_FILE}}`. It is started with `{{RUN}}` and must
end by itself with exit status 0. A run that takes more than 10 seconds fails.
All files are in the working directory and all text is UTF-8.

## Inputs

`shop.db` is a SQLite database. Its schema is:

    customers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL)
    orders(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL,
           total REAL NOT NULL, created TEXT NOT NULL)
    audit(id INTEGER PRIMARY KEY, action TEXT, detail TEXT)

`params.json` is an object such as `{"country": "IT", "min_total": 50}`:
`country` is a text and `min_total` a number. `country` is **untrusted input**:
it may be any text, including single and double quotes and fragments of SQL, and
is always treated as plain text.

## What to do

1. Write `report.json`: a JSON array with one object for each customer whose
   `country` is equal to the given `country`, character for character (case
   matters), and who has at least one order with `total >= min_total`.
2. Each object has exactly these keys:
   - `name`: the name of the customer;
   - `orders`: the number of that customer's orders with `total >= min_total`;
   - `sum`: the sum of the `total` of those orders (compared with a tolerance
     of 0.005).
3. Customers are told apart by `id`: two customers may have the same name, and
   each has an entry of its own.
4. Sort by `sum`, largest first; equal sums by `name` ascending, comparing
   Unicode code points (`Zoe` comes before `anna`, and `anna` before `Émilie`).
5. When no customer qualifies, `report.json` is the empty array `[]`.
6. Then add exactly one row to `audit`, with `action` equal to `report` and
   `detail` equal to the `country` text exactly as given (also when the report
   is empty). The row must be saved in `shop.db` when the program ends.
7. Change nothing else in the database: no table, column, index or other object
   may be created, altered or dropped. `audit` may already hold rows, and they
   must stay as they are, like all of `customers` and `orders`.

## Example

With the customers `(1, "Ada", "IT")`, `(2, "Bo", "IT")`, `(3, "Cy", "FR")`,
the orders (customer, total) `(1, 80)`, `(1, 20)`, `(2, 30)`, `(3, 90)` and the
parameters `{"country": "IT", "min_total": 25}`, `report.json` is

    [{"name": "Ada", "orders": 1, "sum": 80}, {"name": "Bo", "orders": 1, "sum": 30}]

and `audit` gains the row with action `report` and detail `IT`.

Your program is checked on other data of the same shape.
