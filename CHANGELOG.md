# Changelog

All notable changes to Cobra4 are recorded here.

## Unreleased

- cobra4 1.0 removes the features listed in the [migration guide](https://github.com/cobra4-lang/cobra4/blob/main/docs/migration-1.0.md), which says what to do instead of each.

## 0.6.3 - 2026-12-23

### Security

- Studio now requires a secret that is new at every start and that the link printed by `c4 studio` carries; a request without it, for another address, or from another web site is refused.
- Studio now refuses to start on an address that other machines can reach unless `--allow-remote` is given, and refuses an address that means "every address" even then.
- Studio now opens, saves, creates, renames, duplicates, and deletes files only inside the directory it was started in, and answers `path is outside the project` otherwise; the file tree and the search leave out links that lead elsewhere.
- Studio now refuses names that end with a dot or a space or hold a control character on every system, device names and names with a colon on Windows, and names with a backslash on Linux and macOS; on Windows it does not delete or duplicate a directory that holds a refused name.
- Studio now handles its own file requests one at a time, so that nothing Studio itself does can change the project between the check of a path and the operation on it.

### Fixed

- `c4 fmt` no longer writes a result that would change the program or drop its comments: it prints the reason, leaves the file unchanged, and exits with status 1.
- The Format action of Studio and formatting through the language server follow the same rule and leave the source as it is.
- Studio now shows a message when an automatic save is refused.
- Studio now refuses to save text that it cannot write as UTF-8, instead of leaving the file empty.
- `c4 studio` now prints one line and exits with status 2 when it cannot use the given address or port.
- `c4 init` now writes the files of a new project as UTF-8, so on Windows `c4 check` and `c4 run` accept them.
- The traceback of `c4 run` now leaves out cobra4's own frame on Windows too, and on Linux and macOS keeps the frames of a program's own module named `cli.py`.
- The traceback of a failed test in `c4 test` now leaves out cobra4's own frames on Windows too, so that they no longer push the line of the test out of view.
- The traceback of `c4 run` now reads the program as UTF-8, so on Windows its source lines are no longer garbled and no unrelated `UnicodeDecodeError` takes the place of the program's error.
- `c4` no longer ends with `UnicodeEncodeError` when its output goes to a file or a pipe and holds a character the system's encoding lacks, the usual case on Windows: the character is written as an escape such as `\u2192`, except in a program that `c4 fmt` or `c4 build` prints. Setting `PYTHONUTF8=1` gives UTF-8 output instead. A program that caught this error from `print` to fall back to other text now gets the escape under `c4`, unless it first calls `sys.stdout.reconfigure(errors="strict")`.
- `c4 fmt` and `c4 build` now stop with an error that names `-w` or `-o` and `PYTHONUTF8=1` where printing a program used to end with `UnicodeEncodeError`.
- The fixed text of the header of generated code is now plain ASCII, so on Windows the output of `c4 build FILE` for an ASCII program at an ASCII path can be saved from `cmd` or by another program and run; in Windows PowerShell, whose `>` can save it as UTF-16, use `-o`.
- `c4 bench --compare` heads its column with `delta%`, in plain ASCII.

### Changed

- The formatter cannot keep comments yet, so `c4 fmt` now refuses a file that has one outside a plugin construct, and files with some common syntax it cannot write back yet.
- Studio now refuses to duplicate a directory that holds a symbolic link or a junction, instead of copying through the link.
- Studio now refuses to duplicate a directory into itself.
- Studio no longer expands `~` in a path, and accepts an absolute path only inside the project directory.
- Other file requests of Studio now wait while a long delete, a long copy, or a search over a large project is running.
- Some output that used to work is now written differently. A program run by `c4` that caught `UnicodeEncodeError` from `print` to print something else now has the character printed as an escape instead of getting the error. The header of generated code has an ASCII hyphen where it had a dash, and `c4 bench --compare` heads its column with `delta%` where it had a Greek letter.

## 0.6.2 - 2026-06-07

### Added

- Added `c4 doctor` for local install, compiler, stdlib, project config, optional extras, and optional PyPI checks.
- Added this changelog and linked it from the public documentation.

### Changed

- Updated GitHub Actions workflows toward Node 24-compatible action majors.
- Kept PyPI package metadata on the compatibility path accepted by PyPI.

## 0.6.1 - 2026-06-05

### Added

- Published Cobra4 Studio as the main browser IDE workflow through `c4 studio`.
- Added public documentation for Studio, generated Python/source-map inspection, snippets, graph view, project tree, search, settings, and terminal workflows.
- Added package assets needed by Studio to the PyPI distribution.

### Fixed

- Restored PyPI-compatible package metadata after the `0.6.0` tag exposed a metadata format rejected by PyPI.

## 0.6.0 - 2026-06-05

Superseded by `0.6.1` before PyPI publication.

## 0.5.0 - 2026-05-10

### Added

- Added broad code-review fixes, expanded stdlib coverage, GraphQL plugin support, and infrastructure adapters.

### Changed

- Published the first larger public alpha baseline used by the later Studio work.
