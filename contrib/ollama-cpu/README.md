# Optional CPU runner for Linux

The [Ollama Worker](../../docs/SETUP.md#how-ollama-runs) normally sends requests to Ollama on the same host. This optional helper can run a short task directly from the installed Ollama model files when a connection to the service cannot be established. It uses four CPU threads. It loads the weights for each request and does not start a server.

Use the native service for GPU acceleration and other models. The helper is specific to the following installation.

- Ollama 0.40.25, with its shared llama.cpp libraries in `/usr/local/lib/ollama`
- The `qwen2.5-coder:7b` GGUF package and Qwen2.5 chat template under `/usr/share/ollama/.ollama/models`, readable by the Hermes user
- Linux, a C++17 compiler, Python 3 and the matching [llama.cpp headers](https://github.com/ggml-org/llama.cpp/tree/22089e2be17c78565b3a63f3d3a2285ff008f83e)

## Install

Run these commands from the Galère checkout as the user running Hermes. If Hermes uses a custom home, export `HERMES_HOME` with that same directory before running the build and verification commands. Leave it unset for the default `~/.hermes`. Use an existing checkout of the exact header revision if one is available.

```sh
git clone --filter=blob:none --no-checkout https://github.com/ggml-org/llama.cpp ../llama.cpp
git -C ../llama.cpp checkout --detach 22089e2be17c78565b3a63f3d3a2285ff008f83e
contrib/ollama-cpu/build.sh ../llama.cpp
hermes galere-local --list --json
hermes galere-local --json "Return only the failing test name. Login PASS, Export FAIL."
```

The installer adds the `galere-ollama-cpu` symlink to the active Hermes home’s `bin/` directory, where Galère looks for it. The default installation keeps the runner and binary in `~/.local/libexec/galere-ollama-cpu/`. A custom home keeps its own copies in `$HERMES_HOME/libexec/galere/ollama-cpu/`. This keeps the builds separate even when `HERMES_HOME` is `$HOME/.local`.

The helper checks the manifest, template digest, model family, file sizes and GGUF header before use. After an Ollama update, check library compatibility before rebuilding. Using headers from a different revision can cause a crash.

## Tool instructions

Galère includes the [project’s tool instructions](../../docs/CONFIGURATION.md#ollama-instructions) and shell definition in the system message while calls are available. The runner supplies ChatML delimiters and returns the generated text. Galère parses and validates a tool call before executing it. Older helpers also take this text-only path when Galère sends no separate tools array. Upgrade the plugin before replacing an older helper.

## Check the backend

The list command reports `backend`. For the backend used by the last standalone task, including a failed one, check `metrics.backend` in `hermes galere-local --status --json`. A value of `http` means Ollama handled the request. A value of `cpu` means the helper used the local Ollama libraries directly. The Worker only selects the helper on a connection failure during model discovery. An error response, missing tag or failed generation stops the task. Use `--http-only` to require the service.

## Refresh an existing helper

Updating Galère leaves the installed helper unchanged. After upgrading the plugin, build from the matching checkout. Use the same Hermes user, `HERMES_HOME` setting and matching llama.cpp headers as for installation. When no CPU task is running, rerun the build to replace the runner and binary. Compare the installed runner with the checkout and check discovery.

```sh
contrib/ollama-cpu/build.sh ../llama.cpp
cmp contrib/ollama-cpu/runner.py "${HERMES_HOME:-$HOME/.hermes}/bin/galere-ollama-cpu"
hermes galere-local --list --json
```

A successful `cmp` prints nothing. With the refreshed helper, a run that hits the output limit or returns a malformed tool call still fails. Stats keeps the token counts reported for that call. Earlier missing counts cannot be recovered by refreshing.

## Disable the helper

To disable the helper for one installation, use the same `HERMES_HOME` setting you used for the build and remove just its symlink.

```sh
unlink "${HERMES_HOME:-$HOME/.hermes}/bin/galere-ollama-cpu"
```
