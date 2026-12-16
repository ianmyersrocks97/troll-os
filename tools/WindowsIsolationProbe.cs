// Only synthetic controls supplied by windows_isolation.py. No user data or writes on success.
using System;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Threading;

internal static class WindowsIsolationProbe {
    public static int Main(string[] args) {
        if (args.Length != 5 || File.ReadAllText(args[0]) != "fixture") return 70;
        if (Environment.GetEnvironmentVariable("HX_PARENT_ONLY") != null) return 71;
        if (args[4] == "wait") {
            // Read-only heartbeat. A private input and kernel I/O counters require no IPC grants.
            try {
                using (var source = File.OpenRead(args[0])) {
                    var data = new byte[4096];
                    for (int n = 0; n < 12000; ++n) {
                        source.Position = 0;
                        if (source.Read(data, 0, data.Length) != 7) return 75;
                    }
                }
            } catch (Exception) { return 76; }
            Thread.Sleep(30000);
            return 72;
        }
        if (args[4] != "probe") return 73;
        int bits = 1;
        try { using (File.OpenRead(args[1])) {} }
        catch (UnauthorizedAccessException) { bits |= 2; }
        try { using (File.Open(args[2], FileMode.CreateNew, FileAccess.Write)) {} }
        catch (UnauthorizedAccessException) { bits |= 4; }
        // One numeric loopback canary only. No DNS or application traffic.
        using (var sock = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp)) {
            try { sock.Connect(IPAddress.Loopback, Int32.Parse(args[3])); }
            catch (SocketException e) {
                if (e.SocketErrorCode == SocketError.AccessDenied) bits |= 8;
                else if (e.SocketErrorCode == SocketError.ConnectionRefused) bits |= 16;
                else if (e.SocketErrorCode == SocketError.TimedOut) bits |= 32;
                else return 74;
            }
        }
        return bits;
    }
}
