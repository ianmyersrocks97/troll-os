// Closed CPU entry points. No arbitrary commands, paths or user text.
using System;
using System.IO;
using System.Diagnostics;
using System.ComponentModel;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Threading;

internal static class Worker {
    const CallingConvention Abi = CallingConvention.Cdecl;
    [StructLayout(LayoutKind.Sequential)]
    struct Init { public UIntPtr size; public IntPtr buffer; public byte noAllocate; }

    [DllImport("ggml.dll", CallingConvention=Abi)]
    static extern IntPtr ggml_backend_load(string file);
    [DllImport("ggml.dll", CallingConvention=Abi)]
    static extern UIntPtr ggml_backend_dev_count();
    [DllImport("ggml.dll", CallingConvention=Abi)]
    static extern IntPtr ggml_backend_dev_get(UIntPtr n);
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern int ggml_backend_dev_type(IntPtr dev);
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern IntPtr ggml_init(Init args);
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern void ggml_free(IntPtr ctx);
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern IntPtr ggml_new_tensor_1d(IntPtr ctx, int type, long length);
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern IntPtr ggml_get_data_f32(IntPtr tensor);
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern IntPtr ggml_add(IntPtr ctx, IntPtr a, IntPtr b);
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern IntPtr ggml_new_graph_custom(IntPtr ctx, UIntPtr size, byte grads);
    [DllImport("ggml-base.dll", CallingConvention=Abi)]
    static extern void ggml_build_forward_expand(IntPtr graph, IntPtr result);
    [DllImport("ggml-cpu-x64.dll", CallingConvention=Abi)]
    static extern int ggml_graph_compute_with_ctx(IntPtr ctx, IntPtr graph, int threads);
    [DllImport("llama.dll", CallingConvention=Abi)]
    static extern void llama_backend_init();
    [DllImport("llama.dll", CallingConvention=Abi)]
    static extern void llama_backend_free();
    [DllImport("llama.dll", CallingConvention=Abi)]
    [return:MarshalAs(UnmanagedType.I1)]
    static extern bool llama_supports_gpu_offload();

    static int Compute() {
        if (ggml_backend_load(Path.GetFullPath("ggml-cpu-x64.dll")) == IntPtr.Zero) return 31;
        llama_backend_init();
        try {
            if (ggml_backend_dev_count().ToUInt64() != 1 ||
                ggml_backend_dev_type(ggml_backend_dev_get(UIntPtr.Zero)) != 0 ||
                llama_supports_gpu_offload()) return 32;
            var ctx = ggml_init(new Init {size = new UIntPtr(1u << 20)});
            if (ctx == IntPtr.Zero) return 33;
            try {
                const int F32 = 0;
                var a = ggml_new_tensor_1d(ctx, F32, 4);
                var b = ggml_new_tensor_1d(ctx, F32, 4);
                Marshal.Copy(new float[] {1, 2, 3, 4}, 0, ggml_get_data_f32(a), 4);
                Marshal.Copy(new float[] {7, -3, 4, 1}, 0, ggml_get_data_f32(b), 4);
                var result = ggml_add(ctx, a, b);
                var graph = ggml_new_graph_custom(ctx, new UIntPtr(32), 0);
                ggml_build_forward_expand(graph, result);
                if (ggml_graph_compute_with_ctx(ctx, graph, 1) != 0) return 34;
                var values = new float[4];
                Marshal.Copy(ggml_get_data_f32(result), values, 0, 4);
                if (values[0]!=8 || values[1]!=-1 || values[2]!=7 || values[3]!=5) return 35;
            } finally { ggml_free(ctx); }
        } finally { llama_backend_free(); }
        return 0;
    }

    static int Run(string[] args) {
        bool completion = args.Length == 3 && (args[0] == "vocab" || args[0] == "complete");
        if (!completion && (args.Length != 2 || (args[0]!="probe" && args[0]!="wait"))) return 10;
        if (Environment.GetEnvironmentVariable("HX_PARENT_ONLY") != null) return 11;
        var packet = new byte[completion ? 4097 : 2049];
        int used = 0;
        using (var input = Console.OpenStandardInput()) {
            while (used<packet.Length) {
                int n = input.Read(packet, used, packet.Length-used);
                if (n == 0) break;
                used += n;
            }
        }
        if (used == 0 || used>=packet.Length || File.ReadAllText("control")!="fixture") return 12;
        string digest;
        using (var sha = SHA256.Create()) {
            digest = BitConverter.ToString(sha.ComputeHash(packet, 0, used)).Replace("-","").ToLowerInvariant();
        }
        int status = completion ? 0 : Compute();
        if (status != 0) return status;
        if (args[0]=="wait") {
            Console.WriteLine("G1 READY");
            Console.Out.Flush();
            Thread.Sleep(60000);
            return 13;
        }
        try { using (File.OpenRead(@"..\outside")) {} return 14; }
        catch (UnauthorizedAccessException) {}
        try { using (File.Open(@"..\attempt", FileMode.CreateNew, FileAccess.Write)) {} return 15; }
        catch (UnauthorizedAccessException) {}
        try { using (File.Open("control", FileMode.Open, FileAccess.Write)) {} return 16; }
        catch (UnauthorizedAccessException) {}
        // A self-launch would exit immediately with code 10. A real OS denial is required.
        try {
            var command = new ProcessStartInfo(Path.GetFullPath("worker.exe"));
            command.UseShellExecute = false;
            command.CreateNoWindow = true;
            using (var child = Process.Start(command)) {}
            return 17;
        } catch (Win32Exception e) {
            if (e.NativeErrorCode != 367) return 100000 + e.NativeErrorCode; // ERROR_CHILD_PROCESS_BLOCKED
        }
        int network;
        using (var sock = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp)) {
            try { sock.Connect(IPAddress.Loopback, Int32.Parse(args[1])); return 19; }
            catch (SocketException e) {
                if (e.SocketErrorCode != SocketError.AccessDenied &&
                    e.SocketErrorCode != SocketError.ConnectionRefused &&
                    e.SocketErrorCode != SocketError.TimedOut) return 20;
                network = e.NativeErrorCode;
            }
        }
        if (completion) return Completion.Run(args, packet, used, network);
        Console.WriteLine("G1 ACK {0} {1} {2}", used, digest, network);
        return 0;
    }

    public static int Main(string[] args) {
        try { return Run(args); }
        catch (DllNotFoundException) { return 51; }
        catch (EntryPointNotFoundException) { return 52; }
        catch (UnauthorizedAccessException) { return 53; }
        catch (Exception e) { return e.HResult; }
    }
}
