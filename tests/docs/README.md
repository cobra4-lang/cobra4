# Documentation tests

Every cobra4 code block of the documentation is checked, so that an example that
does not work is noticed. The design is section 6.2 of
[the road to 1.0](../../docs/rfc/0004-road-to-1.0.md).

```bash
python -m pytest tests/docs                          # every block
python -m pytest tests/docs -k "io.md"               # the blocks of one page
```

A test is named after its block: `docs/cloud/io.md#1` is the first cobra4 block
of that page. The session ends with a line of counts:

```text
documentation blocks: T total, P pass (W with warnings), F fragments, K known-failing
```

## Which blocks

The sources are `README.md`, the manual (`AI_HELPER.md`) and every `.md` file
under `docs/` except `docs/rfc/`, whose design records are not user
documentation. `blocks.py` holds the only definition.

A block is a fenced code block, with backticks or tildes, whose language is
`cobra4` or `c4`. It may stand in a list or a quotation; what belongs to the page
around it is taken away. A line `--8<-- "examples/01_wordcount.c4"` inside a
block is replaced with that file, as the site does.

## What makes a block fail

Each block is checked alone, in an empty directory, by the command
`c4 check block.c4` with its default options. A block fails when the command ends
with a status other than 0:

- an unknown language plugin in `lang use`,
- a syntax error,
- a finding of severity `error` from the resolver, the type checker or the
  dispatch analysis,
- a crash of the checker.

Warnings, such as an undefined name, do not make a block fail, as they do not
make `c4 check` fail. The blocks that pass with warnings are counted, because such
an example may still be wrong.

A block is executed only when the page shows its output, in a fence with the
language `output` and nothing but blank lines between the two:

````markdown
```cobra4
print(2 + 3 * 4)
```

```output
14
```
````

The program runs in a process of its own, in an empty directory, for at most 20
seconds. It must end with status 0 and print exactly that text. Its requests to
other machines fail. An `output` fence anywhere else is not compared.

## Fragments

A block that cannot stand alone, such as a single clause, gets a marker with the
reason on the line right before its fence. It is counted and not checked.

````markdown
<!-- c4-doc: fragment: shows one clause of a match -->
```cobra4
case [first, *rest] { print(first) }
```
````

## Mistakes

These fail the session with the file and the line, because a block could be
missed:

- a source that is gone or is not UTF-8,
- a fence, of any language, that never closes,
- a fence that is still open where another one with a language opens, in a list or
  a quotation too: the end of the second block would pass for the end of the
  first, and hide it. To show fences inside a block, make the outer fence longer
  than they are, or use the other character (backticks or tildes),
- code that stands left of its fence,
- a marker that is misspelt, has no reason or is not followed by a cobra4 block,
- a fragment with an output,
- an include that names no file of the project,
- a page that includes a file with cobra4 blocks that is not a source.

## The lists

`known-failing.txt` lists the blocks that fail today, as
`PATH#N SHA1-OF-BLOCK-TEXT`. The hash covers the expected output too when the page
shows one. The list only gets shorter:

- A block that fails and is not listed fails its test. Correct the block.
- A listed block that passes, changed, became a fragment or vanished fails a test
  until its line is deleted.
- A block added or removed above a listed one changes its `N`. Change the number
  in the line; the hash stays the same.

`unproven-count.txt` holds the number of blocks nothing proves: fragments plus
listed blocks. It must be exact, so every change of it is visible in a review. It
may only go down.

`warnings-count.txt` holds the number of blocks that pass although `c4 check` warns
about them. The same rule holds: it must be exact, and it may only go down. Lower it
when a page is corrected.

`python tests/docs/rebaseline.py` writes `known-failing.txt` again from the
current tree. It does so even when the list gets longer, so it is not a way to
make a failing test pass. It never changes the two numbers.

## Files

- `blocks.py` finds the sources and their blocks.
- `checking.py` checks a block and compares the result with the lists.
- `test_blocks.py` has one test for each block, and those of the lists.
- `test_extractor.py` and `test_lists.py` test the rules on pages of their own.
- `conftest.py` prints the line of counts.
