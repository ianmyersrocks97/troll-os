#include <jni.h>
#include <sys/syscall.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

#ifdef TROLLIE_HAS_LLAMA_CPP
// Pinned to llama.cpp >= b8200 modern C API:
// - llama_model_load_from_file / llama_init_from_model
// - llama_adapter_lora_init (owned by llama_model; freed automatically on llama_model_free)
// - llama_set_adapters_lora(ctx, adapters, n_adapters, scales) (pass nullptr, 0, nullptr to clear)
// - llama_memory_clear(llama_get_memory(ctx), true)
// - llama_n_batch(ctx) chunking for prompts longer than n_batch
#include "llama.h"
#endif

namespace {

struct SlotAllocation {
    std::string model_path;
    std::string lora_path;
    int n_ctx = 2048;
    bool use_vulkan = true;
    int64_t estimated_bytes = 0;
#ifdef TROLLIE_HAS_LLAMA_CPP
    llama_model* model = nullptr;
    llama_context* ctx = nullptr;
    llama_adapter_lora* lora = nullptr;
#endif

    ~SlotAllocation() {
#ifdef TROLLIE_HAS_LLAMA_CPP
        if (ctx && lora) {
            llama_set_adapters_lora(ctx, nullptr, 0, nullptr);
        }
        if (ctx) {
            llama_free(ctx);
        }
        // In llama.cpp >= b8200, adapters initialized from model are freed with llama_model_free
        if (model) {
            llama_model_free(model);
        }
#endif
    }
};

std::mutex g_slot_mutex;
std::array<std::unique_ptr<SlotAllocation>, 3> g_slots;

std::string to_std_string(JNIEnv* env, jstring value) {
    if (!value) return {};
    const char* chars = env->GetStringUTFChars(value, nullptr);
    if (!chars) return {};
    std::string out(chars);
    env->ReleaseStringUTFChars(value, chars);
    return out;
}

bool valid_slot(jint slot) {
    return slot >= 0 && slot < 3;
}

}  // namespace

