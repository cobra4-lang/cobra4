# Cobra4 Studio

`c4 studio` starts a local browser-based editor for Cobra4. `c4 idle`
is kept as a compatibility alias.

```bash
c4 studio
c4 studio --no-browser
c4 studio --port 8765
c4 studio --host HOST --allow-remote
```

By default `c4 studio` asks the operating system for a free random local
port. Pass `--port` only when a fixed port is needed.

## Access

Studio requires a secret that is new at every start. The link that
`c4 studio` prints carries it, and the browser that Studio opens is sent
to the same link:

```text
Cobra4 Studio running at http://127.0.0.1:PORT/?token=SECRET
```

- Open the whole link. The bare address, without the secret, shows only
  the sentence "Open the link that Cobra4 Studio printed in the terminal."
  Every other request without the secret is refused.
- The page removes the secret from the address bar, so copy the link from
  the terminal and not from the browser. Reloading the tab works, because
  the tab remembers the secret until Studio stops.
- Use the address as printed. With the default address, `localhost` and the
  same port work too. A request that names another address, or that comes
  from another web site, is refused.
- The address and the port in the browser must be the printed ones. Behind a
  port that is forwarded from another address or number, such as a published
  port of a container, Studio cannot be used: it answers every request that
  reaches it with `forbidden`. For a tunnel, choose a port with `--port` and
  forward the same port number of your own computer to it; the printed link
  then works. Otherwise start Studio with `--allow-remote` and, as `--host`,
  an address of its machine that the browser can reach directly.
- The secret is not written to the request log that `--verbose` prints. The
  line with the link does contain it, so do not share that line.
- Studio opens the browser on a local file that leads to the link. If your
  system opens `.html` files in another program, or the browser shows "file
  not found", as some packaged browsers may, open the printed link by hand.

Whoever has the link can run commands with your account. Studio therefore
serves only this computer by default, and refuses to start on an address
that other machines can reach unless `--allow-remote` is given:

```bash
c4 studio --host 192.0.2.10 --allow-remote
```

Give a concrete IPv4 address of the machine, or a name that stands for one.
An address that means "every address", such as `0.0.0.0`, is refused even
with `--allow-remote`. The connection is not encrypted, so use the option
only on a network you trust.

## Editor

Studio uses the same compiler path as `c4 build` and `c4 run`. Its
Python tab shows the generated Python for the current source, and the
graph tab visualizes imports, functions, IO calls, HTTP handlers,
schedules, events, workflow tasks, resources, and deploy targets found in
the Cobra4 AST.

The editor also provides Cobra4 syntax highlighting, LSP-powered
completions, live lint diagnostics, signature help, hover metadata,
formatting, an outline view, and clickable diagnostics that jump back to
the relevant source line.

The generated Python view is connected to Cobra4 through the compiler
source map. Clicking a Cobra4 line highlights the generated Python lines
that came from it; clicking a mapped Python line jumps back to the Cobra4
source.

The command palette opens from the Commands button or `Ctrl+Shift+P`
(`Cmd+Shift+P` on macOS), and runs common actions such as Run, Check,
Format, Save, theme switching, project search, terminal focus, and
snippet creation.

The sidebar shows the project file tree rooted at the directory where
Studio was launched. Directories are collapsible, and the open/closed tree
state is preserved while the tree auto-refreshes. The tree toolbar can
create files and folders, rename, duplicate, and delete the selected
entry. The snippet library contains built-in Cobra4 building blocks plus
project-custom snippets stored in `cobra4.snippets.json`. Selecting a
snippet and pressing Insert places it at the current editor line.

The project search field scans text files under the project root, skips
heavy generated folders such as `.git`, `.venv`, `node_modules`, `build`,
and `dist`, and opens matches directly at the matching source line.

The project tree refreshes automatically while Studio is open and when
the browser window regains focus. File rows use type-specific icons for
Cobra4 files, directories, Python files, Markdown, JSON, config files,
and generic files. The top bar includes a light/dark theme toggle and a
Settings modal, stored locally in the browser. Settings cover editor font
size, tab size, autosave, tree refresh interval, and run timeout.

