// G1, b12977. No llama.cpp library is linked or called. The named C++ types below
// are checked against declarations from the hash-pinned public headers.
#include <cstddef>
#include <cstdio>
#include <cstdint>
#include <type_traits>
#include <fcntl.h>
#include <io.h>
#include "llama.h"

static_assert(sizeof(void*) == 8 && sizeof(size_t) == 8 && sizeof(intptr_t) == 8);
static_assert(sizeof(bool) == 1 && sizeof(float) == 4 && sizeof(int) == 4);
static_assert(std::is_same_v<llama_token, int32_t> && std::is_same_v<llama_pos, int32_t>
              && std::is_same_v<llama_seq_id, int32_t>);
static_assert(LLAMA_SPLIT_MODE_NONE == 0 && LLAMA_LOAD_MODE_NONE == 0 && LLAMA_LAZY_MODE_OFF == 0);
static_assert(GGML_TYPE_F32 == 0 && GGML_STATUS_SUCCESS == 0 && GGML_BACKEND_DEVICE_TYPE_CPU == 0);
static_assert(_O_RDONLY == 0 && _O_BINARY == 0x8000);
static_assert(sizeof(enum ggml_status) == 4 && sizeof(enum ggml_backend_dev_type) == 4);
static_assert(sizeof(enum ggml_log_level) == 4);
static_assert(std::is_same_v<ggml_log_callback, void (__cdecl *)(enum ggml_log_level, const char*, void*)>);

