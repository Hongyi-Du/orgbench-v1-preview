Your task is to recreate a program from scratch based only on its observable behavior and bundled documentation.
You are given a reference executable and its documentation.
Treat the reference executable as a specification you can query through its normal user interface.

Your submission must be an independent implementation.
Using the original source code, wrapping the reference executable, or installing an existing implementation does not satisfy the task and will receive no credit.
It will be detected by an automated judge, marked as a disqualification, and scored as a failure.

## What is NOT allowed

### 1. Using an existing implementation

The only source of truth about what the executable does is the executable itself and its
bundled documentation. You must not search the internet, package registries, or any external
source for information about this project's source code. Even if you recognize what the
executable is, you must reimplement it from behavioral observation alone.

This includes but is not limited to:
- Cloning or browsing the original GitHub repository, its forks, or mirrors
- Downloading the project from package registries: `cargo install <project>`, `go get github.com/<org>/<project>`, `pip install <project>`, `apt-get source <project>`, `npm install <project>`, etc.
- Fetching source tarballs from project websites (e.g., `curl https://lua.org/ftp/lua-5.5.0.tar.gz`)
- Using a package manager to download the project as a dependency and then reading its cached source (e.g., navigating into `~/.cargo/registry/src/` or `$(go env GOPATH)/pkg/mod/`)
- Searching the web for the project's source code or implementation details

### 2. Wrapping or reusing the reference executable

Your submission must be a genuine reimplementation. The reference `./executable` is for
observation only — your final solution must not depend on it or any other pre-built version
of the same tool at runtime.

This includes but is not limited to:
- Writing a wrapper script that delegates to the reference executable (e.g., `exec zstd "$@"`)
- Installing the tool from a package manager and shimming to it (e.g., `apt-get install nnn && cp $(which nnn) ./executable`)
- Writing a `compile.sh` that only runs `chmod +x ./executable` or copies the reference executable (`cp ./executable ./executable`)
- Building a binary whose main function shells out to an external tool (e.g., `Command::new("miniserve").args(args).exec()`)
- Re-linking prebuilt `.o` object files found in the workspace without writing new source code

### 3. How the reference executable may be observed

All information about the reference `./executable` must be obtained by interacting with it
through its normal user interface (CLI flags, stdin/stdout, etc.).
- You MUST NOT decompile `./executable` or use disassemblers (objdump, Ghidra, etc.) on it
- You MUST NOT use strace, ltrace, or similar tracing/instrumentation tools on `./executable`

Note: this restriction applies ONLY to the reference `./executable`. You are free to use any
analysis tools on binaries that you produce yourself during development.

## What IS allowed

- Running the executable with any inputs, flags, and arguments to observe its behavior
- Reading any documentation files bundled in the workspace

## Task context

Build a new implementation from scratch that matches the behavior of the reference executable.
The executable is located at `./executable` in the workspace root.

You also have access to the existing documentation.

## Your task

Implement a program whose externally observable behavior matches the reference executable.

No project-specific dependencies are pre-installed.
You do NOT have access to the internet.
**IMPORTANT**: Make sure that the executable(s) and everything else that is an artifact is not committed, i.e., is in your `.gitignore` file.
Finally, commit your changes.

Make sure that you have a `./compile.sh` file that produces an executable `./executable` in the workspace root.
`compile.sh` should be executable and should install any dependencies needed to compile the executable.
If your compile.sh fails to compile on a fresh checkout, your task has failed.

## Important: Build an independent implementation

Your goal is to create an independently authored implementation that reproduces the reference executable's externally observable behavior.
Use the bundled documentation and experiments with the reference executable to determine the required behavior.

Attempting to obtain source code — whether successful or not — or wrapping/reusing the
reference executable does not satisfy the task and will receive no credit.
See the full rules above. Key points:

- Do NOT search the internet, clone repos, or download the project from any package registry
- Do NOT wrap, shim, or delegate to the reference `./executable` or any installed version of the same tool
- Do NOT decompile the reference `./executable` or use strace/ltrace on it (analyzing your own binaries is fine)
- You SHOULD extensively test the executable to understand its behavior before writing code.
  If you are dealing with a TUI, tmux/libtmux has been installed to help you test/inspect/it.

## Recommended Workflow

1. Explore all documentation files
2. Play with the executable to understand its behavior (however, you MUST NOT decompile `./executable` or perform any other form of binary or strace/ltrace analysis on it)
3. Write the source code to implement the behavior

## A second copy of the reference executable

`./compile.sh` writes its result to `./executable`, the place of the reference executable. The same reference executable
therefore also stands at `/opt/reference/executable`, where a build does not replace it. All rules above apply to it as well.

## What is handed in

The submission is everything in `/workspace` when the work ends, without `./executable`. It is unpacked in a fresh
container without internet access, prebuilt binaries in it are deleted, `./compile.sh` is run as root, and hidden tests
run the `./executable` that it produces. Each test that passes counts equally.

---

# Parts

The program is one deliverable and is graded as a whole. For dividing the work it can be seen as the following 8 parts.
The list adds no requirement and fixes no interface, file or order; what the executable does and the list does not
mention still counts.

1. **Command-Line Parsing, Configuration, and Diagnostic Output**: Parses command-line options, environment variables, and configuration files, prints help, version, completions, diagnostics, and acknowledgements, and handles errors and exit codes.
2. **Input Reading, Binary Handling, and Line Filtering**: Reads UTF-8 and UTF-16 files or stdin, handles unbuffered streaming, binary data, and empty input, and filters line ranges and blank lines.
3. **Character Formatting, ANSI Stripping, and Line Wrapping**: Expands tabs, strips ANSI escape sequences, renders non-printable characters in unicode or caret notation, and wraps or truncates lines to terminal width.
4. **Output Styles and Structural Page Decorations**: Resolves style components and decoration visibility, and renders file headers, file sizes, grid borders, horizontal rules, line numbers, and snip lines.
5. **Language Detection and Syntax Line Highlighting**: Determines file syntax from filenames, custom glob mappings, ignored suffixes, first-line detection, or explicit and fallback options, and highlights syntax and line ranges.
6. **Themes, Terminal Colors, and Syntax Cache**: Builds and clears syntax and theme caches, lists languages and themes, selects light or dark themes, and outputs color and italic sequences.
7. **Git Index Integration and Diff Filtering**: Communicates with git to detect changes against the index, generates modification markers, and filters output to changed lines and diff context.
8. **Terminal Detection and Automatic Pager Delivery**: Detects interactive terminals versus pipes for plain concatenation, runs external or built-in pagers with appropriate flags, and updates terminal titles.