The sidebar and editor/result split are resizable. Studio saves those
panel sizes in the browser so the layout comes back the same way next
time.

Snippet rows include an Inspect action that opens a modal with a blurred
background, larger scrollable fields, and Insert, Save, and Delete
actions at the bottom. Saving a built-in snippet creates a custom copy.

The Terminal tab runs non-interactive shell commands in the project root,
which is useful for commands such as `git status`, `git push`, `c4 test`,
and `c4 check --strict src/main.c4`.

## Files and the project directory

Studio opens, saves, creates, renames, duplicates, and deletes files only
inside the project directory, which is the directory where `c4 studio` was
started. The same limit holds for the file tree, the search, and the
snippets file.

- Paths are relative to the project directory. An absolute path is accepted
  only when it lies inside it. `~` is not expanded.
- A link is followed only when it leads inside the project directory. The
  file tree and the search leave out links that lead elsewhere.
  A directory that is reached a second time through a link is listed in the
  tree, but not expanded or searched again.
- A name that ends with a dot or a space is refused on every system. On
  Windows, device names such as `aux` or `nul`, with or without an
  extension, and names with a colon are refused too, because the system can
  read all of these as something else. A name with a control character is
  refused as well and, on Linux and macOS, a name with a backslash.
  Spaces around the whole path are ignored.
- On Linux and macOS, a relative path that starts with a letter and a colon,
  such as `a:notes.txt`, is refused, and the file tree and the search leave
  out an entry of the project directory with such a name.

The answer in each of these cases is the same message:
`path is outside the project`. When an automatic save is refused, the
message appears in the Output tab.

Saving with an empty path writes the scratch file, `idle_scratch.c4`, in
the project directory. A source that cannot be written as UTF-8 text is
refused with the message `source cannot be written as UTF-8 text`, and the
file stays as it was. Opening a file that is not UTF-8 text is refused with
the message `file is not UTF-8 text`.

### Deleting and duplicating directories

Studio looks at everything below a directory before it deletes or
duplicates it.

- On Windows, the operation is refused, and nothing is changed, when the
  directory holds a name of the kinds listed above, for example `aux.txt`
  or `com1.log`. The message is
  `directory contains a name that Studio cannot handle safely`. It does not
  tell which entry it was, and the file tree does not list such entries.
  Rename or remove the entry with the system's own tools, or delete the
  directory there. Renaming the directory from Studio still works.
- Deleting a directory removes a link inside it and leaves what the link
  points to untouched.
- Duplicating a directory that holds a symbolic link or a junction is
  refused, wherever the link leads, with the message
  `directory contains a link, and Studio does not copy through links`.
- Duplicating a directory into itself is refused, with the message
  `cannot copy a directory into itself`.

### One file request at a time

Studio handles its own file requests one at a time: opening, saving, the
file actions, the file tree, the search, and the snippets. Nothing Studio
itself does can therefore change the project between the check of a path and
the operation on it. Compiling, formatting, running, completion, hover,
signature help, and the terminal do not wait for file requests, and a
program started from Studio does not hold up saving.

### What this is not

The limit on files is a guard for the editor's own file operations, not a
sandbox. The Terminal tab and the programs you run from Studio have your
full rights. Known limits:

- Another program that changes the project while Studio handles a request,
  including one you run from Studio, is not covered.
- A hard link cannot be told apart from an ordinary file.
- Deleting or renaming an entry of the file tree that is itself a link acts
  on what the link points to, not on the link.
- A delete that fails half way leaves the directory partly deleted. On
  Windows this happens with a file that another program holds open or that
  is read-only, which includes files of a `.git` directory.
- During a long delete, a long copy, or a search over a large project, other
  file requests wait. On a project of 2,000 files, a save waited about 0.2
  seconds behind one search. Waits add up when several searches are queued.
- On Linux and macOS, opening a named pipe inside the project from Studio
  blocks Studio's file requests until something uses the pipe.
