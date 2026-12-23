# Inventory from a paginated API

Write `{{SOLUTION_FILE}}`, a program that reads a catalogue from an HTTP API
and writes two reports. It is started with `{{RUN}}`, runs once and ends with
exit status 0. A run that takes more than 10 seconds fails.

The environment variable `API_URL` holds the address of the API, without a
slash at the end (for example `http://127.0.0.1:8080`). The API runs only while
your program is checked. The files in `samples/` are answers of the API, there
to show their shape; the data your program is checked with is different.

## The API

Every request is a `GET`; every answer is JSON in UTF-8. The status is always 200
or 404, as described here.

`/items?page=N` answers status 200 with one page of the catalogue:

    {"items": [{"id": 12, "name": "Tè verde", "price": 3.5},
               {"id": 9, "name": "Mug", "price": 8.25}], "next_page": 2}

- Pages are numbered from 1, and `page` is required. `next_page` is the number
  of the next page, or `null` on the last one.
- The number of pages varies, and there may be only one. A page can hold any
  number of items, even none: only `next_page` tells which page is the last.
- `id` is an integer, unique in the catalogue; two items can have the same name.
  Items come in no special order. `price` has at most two decimals.
- A page that does not exist answers 404 `{"error": "no such page"}`.

`/items/<id>/stock`, for example `/items/12/stock`, answers status 200 with
`{"id": 12, "stock": 4}`, where `stock` is an integer, zero or more. Items
without a stock record answer 404 `{"error": "no stock record"}`: not a failure.

## What to do

Read every page, then the stock of every item. Request page 1, and any other
page only when a `next_page` gave its number: never a page after the last one.

Write two JSON files in UTF-8 in the working directory:

- `inventory.json`: a list with one object per item, sorted by `id` as a
  number, ascending. The keys are exactly `id`, `name`, `price` and `stock`;
  `stock` is `null` for an item without a stock record.
- `summary.json`: an object with exactly these keys:
  - `items`: the number of items;
  - `in_stock`: the number of items whose stock is above zero;
  - `stock_value`: the sum of price times stock over the items that have a
    stock record.

Numbers are compared with a tolerance of 0.005.

## Example

If the page above is followed by a last page without items, item 12 has a stock
of 4 and item 9 has no stock record, then `inventory.json` holds

    [{"id": 9, "name": "Mug", "price": 8.25, "stock": null},
     {"id": 12, "name": "Tè verde", "price": 3.5, "stock": 4}]

and `summary.json` holds `{"items": 2, "in_stock": 1, "stock_value": 14.0}`.

Your program is checked on other data of the same shape.
