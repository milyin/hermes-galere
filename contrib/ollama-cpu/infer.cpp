// One-shot CPU inference with Ollama's installed llama.cpp libraries.
// Stdin is a JSON Schema line (empty for free text), followed by the chat prompt.
#include "json-schema-to-grammar.h"
#include "llama.h"
#include "ggml-backend.h"
#include <algorithm>
#include <chrono>
#include <iostream>
#include <iterator>
#include <string>
#include <vector>

using Clock = std::chrono::steady_clock;
static void silent(ggml_log_level level, const char* text, void*) {
    if (level == GGML_LOG_LEVEL_ERROR) std::cerr << text;
}
int main(int argc, char **argv) {
    if (argc != 3) return 2;
    const int context = std::string(argv[2]) == "4096" ? 4096 : 8192;
    std::string schema;
    if (!std::getline(std::cin, schema)) return 3;
    std::string prompt{std::istreambuf_iterator<char>(std::cin), {}};
    if (prompt.size() > 80000 || prompt.empty()) return 3;
    llama_log_set(silent, nullptr);
    ggml_backend_load_all_from_path("/usr/local/lib/ollama");
    llama_backend_init();
    auto mp = llama_model_default_params();
    mp.n_gpu_layers = 0;
    llama_model *m = llama_model_load_from_file(argv[1], mp);
    if (!m) return 4;
    const auto *vocab = llama_model_get_vocab(m);
    std::vector<llama_token> ids(prompt.size() + 16);
    int input = llama_tokenize(vocab, prompt.c_str(), prompt.size(), ids.data(), ids.size(), true, true);
    if (input < 1 || input > context - 1024) return 5;
    auto params = llama_context_default_params();
    params.n_ctx = context;
    params.n_threads = params.n_threads_batch = 4;
    params.n_batch = 512;
    auto *ctx = llama_init_from_model(m, params);
    if (!ctx) return 6;
    auto *sampler = llama_sampler_chain_init(llama_sampler_chain_default_params());
    if (!schema.empty()) {
        auto grammar = json_schema_to_grammar(common_json::parse(schema), true);
        auto *filter = llama_sampler_init_grammar(vocab, grammar.c_str(), "root");
        if (!filter) return 7;
        llama_sampler_chain_add(sampler, filter);
    }
    llama_sampler_chain_add(sampler, llama_sampler_init_greedy());
    auto begin = Clock::now();
    for (int i = 0; i < input; i += 512) {
        auto batch = llama_batch_get_one(ids.data()+i, std::min(input-i, 512));
        if (llama_decode(ctx, batch)) return 7;
    }
    auto generation = Clock::now();
    int output = 0;
    for (;output < 1024;output++) {
        auto token = llama_sampler_sample(sampler, ctx, -1);
        if (llama_vocab_is_eog(vocab, token)) break;
        char buf[512];
        int n = llama_token_to_piece(vocab, token, buf, sizeof(buf), 0, false);
        if (n < 0) return 8;
        std::cout.write(buf, n).flush();
        if (llama_decode(ctx, llama_batch_get_one(&token, 1))) return 9;
    }
    auto end = Clock::now();
    std::cerr << "\n{\"prompt_eval_count\":" << input << ",\"eval_count\":" << output
              << ",\"prompt_eval_duration\":" << std::chrono::duration_cast<std::chrono::nanoseconds>(generation - begin).count()
              << ",\"eval_duration\":" << std::chrono::duration_cast<std::chrono::nanoseconds>(end - generation).count() << "}\n";
    llama_sampler_free(sampler);
    llama_free(ctx);
    llama_model_free(m);
    llama_backend_free();
    return output >= 1024 ? 10 : 0;
}
