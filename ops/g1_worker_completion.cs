// Closed JSON choice decoder for the reviewed Notes fixtures only.
// C ABI pinned to ggml-org/llama.cpp b12977 (1579b02545274244eb159d204218d8dfab37baf0).
// The parent grants one read-only handle. No model path or command is accepted.
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;

internal static class Completion {
    const CallingConvention Abi = CallingConvention.Cdecl;
    const string Lib = "llama.dll";

    [StructLayout(LayoutKind.Sequential)]
    struct ModelParams {
        public IntPtr devices, overrides;
        public int gpuLayers, split, load, lazy, mainGpu;
        public IntPtr tensorSplit, progress, userdata, kvOverrides;
        public byte vocabOnly, checkTensors, extraBufts, noHost, noAlloc, mtp;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct ContextParams {
        public uint context, batch, ubatch, maxSeq, rsSeq, maxOut, outPerSeq;
        public int threads, batchThreads, kind, rope, pooling, attention, flash;
        public float frequency, scale, ext, attn, fast, slow;
        public uint originalContext;
        public IntPtr callback, userdata;
        public int keyType, valueType;
        public UIntPtr cache;
        public float share;
        public IntPtr abort, abortData;
        public byte embeddings, offloadKV, noPerf, offloadOps, swa, unified;
        public IntPtr samplers;
        public UIntPtr samplerCount;
        public IntPtr other;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct Batch {
        public int count;
        public IntPtr tokens, embeddings, positions, seqCounts, seqIds, logits;
    }

    [DllImport("ucrtbase.dll", CallingConvention=Abi)]
    static extern int _open_osfhandle(IntPtr handle, int flags);
    [DllImport("ucrtbase.dll", CallingConvention=Abi)]
    static extern IntPtr _fdopen(int fd, string mode);
    [DllImport("ucrtbase.dll", CallingConvention=Abi)]
    static extern int fclose(IntPtr file);
    [DllImport("ggml.dll", CallingConvention=Abi)]
    static extern IntPtr ggml_backend_load(string file);
    [DllImport("ggml.dll", CallingConvention=Abi)]
    static extern UIntPtr ggml_backend_dev_count();
    [DllImport("ggml.dll", CallingConvention=Abi)]
    static extern IntPtr ggml_backend_dev_get(UIntPtr n);
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern int ggml_backend_dev_type(IntPtr device);
    [UnmanagedFunctionPointer(Abi)]
    delegate void Logger(int level, IntPtr text, IntPtr data);
    static readonly Logger Silent = delegate(int level, IntPtr text, IntPtr data) {};
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern void ggml_log_set(Logger callback, IntPtr data);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern void llama_log_set(Logger callback, IntPtr data);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern void llama_backend_init();
    [DllImport(Lib, CallingConvention=Abi)]
    static extern void llama_backend_free();
    [DllImport(Lib, CallingConvention=Abi)]
    static extern byte llama_supports_gpu_offload();
    [DllImport(Lib, CallingConvention=Abi)]
    static extern ModelParams llama_model_default_params();
    [DllImport(Lib, CallingConvention=Abi)]
    static extern ContextParams llama_context_default_params();
    [DllImport(Lib, CallingConvention=Abi)]
    static extern IntPtr llama_model_load_from_file_ptr(IntPtr file, ModelParams options);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern void llama_model_free(IntPtr model);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern IntPtr llama_model_get_vocab(IntPtr model);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern int llama_vocab_n_tokens(IntPtr vocab);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern int llama_vocab_bos(IntPtr vocab);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern int llama_vocab_eos(IntPtr vocab);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern int llama_tokenize(IntPtr vocab, byte[] bytes, int length, [Out] int[] tokens,
                                     int maxTokens, byte add, byte special);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern IntPtr llama_init_from_model(IntPtr model, ContextParams options);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern void llama_free(IntPtr context);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern uint llama_n_ctx(IntPtr context);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern uint llama_n_ctx_seq(IntPtr context);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern uint llama_n_seq_max(IntPtr context);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern int llama_n_threads(IntPtr context);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern int llama_n_threads_batch(IntPtr context);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern int llama_decode(IntPtr context, Batch batch);
    [DllImport(Lib, CallingConvention=Abi)]
    static extern IntPtr llama_get_logits_ith(IntPtr context, int index);

    static void Require(bool ok) { if (!ok) throw new InvalidDataException(); }

    static int[] Tokenize(IntPtr vocab, byte[] text, int count, bool prompt, int limit) {
        Require(text.Length == count && count > 0);
        int[] ids = new int[prompt ? 2048 : 128];
        int n = llama_tokenize(vocab, text, text.Length, ids, ids.Length, 0, (byte)(prompt ? 1 : 0));
        Require(n > 0 && n <= ids.Length);
        Array.Resize(ref ids, n);
        foreach (int id in ids) Require(id >= 0 && id < limit);
        return ids;
    }

    static byte[] Raw(int[] ids) {
        byte[] raw = new byte[ids.Length * 4];
        Buffer.BlockCopy(ids, 0, raw, 0, raw.Length);
        return raw;
    }

    // Every label combination participates. Reject duplicates and prefix terminals.
    sealed class Node {
        public readonly SortedDictionary<int, Node> branches = new SortedDictionary<int, Node>();
        public bool terminal;
        public void Add(int[] ids) {
            var node = this;
            foreach (int id in ids) {
                Require(!node.terminal);
                Node next;
                if (!node.branches.TryGetValue(id, out next)) {
                    next = new Node();
                    node.branches.Add(id, next);
                }
                node = next;
            }
            Require(!node.terminal && node.branches.Count == 0);
            node.terminal = true;
        }
        public int Choose(Func<int, float> score) {
            float best = float.NegativeInfinity;
            int chosen = -1;
            foreach (int id in branches.Keys) {
                float value = score(id);
                Require(!float.IsNaN(value) && !float.IsInfinity(value));
                if (value > best) { best = value; chosen = id; }
            }
            Require(chosen >= 0);
            return chosen;
        }
    }

    static IntPtr Evaluate(IntPtr ctx, int[] ids) {
        Require(ids.Length > 0 && ids.Length <= 2048);
        var handle = GCHandle.Alloc(ids, GCHandleType.Pinned);
        try {
            var batch = new Batch {count = ids.Length, tokens = handle.AddrOfPinnedObject()};
            Require(llama_decode(ctx, batch) == 0);
            var logits = llama_get_logits_ith(ctx, -1);
            Require(logits != IntPtr.Zero);
            return logits;
        } finally { handle.Free(); }
    }

    static int[] Generate(IntPtr model, int[] prompt, Node node, ContextParams config, out string observed) {
        var ctx = llama_init_from_model(model, config);
        Require(ctx != IntPtr.Zero);
        try {
            Require(llama_n_ctx(ctx) == 4096 && llama_n_ctx_seq(ctx) == 4096 &&
                    llama_n_seq_max(ctx) == 1 && llama_n_threads(ctx) == 1 &&
                    llama_n_threads_batch(ctx) == 1 && llama_supports_gpu_offload() == 0);
            observed = String.Join(",", new object[] { llama_n_ctx(ctx), llama_n_ctx_seq(ctx),
                llama_n_seq_max(ctx), llama_n_threads(ctx), llama_n_threads_batch(ctx),
                llama_supports_gpu_offload() });
            var next = prompt;
            var answer = new List<int>();
            while (!node.terminal) {
                Require(answer.Count < 128);
                IntPtr logits = Evaluate(ctx, next);
                int chosen = node.Choose(delegate(int id) {
                    var value = new float[1];
                    Marshal.Copy(IntPtr.Add(logits, checked(id * 4)), value, 0, 1);
                    return value[0];
                });
                node = node.branches[chosen];
                answer.Add(chosen);
                next = new int[] {chosen};
            }
            return answer.ToArray();
        } finally { llama_free(ctx); }
    }

    // Exercise the actual selector without model weights, including non-first choices.
    static void Probe(Node root, List<int[]> choices) {
        foreach (int[] ids in choices) {
            Node node = root;
            foreach (int expected in ids) {
                int selected = node.Choose(delegate(int id) { return id == expected ? 1f : 0f; });
                Require(selected == expected);
                node = node.branches[selected];
            }
            Require(node.terminal);
        }
    }

    static int Process(IntPtr file, bool vocabOnly, BinaryReader reader, int network) {
        Require(Marshal.SizeOf(typeof(ModelParams)) == 80 && Marshal.SizeOf(typeof(ContextParams)) == 176 &&
                Marshal.SizeOf(typeof(Batch)) == 56 && BitConverter.IsLittleEndian);
        var modelOptions = llama_model_default_params();
        modelOptions.gpuLayers = 0;
        modelOptions.split = 0;
        modelOptions.load = 0; // No mmap or direct I/O. Read only the provided handle.
        modelOptions.lazy = 0;
        modelOptions.vocabOnly = (byte)(vocabOnly ? 1 : 0);
        modelOptions.checkTensors = (byte)(vocabOnly ? 0 : 1);
        modelOptions.extraBufts = 0;
        modelOptions.mtp = 0;
        var config = llama_context_default_params();
        config.context = 4096;
        config.batch = 2048;
        config.ubatch = 128;
        config.maxSeq = 1;
        config.threads = config.batchThreads = 1;
        config.offloadKV = config.offloadOps = 0;
        Require(config.embeddings == 0 && config.samplers == IntPtr.Zero &&
                config.samplerCount == UIntPtr.Zero && config.other == IntPtr.Zero);
        Require(reader.ReadUInt32() == 0x31474748);
        int route = reader.ReadByte();
        Require(route == 1 || route == 2);
        int limit = route == 1 ? 166107 : 200019;
        var model = llama_model_load_from_file_ptr(file, modelOptions);
        if (model == IntPtr.Zero) return 62;
        try {
            IntPtr vocab = llama_model_get_vocab(model);
            Require(vocab != IntPtr.Zero &&
                    llama_vocab_n_tokens(vocab) == (route == 1 ? 166144 : 201088) &&
                    llama_vocab_bos(vocab) == (route == 1 ? 166100 : 199998) &&
                    llama_vocab_eos(vocab) == (route == 1 ? 166101 : 200002));
            int n = reader.ReadUInt16();
            Require(n > 0 && n <= 2048);
            byte[] promptBytes = reader.ReadBytes(n);
            int[] prompt = Tokenize(vocab, promptBytes, n, true, limit);
            Require(prompt.Length == reader.ReadUInt16());
            foreach (int id in prompt) Require(id == reader.ReadInt32());
            int count = reader.ReadByte();
            Require(count == 9 || count == 27);
            var root = new Node();
            var choices = new List<int[]>();
            byte[] fingerprint;
            using (var bytes = new MemoryStream())
            using (var sha = SHA256.Create()) {
                for (int i = 0; i < count; ++i) {
                    int length = reader.ReadByte();
                    Require(length > 0 && length <= 96);
                    byte[] joined = new byte[n+length];
                    Buffer.BlockCopy(promptBytes, 0, joined, 0, n);
                    Require(reader.Read(joined, n, length) == length);
                    int[] all = Tokenize(vocab, joined, joined.Length, true, limit);
                    Require(all.Length > prompt.Length && all.Length - prompt.Length <= 128);
                    for (int j = 0; j < prompt.Length; ++j) Require(prompt[j] == all[j]);
                    int[] ids = new int[all.Length - prompt.Length];
                    Array.Copy(all, prompt.Length, ids, 0, ids.Length);
                    int[] prefix = route == 1 ? new int[] {13,166104,13,13} : new int[] {200005,17196,200008};
                    Require(ids.Length == prefix.Length + (count == 27 ? 17 : 12));
                    for (int j = 0; j < prefix.Length; ++j) Require(ids[j] == prefix[j]);
                    Require(ids[ids.Length-1] == llama_vocab_eos(vocab));
                    root.Add(ids);
                    choices.Add(ids);
                    bytes.WriteByte((byte)ids.Length);
                    byte[] raw = Raw(ids);
                    bytes.Write(raw, 0, raw.Length);
                }
                fingerprint = sha.ComputeHash(bytes.ToArray());
            }
            foreach (byte b in fingerprint) Require(reader.ReadByte() == b);
            Require(reader.BaseStream.Position == reader.BaseStream.Length);
            string output, observed = "-";
            if (vocabOnly) {
                Probe(root, choices);
                output = "-";
            } else {
                var ids = Generate(model, prompt, root, config, out observed);
                output = Convert.ToBase64String(Raw(ids));
            }
            // Separate native observations from options which llama cannot read back.
            string options = String.Join(",", new object[] {modelOptions.gpuLayers, config.offloadKV,
                config.offloadOps, modelOptions.load, modelOptions.checkTensors, modelOptions.vocabOnly});
            Console.WriteLine("G1 {0} {1} {2} {3} {4} {5} {6} {7}", vocabOnly ? "VOCAB" : "IDS",
                              Convert.ToBase64String(Raw(prompt)), Convert.ToBase64String(fingerprint),
                              output, network, observed, options, llama_supports_gpu_offload());
            return 0;
        } finally { llama_model_free(model); }
    }

    public static int Run(string[] args, byte[] packet, int used, int network) {
        int fd = _open_osfhandle(new IntPtr(long.Parse(args[2])), 0x8000); // O_RDONLY | O_BINARY
        if (fd < 0) return 60;
        IntPtr file = _fdopen(fd, "rb");
        if (file == IntPtr.Zero) return 61;
        try {
            // A model must never route log text to the parent or the response parser.
            ggml_log_set(Silent, IntPtr.Zero);
            llama_log_set(Silent, IntPtr.Zero);
            if (ggml_backend_load(Path.GetFullPath("ggml-cpu-x64.dll")) == IntPtr.Zero) return 31;
            llama_backend_init();
            try {
                Require(ggml_backend_dev_count().ToUInt64() == 1 &&
                        ggml_backend_dev_type(ggml_backend_dev_get(UIntPtr.Zero)) == 0 &&
                        llama_supports_gpu_offload() == 0);
                using (var reader = new BinaryReader(new MemoryStream(packet, 0, used, false))) {
                    return Process(file, args[0] == "vocab", reader, network);
                }
            } finally { llama_backend_free(); }
        } finally { fclose(file); }
    }
}
