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
- The traceback of `c4 run` now shows source lines with non-ASCII text correctly on Windows, where it could show garbled text or an unrelated `UnicodeDecodeError`.

### Changed

- The formatter cannot keep comments yet, so `c4 fmt` now refuses a file that has one outside a plugin construct, and files with some common syntax it cannot write back yet.
- Studio now refuses to duplicate a directory that holds a symbolic link or a junction, instead of copying through the link.
- Studio now refuses to duplicate a directory into itself.
- Studio no longer expands `~` in a path, and accepts an absolute path only inside the project directory.
- Other file requests of Studio now wait while a long delete, a long copy, or a search over a large project is running.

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
