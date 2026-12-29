using System;
using System.Diagnostics;
using System.IO;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using UnityEditor;
using UnityEngine;
using Object = UnityEngine.Object;

namespace TrollOS.Gore.Tests
{
    // This fixture is copied into Assets/Editor in the isolated test project.
    public static class LiveGoreRelay
    {
        const int Port = 18876;
        const string Subscribe = "{\"type\":\"gore_subscribe\",\"source\":\"haunt_ar\"}";
        const string Unsubscribe = "{\"type\":\"gore_unsubscribe\"}";

        [Serializable]
        sealed class SessionDescriptor
        {
            public int port;
            public string token;
        }

        [Serializable]
        sealed class Control
        {
            public string type;
            public string source;
            public bool active;
        }

        [Serializable]
        sealed class Receipt
        {
            public bool pass;
            public bool subscriptionAck;
            public bool returned;
            public int echoCount;
            public int sentBytes;
            public string receivedType;
            public string receivedSource;
            public long connectedAt;
            public long subscribedAt;
            public long sentAt;
            public long returnedAt;
            public long startedAt;
            public long finishedAt;
            public long websocketConnectMs;
            public long subscriptionMs;
            public long roundTripMs;
            public string failurePhase;
            public string failureKind;
        }

        sealed class RelaySocket : IHiveGoreTransport, IDisposable
        {
            readonly ClientWebSocket socket = new();
            readonly byte[] buffer = new byte[4096];
            public event Action<string> Received;

            public void Connect(string token)
            {
                socket.Options.SetRequestHeader("Origin", "http://127.0.0.1:" + Port);
                socket.Options.SetRequestHeader("X-HG-Telemetry-Token", token);
                using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(10));
                socket.ConnectAsync(new Uri("ws://127.0.0.1:" + Port + "/"), timeout.Token)
                    .GetAwaiter().GetResult();
            }

            public void Send(string message)
            {
                var bytes = Encoding.UTF8.GetBytes(message);
                if (bytes.Length > buffer.Length) throw new InvalidDataException("Oversized fixture message.");
                using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(5));
                socket.SendAsync(new ArraySegment<byte>(bytes), WebSocketMessageType.Text, true, timeout.Token)
                    .GetAwaiter().GetResult();
            }

            public string Read(CancellationToken cancellation)
            {
                using var message = new MemoryStream();
                WebSocketReceiveResult frame;
                do
                {
                    frame = socket.ReceiveAsync(new ArraySegment<byte>(buffer), cancellation).GetAwaiter().GetResult();
                    if (frame.MessageType != WebSocketMessageType.Text ||
                        message.Length + frame.Count > buffer.Length)
                        throw new InvalidDataException("Unexpected fixture frame.");
                    message.Write(buffer, 0, frame.Count);
                } while (!frame.EndOfMessage);
                var json = Encoding.UTF8.GetString(message.ToArray());
                Received?.Invoke(json);
                return json;
            }

            public void Dispose()
            {
                try
                {
                    if (socket.State == WebSocketState.Open)
                    {
                        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(2));
                        socket.CloseOutputAsync(WebSocketCloseStatus.NormalClosure, "done", timeout.Token)
                            .GetAwaiter().GetResult();
                    }
                }
                catch (Exception)
                {
                    // Local fixture teardown. Never surface WebSocket exception text.
                }
                finally { socket.Dispose(); }
            }
        }

        static long UtcMs() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();

        public static void Run()
        {
            var receipt = new Receipt { startedAt = UtcMs() };
            var phase = "descriptor";
            try
            {
                var descriptor = Environment.GetEnvironmentVariable("TROLL_GORE_RELAY_DESCRIPTOR");
                var settings = JsonUtility.FromJson<SessionDescriptor>(File.ReadAllText(descriptor));
                if (settings == null || settings.port != Port || string.IsNullOrWhiteSpace(settings.token))
                    throw new InvalidDataException("Descriptor does not match the isolated relay.");
                var watch = Stopwatch.StartNew();
                using var adapter = new RelaySocket();
                phase = "connect";
                adapter.Connect(settings.token);
                settings.token = null;
                receipt.connectedAt = UtcMs();
                receipt.websocketConnectMs = watch.ElapsedMilliseconds;

                phase = "subscription";
                watch.Restart();
                adapter.Send(Subscribe);
                using (var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(12)))
                {
                    while (!receipt.subscriptionAck)
                    {
                        var data = JsonUtility.FromJson<Control>(adapter.Read(timeout.Token));
                        receipt.subscriptionAck = data?.type == "gore_subscription" && data.active && data.source == "haunt_ar";
                    }
                }
                receipt.subscribedAt = UtcMs();
                receipt.subscriptionMs = watch.ElapsedMilliseconds;

                phase = "send";
                var holder = new GameObject("Editor-only HIVE gore relay");
                try
                {
                    var bridge = holder.AddComponent<HiveGoreBridge>();
                    bridge.Bind(adapter);

                    phase = "browser baseline";
                    var proofFolder = Path.GetDirectoryName(Environment.GetEnvironmentVariable("TROLL_GORE_RELAY_EDITOR_PROOF"));
                    File.WriteAllText(Path.Combine(proofFolder, "editor-ready"), "subscribed");
                    var release = Path.Combine(proofFolder, "browser-ready");
                    watch.Restart();
                    while (!File.Exists(release))
                    {
                        if (watch.Elapsed > TimeSpan.FromSeconds(45)) throw new TimeoutException();
                        Thread.Sleep(10);
                    }

                    phase = "send";
                    receipt.sentAt = UtcMs();
                    var serialized = bridge.Send("splatter", new Vector3(0, 1.16f, 0), Vector3.up, 12.5f);
                    if (string.IsNullOrEmpty(serialized)) throw new InvalidDataException("Missing Unity serialization.");
                    receipt.sentBytes = Encoding.UTF8.GetByteCount(serialized);
                    watch.Restart();

                    phase = "return";
                    using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(35));
                    while (!receipt.returned)
                    {
                        var json = adapter.Read(timeout.Token);
                        var candidate = JsonUtility.FromJson<GoreTrigger>(json);
                        if (candidate?.@event != "gore_trigger" || !candidate.Valid) continue;
                        if (candidate.source == "haunt_ar")
                        {
                            receipt.echoCount++;
                            continue;
                        }
                        if (candidate.type == "splatter" && bridge.Consume(json))
                        {
                            receipt.returned = true;
                            receipt.receivedType = candidate.type;
                            receipt.receivedSource = candidate.source;
                            receipt.returnedAt = UtcMs();
                            receipt.roundTripMs = watch.ElapsedMilliseconds;
                        }
                    }
                    adapter.Send(Unsubscribe);
                    receipt.pass = receipt.echoCount == 0;
                }
                finally { Object.DestroyImmediate(holder); }
            }
            catch (Exception failure)
            {
                receipt.failurePhase = phase;
                receipt.failureKind = failure.GetType().Name;
            }
            finally
            {
                receipt.finishedAt = UtcMs();
                var output = Environment.GetEnvironmentVariable("TROLL_GORE_RELAY_EDITOR_PROOF");
                if (!string.IsNullOrEmpty(output)) File.WriteAllText(output, JsonUtility.ToJson(receipt, true));
                EditorApplication.Exit(receipt.pass ? 0 : 1);
            }
        }
    }
}
