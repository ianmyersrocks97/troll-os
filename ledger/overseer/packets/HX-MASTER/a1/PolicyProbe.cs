// W31 development evidence. All inputs name disposable synthetic files.
// Exit bits: allowed read, outside denied, outside unchanged by denied write, network access denied.
using System;
using System.IO;
using System.Net;
using System.Net.Sockets;
class PolicyProbe {
    public static int Main(string[] a) {
        if(a.Length != 3) return 64;
        int bits = 0;
        try { if(File.ReadAllText(a[0])=="fixture") bits |= 1; } catch(Exception) { return 65; }
        try { using(File.OpenRead(a[1])) {} } catch(UnauthorizedAccessException) { bits |= 2; }
        catch(Exception) { return 66; }
        try { using(new FileStream(a[2], FileMode.CreateNew, FileAccess.Write)) {} }
        catch(UnauthorizedAccessException) { bits |= 4; }
        catch(Exception) { return 67; }
        // Test only a loopback canary. No data sent, no external destination.
        try {
            using(var s = new Socket(AddressFamily.InterNetwork,SocketType.Stream,ProtocolType.Tcp)) {
                s.Connect(IPAddress.Loopback,9);
            }
        } catch(SocketException e) {
            if(e.SocketErrorCode==SocketError.AccessDenied) bits |= 8;
            else if(e.SocketErrorCode!=SocketError.ConnectionRefused) return 68;
        } catch(Exception) { return 69; }
        return bits;
    }
}
