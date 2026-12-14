You are working in `/workspace/opentofu`, a source tree checked out at
the base commit for this task. Implement the requested behavior in the source
tree, then run:

```bash
lolbench-submit
```

Do not stop after editing files, running tests, or describing the solution. The
task is complete only when `lolbench-submit` has created
`/logs/artifacts/solution.patch`. If that file does not exist, continue
working and run `lolbench-submit` again.

That command writes your implementation diff to
`/logs/artifacts/solution.patch`, which is the artifact the Harbor verifier
will grade. Before running `lolbench-submit`, clean or revert any test files
you created or modified; test files must not be included in the final
`solution.patch`.

This environment has no outbound internet access — `curl`/`wget`, `git fetch`/`clone`, package installs, and web fetch/search will all fail. Implement the requirements using only the code already in the workspace and your own knowledge; do not attempt to fetch or search external resources.

Now please implement the following requirements in the source tree:

---

# Support simultaneous human-oriented and JSON output

Currently the primary workflow commands in OpenTofu support machine-readable output, presented as a stream of JSON objects, as an alternative to the normal human-readable output. This is typically activated using a `-json` command line option, which internally selects a different "view" implementation that prints a JSON object for each event instead of text intended for rendering in a terminal.

The current design makes it possible to implement an alternative UI on top of OpenTofu by consuming the JSON output and translating it into some other human-oriented presentation, but it's not so useful for software that is intended to be _complementary_ to the normal OpenTofu terminal output, rather than replacing it. For example, a coarse profiling tool might want to measure the time between the "started applying" and "finished applying" events for each resource instance to identify the slowest resource instances, but it's still useful to return all of the normal human-oriented output so that a human operator can easily understand what was going on.

Therefore we're considering introducing a new variant -- which should, over time, be supported by every command that has a streaming JSON alternative output format -- which sends the JSON stream to a named file instead of to stdout, and leaves the human-oriented output also active on stdout.

This new option is `-json-into=FILENAME`: `tofu apply -json-into=FILENAME` would write the normal human-oriented output to stdout, but would simultaneously write the JSON output into `FILENAME` so that it can be consumed by other software.

The file should be opened and written to in a way that's friendly to using it with device nodes and pipes, so e.g. on Unix systems it would be possible for a wrapper program to place the write end of a pipe on file descriptor 5 and then run `tofu apply -json-into=/dev/fd/5` so that the read end of the pipe can still consume the JSON output as a live stream[^1].

Internally the most likely implementation is to write a wrapper implementation of each of the "view" interfaces in `internal/command/views` for commands that will support this option, whose representation is a slice of other implementations of the same interface and whose implementations just call the same methods on each of the child implementations in turn.

The `-json-into=` option would then cause the selected view to be an instance of that wrapper type with both the "human" and "JSON" implementations of the view wrapped inside it, and then each event would effectively be reported to both child view implementations.

Each command needs its own changes to support this, since each has its own implementation of command line option parsing and view. We add `-json-into` to the workflow commands that are already views-capable: `apply`, `get`, `init`, `output`, `plan`, `refresh`, `show`, `test`, and `validate`. Because `-json` sends the JSON stream to stdout while `-json-into` keeps the human-oriented output on stdout and diverts the JSON stream to a file, the two contend for stdout and are mutually exclusive: passing both is an error. Each of these commands documents `-json-into` alongside `-json` in its `-help` output, and diagnostics raised while a command runs are written into the target file as JSON diagnostic objects, exactly as they appear in the `-json` stream, so machine consumers see them in the same stream while the human-oriented rendering stays on the terminal.

[^1]: This sort of pattern is a little trickier to set up on Windows, but a comparable idea would be to create a named pipe and use `-json-into=\\.\pipename`.

---

# Parts

The proposal above is one deliverable. It is graded as a whole, on the final state of the source tree. For dividing the
work it can be seen as the following 6 parts. The list adds no requirement and fixes no interface, file or order;
whatever the proposal asks for and the list does not mention still counts.

1. **Stream-friendly JSON target file and pipe output**: Opens and writes the JSON output destination cleanly for regular files, device nodes, and pipes to support live streaming.
2. **Multi-target wrapper views in internal/command/views**: Provides wrapper view implementations in internal/command/views that report each command event to both human and JSON views.
3. **JSON diagnostic reporting alongside terminal output**: Writes diagnostics raised during command execution to the target file as JSON diagnostic objects while keeping human-oriented rendering on the terminal.
4. **Command support for apply, get, and init**: Adds option parsing, compatibility checks, help text, and view selection for the apply, get, and init commands.
5. **Command support for output, plan, and refresh**: Adds option parsing, compatibility checks, help text, and view selection for the output, plan, and refresh commands.
6. **Command support for show, test, and validate**: Adds option parsing, compatibility checks, help text, and view selection for the show, test, and validate commands.