extern "C" {

JNIEXPORT jboolean JNICALL
Java_dev_hexgenie_trollie_mobile_slots_LlamaCppJniRuntime_loadSlot(
    JNIEnv* env, jobject /*thiz*/, jint slot, jstring j_model_path,
    jint n_ctx, jint n_gpu_layers, jboolean use_vulkan) {
    if (!valid_slot(slot)) return JNI_FALSE;
    const std::string path = to_std_string(env, j_model_path);
    if (path.empty()) return JNI_FALSE;

    std::lock_guard<std::mutex> guard(g_slot_mutex);
    g_slots[slot].reset();

#ifdef TROLLIE_HAS_LLAMA_CPP
    auto alloc = std::make_unique<SlotAllocation>();
    alloc->model_path = path;
    alloc->n_ctx = n_ctx;
    alloc->use_vulkan = (use_vulkan == JNI_TRUE);

    llama_backend_init();
    llama_model_params mparams = llama_model_default_params();
    mparams.n_gpu_layers = alloc->use_vulkan ? n_gpu_layers : 0;
    alloc->model = llama_model_load_from_file(path.c_str(), mparams);
    if (!alloc->model) return JNI_FALSE;

    llama_context_params cparams = llama_context_default_params();
    cparams.n_ctx = static_cast<uint32_t>(n_ctx);
    alloc->ctx = llama_init_from_model(alloc->model, cparams);
    if (!alloc->ctx) return JNI_FALSE;
    alloc->estimated_bytes = static_cast<int64_t>(llama_model_size(alloc->model));

    g_slots[slot] = std::move(alloc);
    return JNI_TRUE;
#else
    (void)n_ctx;
    (void)n_gpu_layers;
    (void)use_vulkan;
    return JNI_FALSE;
#endif
}

JNIEXPORT jboolean JNICALL
Java_dev_hexgenie_trollie_mobile_slots_LlamaCppJniRuntime_applyLora(
    JNIEnv* env, jobject /*thiz*/, jint slot, jstring j_lora_path, jfloat scale) {
    if (!valid_slot(slot)) return JNI_FALSE;
    const std::string path = to_std_string(env, j_lora_path);
    if (path.empty()) return JNI_FALSE;

    std::lock_guard<std::mutex> guard(g_slot_mutex);
    auto& alloc = g_slots[slot];
    if (!alloc) return JNI_FALSE;

#ifdef TROLLIE_HAS_LLAMA_CPP
    llama_adapter_lora* next_lora = llama_adapter_lora_init(alloc->model, path.c_str());
    if (!next_lora) return JNI_FALSE;
    llama_adapter_lora* adapters[1] = {next_lora};
    float scales[1] = {static_cast<float>(scale)};
    if (llama_set_adapters_lora(alloc->ctx, adapters, 1, scales) != 0) {
        return JNI_FALSE;
    }
    alloc->lora = next_lora;
    alloc->lora_path = path;
    return JNI_TRUE;
#else
    (void)scale;
    return JNI_FALSE;
#endif
}

JNIEXPORT jboolean JNICALL
Java_dev_hexgenie_trollie_mobile_slots_LlamaCppJniRuntime_clearLora(
    JNIEnv* /*env*/, jobject /*thiz*/, jint slot) {
    if (!valid_slot(slot)) return JNI_FALSE;
    std::lock_guard<std::mutex> guard(g_slot_mutex);
    auto& alloc = g_slots[slot];
    if (!alloc) return JNI_TRUE;

#ifdef TROLLIE_HAS_LLAMA_CPP
    if (alloc->lora) {
        llama_set_adapters_lora(alloc->ctx, nullptr, 0, nullptr);
        alloc->lora = nullptr;
    }
#endif
    alloc->lora_path.clear();
    return JNI_TRUE;
}

JNIEXPORT jboolean JNICALL
Java_dev_hexgenie_trollie_mobile_slots_LlamaCppJniRuntime_unloadSlot(
    JNIEnv* /*env*/, jobject /*thiz*/, jint slot) {
    if (!valid_slot(slot)) return JNI_FALSE;
    std::lock_guard<std::mutex> guard(g_slot_mutex);
    g_slots[slot].reset();
    return JNI_TRUE;
}

JNIEXPORT jstring JNICALL
Java_dev_hexgenie_trollie_mobile_slots_LlamaCppJniRuntime_generateBatch(
    JNIEnv* env, jobject /*thiz*/, jint slot, jstring j_prompt,
    jint max_tokens, jint batch_size) {
    if (!valid_slot(slot)) return env->NewStringUTF("");
    const std::string prompt = to_std_string(env, j_prompt);
    std::lock_guard<std::mutex> guard(g_slot_mutex);
    auto& alloc = g_slots[slot];
    if (!alloc) return env->NewStringUTF("");

#ifdef TROLLIE_HAS_LLAMA_CPP
    const llama_vocab* vocab = llama_model_get_vocab(alloc->model);
    if (!vocab) return env->NewStringUTF("");

    // Clear KV cache cleanly before each new prompt generation
    llama_memory_clear(llama_get_memory(alloc->ctx), true);

    std::vector<llama_token> tokens(prompt.size() + 32);
    int n_tok = llama_tokenize(
        vocab, prompt.c_str(), static_cast<int32_t>(prompt.size()),
        tokens.data(), static_cast<int32_t>(tokens.size()), true, true);
    if (n_tok < 0) {
        tokens.resize(static_cast<size_t>(-n_tok));
        n_tok = llama_tokenize(
            vocab, prompt.c_str(), static_cast<int32_t>(prompt.size()),
            tokens.data(), static_cast<int32_t>(tokens.size()), true, true);
    }
    if (n_tok <= 0) return env->NewStringUTF("");
    tokens.resize(static_cast<size_t>(n_tok));

    // Chunk prompt into slices <= n_batch so long prompts never overflow llama_decode
    const int32_t ctx_batch = std::max<int32_t>(1, static_cast<int32_t>(llama_n_batch(alloc->ctx)));
    const int32_t chunk_cap = batch_size > 0 ? std::min<int32_t>(ctx_batch, batch_size) : ctx_batch;
    for (int32_t offset = 0; offset < n_tok; offset += chunk_cap) {
        const int32_t count = std::min<int32_t>(chunk_cap, n_tok - offset);
        llama_batch batch = llama_batch_get_one(tokens.data() + offset, count);
        if (llama_decode(alloc->ctx, batch) != 0) return env->NewStringUTF("");
    }

    auto* sampler = llama_sampler_init_greedy();
    std::string output;
    const int limit = max_tokens > 0 ? max_tokens : 64;
    for (int i = 0; i < limit; ++i) {
        llama_token next_tok = llama_sampler_sample(sampler, alloc->ctx, -1);
        if (llama_vocab_is_eog(vocab, next_tok)) break;
        char piece[256];
        int n = llama_token_to_piece(vocab, next_tok, piece, sizeof(piece), 0, true);
        if (n > 0) output.append(piece, static_cast<size_t>(n));
        llama_batch step = llama_batch_get_one(&next_tok, 1);
        if (llama_decode(alloc->ctx, step) != 0) break;
    }
    llama_sampler_free(sampler);
    return env->NewStringUTF(output.c_str());
#else
    (void)prompt;
    (void)max_tokens;
    (void)batch_size;
    return env->NewStringUTF("");
#endif
}

JNIEXPORT jlong JNICALL
Java_dev_hexgenie_trollie_mobile_slots_LlamaCppJniRuntime_activeNativeBytes(
    JNIEnv* /*env*/, jobject /*thiz*/) {
    std::lock_guard<std::mutex> guard(g_slot_mutex);
    int64_t total = 0;
    for (const auto& s : g_slots) {
        if (s) total += s->estimated_bytes;
    }
    return static_cast<jlong>(total);
}

JNIEXPORT jint JNICALL
Java_dev_hexgenie_trollie_mobile_slots_LlamaCppJniRuntime_currentThreadId(
    JNIEnv* /*env*/, jobject /*thiz*/) {
    return static_cast<jint>(syscall(SYS_gettid));
}

}  // extern "C"
