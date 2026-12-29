// One recording in, one line of facts and the words out. Nothing else: no files but the model, no network, no microphone.
//   troll-listen MODEL THREADS < raw 16 kHz mono 16-bit PCM, up to 30 seconds
//   {"no_speech":0.01,"logprob":-0.21,"tokens":12}
//   the words
// scaffold/voice/whisper_local.py checks this program and the model before it starts it, and judges what comes out.
#include "whisper.h"

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <sys/resource.h>
#include <vector>

static void limit(int what, rlim_t most) {
    const rlimit r{most, most};
    if (setrlimit(what, &r) != 0) std::exit(3);
}

int main(int argc, char ** argv) {
    const int threads = argc == 3 ? std::atoi(argv[2]) : 0;
    if (threads < 1 || threads > 16) return 2;
    limit(RLIMIT_CORE, 0);   // never leave speech in a crash file
    limit(RLIMIT_FSIZE, 0);  // stdout is a pipe; no file can be written
    limit(RLIMIT_AS, rlim_t(1536) << 20);
    limit(RLIMIT_CPU, 120);

    std::vector<int16_t> pcm(30 * WHISPER_SAMPLE_RATE + 1);
    const size_t n = std::fread(pcm.data(), 2, pcm.size(), stdin);
    if (n == 0 || n == pcm.size()) return 2;
    std::vector<float> sound(n < 17600 ? 17600 : n, 0.0f);  // Whisper wants a little over a second
    for (size_t i = 0; i < n; ++i) sound[i] = pcm[i] / 32768.0f;

    whisper_log_set([](ggml_log_level, const char *, void *) {}, nullptr);
    auto setup = whisper_context_default_params();
    setup.use_gpu = false;
    whisper_context * ctx = whisper_init_from_file_with_params(argv[1], setup);
    if (!ctx) return 4;

    auto p = whisper_full_default_params(WHISPER_SAMPLING_BEAM_SEARCH);
    p.beam_search.beam_size = 5;
    p.n_threads = threads;
    p.language = "en";
    p.no_context = p.no_timestamps = p.single_segment = p.suppress_blank = p.suppress_nst = true;
    p.print_progress = p.print_realtime = p.print_special = p.print_timestamps = false;
    p.temperature_inc = 0.0f;  // no second guesses at a higher temperature: that is where invented text comes from
    p.max_tokens = 200;
    if (whisper_full(ctx, p, sound.data(), int(sound.size())) != 0) return 5;

    std::string text;
    double logs = 0, silent = 0;
    int tokens = 0;
    for (int s = 0; s < whisper_full_n_segments(ctx); ++s) {
        text += whisper_full_get_segment_text(ctx, s);
        silent = std::fmax(silent, whisper_full_get_segment_no_speech_prob(ctx, s));
        for (int t = 0; t < whisper_full_n_tokens(ctx, s); ++t, ++tokens)
            logs += std::log(std::fmax(whisper_full_get_token_p(ctx, s, t), 1e-9f));
    }
    std::printf("{\"no_speech\":%.4f,\"logprob\":%.4f,\"tokens\":%d}\n%s\n", silent, tokens ? logs / tokens : 0.0, tokens, text.c_str());
    std::fflush(stdout);
    std::_Exit(0);  // the process is over; freeing 200 MB first only costs time
}
