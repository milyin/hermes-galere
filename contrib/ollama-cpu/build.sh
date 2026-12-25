#!/bin/sh
# Use headers from the exact llama.cpp revision that came with Ollama.
set -eu
headers=$(realpath "$1")
cd "$(dirname "$0")"
lib=/usr/local/lib/ollama
out="$HOME/.local/libexec/galere-ollama-cpu"
bin="$HOME/.hermes/bin"
mkdir -p "$out" "$bin"
g++ -O2 -std=c++17 -Wall -Wno-deprecated-declarations \
    -I "$headers/include" -I "$headers/ggml/include" -I "$headers/common" \
    -o "$out/infer.tmp" infer.cpp -L "$lib" -Wl,-rpath,"$lib" \
    -lllama-common -lllama -lggml -lggml-base
mv "$out/infer.tmp" "$out/infer"
install -m 755 runner.py "$out/runner.py"
ln -sfn "$out/runner.py" "$bin/galere-ollama-cpu"
