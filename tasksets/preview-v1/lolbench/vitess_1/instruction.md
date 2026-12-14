You are working in `/workspace/vitess`, a source tree checked out at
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

# [phase 4] Viper Framework

This issue tracks the laying out of a standard framework of using viper within the Vitess codebase.

## Motivation

Vitess is a huge codebase with lots of different areas and conventions and ways of doing things. Configuration is one of the few aspects that really, truly benefits from a consistency of expectations for both developers ("I need to add a new flag/option, where/how do I put it" and "I need to change a default value / mark something as deprecated, what's the Right Way ™️ ") and users ("I need to change/set a timeout/threshold/whatever, how can I do that" and "how do I see all the possible options").

Standardizing on _some_ framework helps to satisfy both sides of this equation, while hopefully minimizing the costs introduced (namely: friction for net-new work; problems are harder to google ("is it the underlying viper code or the framework that's buggy"); and the full feature set of the underlying library the framework sits in front of is usually limited/hampered in some way).

## Goals
- [ ] Provide a single method to configure values backed by viper instance(s).
- [ ] Provide options to provide custom getters/unmarshalers for reading values that aren't primitive Go types.
- [ ] Provide a mechanism to support dynamic config loading, making it opt-in per value (N.B. config watching/loading is **not** thread safe in viper, so there's an inherent cost to making it so; therefore some use cases may want to opt out of this and read a value once, or some middle ground where they periodically check if there's been a (thread safe) update to the dynamic value)
- [ ] Move in the direction of being able to fully-automate the documentation of all configuration options / flags / environment variables / defaults for all Vitess binaries.

On the implementation side, the framework surfaces these goals through a compact public surface in the `viperutil` package. Every configuration value is registered through a single generic entry point, `Configure[T any](key string, opts Options[T]) Value[T]`, which binds the named key to the static or dynamic registry and hands back a typed handle. The behavior of that value is described entirely by the `Options[T]` passed alongside the key: a `Default T` (falling back to the zero value of `T` when unset), a `FlagName string` and `EnvVars []string` to additionally source the value from a named pflag or from the environment, `Aliases []string` for gracefully deprecating older keys, a `Dynamic bool` that opts the value into live reloading, and a `GetFunc func(v *viper.Viper) func(key string) T` for reading values that aren't primitive Go types. When no `GetFunc` is supplied, `GetFuncForType[T any]() func(v *viper.Viper) func(key string) T` provides a sensible default getter chosen by the value's type; it panics when `T` is a type it cannot support (for example `uintptr`, array, channel, or function types). The handle returned from `Configure` is a `Value[T]` interface exposing `Get() T` (reading once for static values, and re-reading on every call for dynamic ones), `Set(v T)`, and `Default() T`.

Wiring those values into a running binary is servenv's job, and it flows through a small set of package-level entry points. `RegisterFlags(fs *pflag.FlagSet)` installs the framework's own config flags — the config paths/name/type/file, the config-file-not-found handling, and the dynamic-persistence interval (`--config-persistence-min-interval`) — onto a flag set; `BindFlags` then wires a set of registered values to a given pflag flag set; `LoadConfig() (context.CancelFunc, error)` locates and loads the config file (returning a cancel handle and, for dynamic values, starting a watch on that file); and `NotifyConfigReload` registers a subscriber channel that the dynamic registry signals after a reloaded config has been applied. How a missing config file is treated is itself a configured value of the pflag-compatible enum `ConfigFileNotFoundHandling` (implementing `Set`, `String`, and `Type`), whose variants are `IgnoreConfigFileNotFound`, `WarnOnConfigFileNotFound` (the default), `ErrorOnConfigFileNotFound`, and `ExitOnConfigFileNotFound`. And in service of automating the documentation of every option, `viperutil/debug.HandlerFunc(w http.ResponseWriter, r *http.Request)` serves the merged view of all registered values (which servenv mounts at `/debug/config`).

---

# Parts

The proposal above is one deliverable. It is graded as a whole, on the final state of the source tree. For dividing the
work it can be seen as the following 5 parts. The list adds no requirement and fixes no interface, file or order;
whatever the proposal asks for and the list does not mention still counts.

1. **Core configuration registration and value handles**: Own the viperutil registration entry point and typed value handles supporting defaults, flag and environment sourcing, and deprecated key aliases.
2. **Type-based and custom value getters**: Provide default type-based value getters for supported Go types and support custom getter functions for non-primitive configuration values.
3. **Thread-safe dynamic config reloading and notifications**: Implement opt-in thread-safe dynamic configuration watching, update intervals, live value re-reading, and subscriber notifications when reloaded configurations are applied.
4. **Binary flag integration and config loading**: Wire configuration flags and registered values into servenv, locate and load configuration files, and handle missing configuration files.
5. **Config inspection and debug HTTP endpoint**: Serve a merged view of all registered configuration values over HTTP in servenv to support automated configuration documentation.
