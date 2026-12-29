using System;
using System.Collections.Concurrent;
using System.Threading;
using UnityEngine;

namespace TrollOS.Gore
{
    [Serializable]
    public sealed class GoreTrigger
    {
        public string @event = "gore_trigger";
        public string type;
        public float[] position;
        public float[] normal;
        public float force;
        public string source;

        public Vector3 Position => new(position[0], position[1], position[2]);
        public Vector3 Normal => new(normal[0], normal[1], normal[2]);
        public bool Valid =>
            @event == "gore_trigger" &&
            (type is "slice" or "gib" or "splatter" or "tear") &&
            (source is "haunt_ar" or "troll_os") &&
            IsVector(position) && IsVector(normal) && (normal[0] != 0 || normal[1] != 0 || normal[2] != 0) &&
            float.IsFinite(force) && force >= 0 && force <= 1024;

        static bool IsVector(float[] values) => values is { Length: 3 } &&
            float.IsFinite(values[0]) && float.IsFinite(values[1]) && float.IsFinite(values[2]);
    }

    public interface IHiveGoreTransport
    {
        event Action<string> Received;
        void Send(string message);
    }

    [DisallowMultipleComponent]
    public sealed class HiveGoreBridge : MonoBehaviour
    {
        [SerializeField] MonoBehaviour transportBehaviour;
        [SerializeField] Transform sharedOrigin;
        [SerializeField] ARBloodDecalPool decals;
        [SerializeField] bool manageRelaySubscription;

        const int MaxPending = 128;
        readonly ConcurrentQueue<string> incoming = new();
        int pending;
        IHiveGoreTransport transport;
        bool listening;

        public event Action<GoreTrigger> TriggerReceived;
        public event Action<string> TriggerSent;

        public void Bind(IHiveGoreTransport channel, bool optInToLocalRelay = false)
        {
            Unsubscribe();
            transport = channel;
            manageRelaySubscription = optInToLocalRelay;
            if (isActiveAndEnabled) Subscribe();
        }

        public void RefreshRelaySubscription()
        {
            if (listening && manageRelaySubscription)
                transport.Send("{\"type\":\"gore_subscribe\",\"source\":\"haunt_ar\"}");
        }

        public void SetSharedOrigin(Transform origin) => sharedOrigin = origin;
        public void SetDecals(ARBloodDecalPool pool) => decals = pool;

        void OnEnable()
        {
            transport ??= transportBehaviour as IHiveGoreTransport;
            Subscribe();
        }

        void OnDisable()
        {
            Unsubscribe();
            while (incoming.TryDequeue(out _)) Interlocked.Decrement(ref pending);
        }

        void Subscribe()
        {
            if (transport == null || listening) return;
            listening = true;
            transport.Received += Enqueue;
            RefreshRelaySubscription();
        }

        void Unsubscribe()
        {
            if (!listening) return;
            transport.Received -= Enqueue;
            listening = false;
            if (manageRelaySubscription) transport.Send("{\"type\":\"gore_unsubscribe\"}");
        }

        void Enqueue(string json)
        {
            if (string.IsNullOrWhiteSpace(json) || json.Length > 4096) return;
            if (Interlocked.Increment(ref pending) > MaxPending)
            {
                Interlocked.Decrement(ref pending);
                return;
            }
            incoming.Enqueue(json);
        }

        void Update()
        {
            for (var i = 0; i < 24 && incoming.TryDequeue(out var json); i++)
            {
                Interlocked.Decrement(ref pending);
                Consume(json);
            }
        }

        public bool Consume(string json)
        {
            if (string.IsNullOrWhiteSpace(json) || json.Length > 4096) return false;
            GoreTrigger value;
            try { value = JsonUtility.FromJson<GoreTrigger>(json); }
            catch (ArgumentException) { return false; }
            if (value == null || !value.Valid || value.source != "troll_os") return false;
            var position = sharedOrigin ? sharedOrigin.TransformPoint(value.Position) : value.Position;
            var normal = sharedOrigin ? sharedOrigin.TransformDirection(value.Normal) : value.Normal;
            decals?.Place(position, normal, Mathf.Clamp(.16f + value.force * .015f, .16f, .85f));
            TriggerReceived?.Invoke(value);
            return true;
        }

        public string Send(string type, Vector3 position, Vector3 normal, float force)
        {
            if (sharedOrigin)
            {
                position = sharedOrigin.InverseTransformPoint(position);
                normal = sharedOrigin.InverseTransformDirection(normal);
            }
            var value = new GoreTrigger
            {
                type = type,
                position = new[] { position.x, position.y, position.z },
                normal = new[] { normal.x, normal.y, normal.z },
                force = force,
                source = "haunt_ar"
            };
            if (!value.Valid) return null;
            var json = JsonUtility.ToJson(value);
            transport?.Send(json);
            TriggerSent?.Invoke(json);
            return json;
        }
    }
}