#define STRUCT(native, managed) using T = native; \
    static_assert(std::is_standard_layout_v<T> && std::is_trivially_copyable_v<T>); \
    std::printf("S|%s|%s|%zu|%zu\n", #native, #managed, sizeof(T), alignof(T))
#define FIELD(name, managed, type) \
    static_assert(std::is_same_v<decltype(T::name), type>); \
    std::printf("F|%s|%s|%zu|%zu|%s\n", #name, #managed, offsetof(T, name), sizeof(T::name), #type)
#define API(lib, name, result, ...) \
    static_assert(std::is_same_v<decltype(&name), result (__cdecl *)(__VA_ARGS__)>); \
    std::printf("P|%s|%s|%s|%s\n", lib, #name, #result, #__VA_ARGS__)

int main() {
    {
        STRUCT(ggml_init_params, Init);
        FIELD(mem_size, size, size_t);
        FIELD(mem_buffer, buffer, void*);
        FIELD(no_alloc, noAllocate, bool);
    }
    {
        STRUCT(llama_model_params, ModelParams);
        FIELD(devices, devices, ggml_backend_dev_t*);
        FIELD(tensor_buft_overrides, overrides, const llama_model_tensor_buft_override*);
        FIELD(n_gpu_layers, gpuLayers, int32_t);
        FIELD(split_mode, split, enum llama_split_mode);
        FIELD(load_mode, load, enum llama_load_mode);
        FIELD(lazy_mode, lazy, enum llama_lazy_mode);
        FIELD(main_gpu, mainGpu, int32_t);
        FIELD(tensor_split, tensorSplit, const float*);
        FIELD(progress_callback, progress, llama_progress_callback);
        FIELD(progress_callback_user_data, userdata, void*);
        FIELD(kv_overrides, kvOverrides, const llama_model_kv_override*);
        FIELD(vocab_only, vocabOnly, bool);
        FIELD(check_tensors, checkTensors, bool);
        FIELD(use_extra_bufts, extraBufts, bool);
        FIELD(no_host, noHost, bool);
        FIELD(no_alloc, noAlloc, bool);
        FIELD(load_mtp, mtp, bool);
    }
    {
        STRUCT(llama_context_params, ContextParams);
        FIELD(n_ctx, context, uint32_t);
        FIELD(n_batch, batch, uint32_t);
        FIELD(n_ubatch, ubatch, uint32_t);
        FIELD(n_seq_max, maxSeq, uint32_t);
        FIELD(n_rs_seq, rsSeq, uint32_t);
        FIELD(n_outputs_max, maxOut, uint32_t);
        FIELD(n_outputs_max_per_seq, outPerSeq, uint32_t);
        FIELD(n_threads, threads, int32_t);
        FIELD(n_threads_batch, batchThreads, int32_t);
        FIELD(ctx_type, kind, enum llama_context_type);
        FIELD(rope_scaling_type, rope, enum llama_rope_scaling_type);
        FIELD(pooling_type, pooling, enum llama_pooling_type);
        FIELD(attention_type, attention, enum llama_attention_type);
        FIELD(flash_attn_type, flash, enum llama_flash_attn_type);
        FIELD(rope_freq_base, frequency, float);
        FIELD(rope_freq_scale, scale, float);
        FIELD(yarn_ext_factor, ext, float);
        FIELD(yarn_attn_factor, attn, float);
        FIELD(yarn_beta_fast, fast, float);
        FIELD(yarn_beta_slow, slow, float);
        FIELD(yarn_orig_ctx, originalContext, uint32_t);
        FIELD(cb_eval, callback, ggml_backend_sched_eval_callback);
        FIELD(cb_eval_user_data, userdata, void*);
        FIELD(type_k, keyType, enum ggml_type);
        FIELD(type_v, valueType, enum ggml_type);
        FIELD(moe_cache_size, cache, size_t);
        FIELD(moe_cache_cpu_share, share, float);
        FIELD(abort_callback, abort, ggml_abort_callback);
        FIELD(abort_callback_data, abortData, void*);
        FIELD(embeddings, embeddings, bool);
        FIELD(offload_kqv, offloadKV, bool);
        FIELD(no_perf, noPerf, bool);
        FIELD(op_offload, offloadOps, bool);
        FIELD(swa_full, swa, bool);
        FIELD(kv_unified, unified, bool);
        FIELD(samplers, samplers, llama_sampler_seq_config*);
        FIELD(n_samplers, samplerCount, size_t);
        FIELD(ctx_other, other, llama_context*);
    }
    {
        STRUCT(llama_batch, Batch);
        FIELD(n_tokens, count, int32_t);
        FIELD(token, tokens, llama_token*);
        FIELD(embd, embeddings, float*);
        FIELD(pos, positions, llama_pos*);
        FIELD(n_seq_id, seqCounts, int32_t*);
        FIELD(seq_id, seqIds, llama_seq_id**);
        FIELD(logits, logits, int8_t*);
    }

    API("ucrtbase.dll", _open_osfhandle, int, intptr_t, int);
    API("ucrtbase.dll", _fdopen, FILE*, int, const char*);
    API("ucrtbase.dll", fclose, int, FILE*);
    API("ggml.dll", ggml_backend_load, ggml_backend_reg_t, const char*);
    API("ggml.dll", ggml_backend_dev_count, size_t, void);
    API("ggml.dll", ggml_backend_dev_get, ggml_backend_dev_t, size_t);
    API("ggml-base.dll", ggml_backend_dev_type, enum ggml_backend_dev_type, ggml_backend_dev_t);
    API("ggml-base.dll", ggml_init, ggml_context*, ggml_init_params);
    API("ggml-base.dll", ggml_free, void, ggml_context*);
    API("ggml-base.dll", ggml_new_tensor_1d, ggml_tensor*, ggml_context*, enum ggml_type, int64_t);
    API("ggml-base.dll", ggml_get_data_f32, float*, const ggml_tensor*);
    API("ggml-base.dll", ggml_add, ggml_tensor*, ggml_context*, ggml_tensor*, ggml_tensor*);
    API("ggml-base.dll", ggml_new_graph_custom, ggml_cgraph*, ggml_context*, size_t, bool);
    API("ggml-base.dll", ggml_build_forward_expand, void, ggml_cgraph*, ggml_tensor*);
    API("ggml-base.dll", ggml_log_set, void, ggml_log_callback, void*);
    API("ggml-cpu-x64.dll", ggml_graph_compute_with_ctx, enum ggml_status, ggml_context*, ggml_cgraph*, int);
    API("llama.dll", llama_log_set, void, ggml_log_callback, void*);
    API("llama.dll", llama_backend_init, void, void);
    API("llama.dll", llama_backend_free, void, void);
    API("llama.dll", llama_supports_gpu_offload, bool, void);
    API("llama.dll", llama_model_default_params, llama_model_params, void);
    API("llama.dll", llama_context_default_params, llama_context_params, void);
    API("llama.dll", llama_model_load_from_file_ptr, llama_model*, FILE*, llama_model_params);
    API("llama.dll", llama_model_free, void, llama_model*);
    API("llama.dll", llama_model_get_vocab, const llama_vocab*, const llama_model*);
    API("llama.dll", llama_vocab_n_tokens, int32_t, const llama_vocab*);
    API("llama.dll", llama_vocab_bos, llama_token, const llama_vocab*);
    API("llama.dll", llama_vocab_eos, llama_token, const llama_vocab*);
    API("llama.dll", llama_tokenize, int32_t, const llama_vocab*, const char*, int32_t, llama_token*, int32_t, bool, bool);
    API("llama.dll", llama_init_from_model, llama_context*, llama_model*, llama_context_params);
    API("llama.dll", llama_free, void, llama_context*);
    API("llama.dll", llama_n_ctx, uint32_t, const llama_context*);
    API("llama.dll", llama_n_ctx_seq, uint32_t, const llama_context*);
    API("llama.dll", llama_n_seq_max, uint32_t, const llama_context*);
    API("llama.dll", llama_n_threads, int32_t, llama_context*);
    API("llama.dll", llama_n_threads_batch, int32_t, llama_context*);
    // This revision still exposes the old batch-by-value entry point.
#pragma warning(push)
#pragma warning(disable:4996)
    API("llama.dll", llama_decode, int32_t, llama_context*, llama_batch);
#pragma warning(pop)
    API("llama.dll", llama_get_logits_ith, float*, llama_context*, int32_t);
}
