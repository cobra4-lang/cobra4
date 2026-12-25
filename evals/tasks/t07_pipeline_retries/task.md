# Invoice from unreliable endpoints

Write `{{SOLUTION_FILE}}`, a program that reads three endpoints of an HTTP API
and writes an invoice in euros. It is started with `{{RUN}}` and runs once. A run
that takes more than 20 seconds, counted from its start, fails.

The environment variable `API_URL` holds the address of the API, without a
slash at the end (for example `http://127.0.0.1:8080`). The API runs only while
your program is checked. The files in `samples/` are answers of the API, there
to show their shape; the data your program is checked with is different.

## The API

Requests are `GET`, answers JSON in UTF-8. A request that succeeds has status
200. `/orders` and `/discounts` can fail: status 503, `{"error": "try again"}`.

- `/rates` never fails. It answers how much of each currency one euro buys:
  `{"EUR": 1, "USD": 1.25, "GBP": 0.8}`.
- `/orders` answers a list of one or more orders. Ids are unique texts, amounts
  are above zero and every currency is in `/rates`:
  `[{"id": "B-7", "amount": 100, "currency": "USD"},
  {"id": "A-2", "amount": 9.99, "currency": "EUR"}]`.
- `/discounts` answers the discount of some orders, in percent (0 to 100, not
  always a whole number), by order id:
  `{"B-7": 15}`. An order that is not there has no discount. The object can be
  empty, and can name orders that are not in `/orders`: ignore those.

## Attempts

Repeat a request only after it failed, and stop at the first success: once an
endpoint, `/rates` included, has answered with status 200, do not ask it again.

- `/orders`: at most 4 attempts in total, the first one and up to 3 retries. If
  all 4 fail, write no `invoice.json` and end with an exit status other than 0.
- `/discounts`: at most 3 attempts in total, the first one and up to 2 retries.
  If all 3 fail, go on without discounts.

Use all these attempts before giving up. Pauses between attempts are allowed and
should be short: a fraction of a second is enough. The three endpoints may be
requested in any order.

## The invoice

Write `invoice.json`, in UTF-8, in the working directory, and end with exit
status 0. It is an object with exactly these keys:

- `orders`: a list with `{"id", "eur"}` for every order, in the order in which
  `/orders` gave them. `eur` is the amount divided by the rate of its currency,
  less the discount, rounded to two decimals only at the end. An order that
  costs nothing after its discount stays in the list. No exact result is halfway
  between two cents;
- `total_eur`: the sum of the rounded `eur` values, with two decimals;
- `discounts`: `"applied"` if `/discounts` succeeded, even with an empty object,
  otherwise `"unavailable"`.

Numbers are compared with a tolerance of 0.001, so they have to be rounded.

## Example

With the answers above, 100 / 1.25 = 80, less 15 percent, is 68:

    {"orders": [{"id": "B-7", "eur": 68.0}, {"id": "A-2", "eur": 9.99}],
     "total_eur": 77.99, "discounts": "applied"}

Your program is checked on other data of the same shape.
