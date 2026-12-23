# Shapes

Write the program in `{{SOLUTION_FILE}}`, started with `{{RUN}}`. It reads
`commands.txt` in the working directory, writes `shapes.json` there (both UTF-8)
and ends with exit status 0, also when the input has error lines. A run that
takes more than 10 seconds fails.

## Input

Lines are numbered from 1, and every line counts. A line that holds only spaces
is ignored, and so is a line whose first character other than a space is `#`
(a `#` anywhere else does not start a comment). Any other line is a command:
words separated by one or more spaces (leading and trailing spaces do not count).

- `circle R` (R is the radius)
- `rect W H`
- `square S`
- `triangle A B C` (the three sides)
- `scale F` sets the factor to F; it replaces the previous factor. The factor
  starts at 1 and multiplies every size of the shapes on the following lines.

A number is digits (`0` to `9`), optionally followed by a point and more digits (`4`,
`2.50`), and must be greater than zero. Nothing else is a number: `-3`, `+3`,
`.5`, `3.`, `1e3` and `nan` are not.

A command line is an **error line** when the first word is not one of the five
above (they are lower case), when it has the wrong number of words after it,
when one of them is not a number as defined above, or when it is a `triangle`
in which some side is not strictly shorter than the sum of the other two. An
error line adds no shape; a wrong `scale` line leaves the factor unchanged.

## Output

`shapes.json` is one object with exactly these keys:

- `shapes`: an array in file order of `{"line", "kind", "area", "perimeter"}`;
  `kind` is the first word of the line. `scale` lines are not shapes.
- `errors`: an array in file order of `{"line", "text"}`; `text` is the line as
  written with leading and trailing spaces removed (inner spaces unchanged).
- `total_area`: the sum of the areas of the shapes, added before any rounding;
  0 when there is no shape.
- `largest`: the string `<kind> at line <n>` for the shape with the greatest
  area, the first such line when several are equally great; `null` when there
  is no shape. Areas are compared as computed, before any rounding.

`area`, `perimeter` and `total_area` are numbers, compared with a tolerance of
0.002: three decimals are enough.
Formulas, with sizes already multiplied by the factor: circle area `pi*R*R` and
perimeter `2*pi*R` (pi = 3.14159265...); triangle area by Heron's
formula `sqrt(s*(s-A)*(s-B)*(s-C))` with `s = (A+B+C)/2`.

## Example

For the five lines `# demo`, `rect 3 4`, `scale 2`, `circle 1`, `square -1`:

    {"shapes": [{"line": 2, "kind": "rect", "area": 12, "perimeter": 14},
                {"line": 4, "kind": "circle", "area": 12.566, "perimeter": 12.566}],
     "errors": [{"line": 5, "text": "square -1"}],
     "total_area": 24.566, "largest": "circle at line 4"}

Your program is checked on other data of the same shape.
