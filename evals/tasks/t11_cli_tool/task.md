# Most frequent words

Write the program in `{{SOLUTION_FILE}}`. It is a command-line tool:

    {{RUN_ARGS}} FILE [--top N] [--min-length L] [--ignore-case]

It prints on standard output the most frequent words of `FILE`, which it reads
as UTF-8. A sample, `sample.txt`, is in the working directory; the program must
use whatever file it is given. A run that takes more than 10 seconds fails.

## Arguments

- `FILE` is required. Options may come before or after it, in any order.
- `--top N`: print at most `N` words; the default is 5. `--top 0` prints nothing.
- `--min-length L`: ignore words with fewer than `L` letters; the default is 0.
- `--ignore-case`: turn words into lower case before counting them.
- The value of `--top` and `--min-length` is the argument that follows the
  option. It is a non-negative integer, written with the digits `0` to `9` only.
- When an option is given more than once, the last one wins. Every value given
  must still be valid, also one that a later value replaces.

## Words and output

A word is a longest run of the letters `a` to `z` and `A` to `Z`. Every other
character separates words: spaces, punctuation, apostrophes, digits, `_` and
letters such as `è` (`l'età2x` holds the words `l`, `et` and `x`). Without
`--ignore-case`, `The` and `the` are different words.

Print one line per word, `<count> <word>` with one space between them, by count,
largest first; equal counts by word ascending in character-code order (every
capital letter comes before every small one: `Zed` before `ant`). When there
are fewer words than `N`, print them all. A file without words, an empty one
included, prints nothing. Nothing else goes to standard output.

## Exit status

- 0 on success.
- 2 for a wrong command line: `FILE` is missing, an option is not one of the
  three above, `--top` or `--min-length` has no value, or a value is not a
  non-negative integer.
- 1 when the command line is right but `FILE` does not exist. The message must
  contain the name of the file as it was given.

With status 1 or 2 the program prints a message on standard error and nothing
on standard output. The wording of messages is free.

## Example

`quote.txt` holds `To be, or not to be.` and the arguments are
`quote.txt --ignore-case --top 3`. The output is

    2 be
    2 to
    1 not

Your program is checked on other data of the same shape.
