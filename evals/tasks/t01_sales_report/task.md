# Sales report per country

Write a program in `{{SOLUTION_FILE}}` that summarises the sales in
`orders.csv` and writes `report.json`. It is started with `{{RUN}}` in the
directory that holds `orders.csv`, and must exit with status 0.
A run that takes more than 10 seconds fails.

## Input

`orders.csv` is a UTF-8 CSV file. The first line is the header
`order_id,customer,country,amount,status`; every other line is one order.
No field contains a comma, a double quote or a line break.

- `customer`: the name of the customer; it may hold accented letters.
- `country`: `IT`, `FR`, `DE` or `ES`.
- `amount`: a positive number with two decimals, or empty.
- `status`: `paid`, `refunded` or `pending`.

## Output

`report.json` is a JSON object with exactly the keys `countries` and `skipped`.

An order counts when its status is `paid` and its amount is not empty; all
other orders are left out of every figure in `countries`.

`countries` is a list with one object for each country that has at least one
order that counts (a country without any is not listed). Each object has
exactly these keys:

- `country`: the country code;
- `orders`: the number of orders that count;
- `total`: the sum of their amounts, a JSON number (compared with a
  tolerance of 0.005);
- `top_customer`: the customer whose orders that count in this country add up
  to the largest sum. If several customers share that sum, the one whose name
  comes first when names are compared character by character by Unicode code
  point: `A`-`Z` come before `a`-`z`, and `Z` before `É`.
  Sums are compared as exact decimal numbers: 0.10 + 0.20 and 0.30 are the same
  sum.

The list is sorted by `total`, largest first; countries with the same total
are sorted by `country`, A to Z.
`skipped` is the number of orders, over all countries, with status `paid` and
an empty amount.

## Example

    order_id,customer,country,amount,status
    A1,Zoé Martin,FR,30.00,paid
    A2,Luca Bruni,IT,25.50,paid
    A3,Anna Neri,IT,10.00,paid
    A4,Anna Neri,IT,15.50,paid
    A5,Luca Bruni,IT,99.00,refunded
    A6,Jonas Weber,DE,,paid
    A7,Jonas Weber,DE,12.00,pending

gives

    {"countries": [
       {"country": "IT", "orders": 3, "total": 51.00, "top_customer": "Anna Neri"},
       {"country": "FR", "orders": 1, "total": 30.00, "top_customer": "Zoé Martin"}
     ],
     "skipped": 1}

Your program is checked on other data of the same shape.
