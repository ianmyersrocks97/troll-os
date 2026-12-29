using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace TrollOS.Gore
{
    [DisallowMultipleComponent]
    public sealed class ARPooledLimbEffects : MonoBehaviour
    {
        sealed class LimbSlot
        {
            public GameObject Object;
            public MeshFilter Filter;
            public MeshRenderer Renderer;
            public Rigidbody Body;
            public BoxCollider Collider;
            public Mesh OwnedMesh;
            public float Expires;
        }

        [SerializeField, Range(2, 24)] int limbCapacity = 12;
        [SerializeField, Range(1, 10)] int sprayCapacity = 5;
        [SerializeField] float limbLifetime = 12;
        [SerializeField] Material interior;
        [SerializeField] Material sprayMaterial;
        [SerializeField] ARBloodDecalPool decals;

        LimbSlot[] limbs;
        ParticleSystem[] sprays;
        Material ownedInterior;
        Material ownedSpray;
        Texture2D wetNormal;
        int limbNext;
        int sprayNext;

        public int ActiveLimbs
        {
            get
            {
                var count = 0;
                if (limbs != null) foreach (var limb in limbs) if (limb.Object.activeSelf) count++;
                return count;
            }
        }
        public int LimbCapacity => Mathf.Clamp(limbCapacity, 2, 24);
        public int ActiveParticles
        {
            get
            {
                var count = 0;
                if (sprays != null) foreach (var spray in sprays) count += spray.particleCount;
                return count;
            }
        }

        public Material Interior
        {
            get
            {
                if (interior) return interior;
                if (ownedInterior) return ownedInterior;
                var shader = Shader.Find("Universal Render Pipeline/Lit");
                if (!shader) throw new System.InvalidOperationException("URP Lit shader missing.");
                ownedInterior = new Material(shader) { name = "Internal Gore PBR" };
                ownedInterior.SetColor("_BaseColor", new Color(.23f, .012f, .034f));
                ownedInterior.SetFloat("_Smoothness", .77f);
                ownedInterior.SetFloat("_Metallic", 0);
                ownedInterior.EnableKeyword("_NORMALMAP");
                wetNormal = new Texture2D(32, 32, TextureFormat.RGBA32, true, true) { wrapMode = TextureWrapMode.Repeat };
                var data = new Color32[32 * 32];
                for (var y = 0; y < 32; y++)
                    for (var x = 0; x < 32; x++)
                    {
                        var nx = Mathf.Sin((x * 3 + y * 2) * Mathf.PI / 16) * .27f;
                        var ny = Mathf.Cos((y * 4 + x) * Mathf.PI / 16) * .31f;
                        data[y * 32 + x] = new Color(nx * .5f + .5f, ny * .5f + .5f,
                            Mathf.Sqrt(1 - nx * nx - ny * ny) * .5f + .5f, 1);
                    }
                wetNormal.SetPixels32(data);
                wetNormal.Apply(true, true);
                ownedInterior.SetTexture("_BumpMap", wetNormal);
                ownedInterior.SetFloat("_BumpScale", .58f);
                return ownedInterior;
            }
        }

        public void SetDecals(ARBloodDecalPool pool) => decals = pool;

        void EnsureLimbs()
        {
            if (limbs != null) return;
            limbs = new LimbSlot[LimbCapacity];
            for (var i = 0; i < limbs.Length; i++)
            {
                var obj = new GameObject($"Pooled gore limb {i + 1}");
                obj.transform.SetParent(transform, false);
                obj.SetActive(false);
                var body = obj.AddComponent<Rigidbody>();
                body.interpolation = RigidbodyInterpolation.Interpolate;
                body.collisionDetectionMode = CollisionDetectionMode.ContinuousSpeculative;
                limbs[i] = new LimbSlot
                {
                    Object = obj,
                    Filter = obj.AddComponent<MeshFilter>(),
                    Renderer = obj.AddComponent<MeshRenderer>(),
                    Body = body,
                    Collider = obj.AddComponent<BoxCollider>()
                };
            }
        }

        void EnsureSprays()
        {
            if (sprays != null) return;
            var material = sprayMaterial;
            if (!material)
            {
                var shader = Resources.Load<Shader>("TrollOS.Gore/GoreParticle");
                if (!shader) throw new System.InvalidOperationException("Gore particle shader missing.");
                ownedSpray = new Material(shader) { name = "Pooled gore spray" };
                material = ownedSpray;
            }
            sprays = new ParticleSystem[Mathf.Clamp(sprayCapacity, 1, 10)];
            for (var i = 0; i < sprays.Length; i++)
            {
                var obj = new GameObject($"Pooled gore spray {i + 1}");
                obj.transform.SetParent(transform, false);
                var system = obj.AddComponent<ParticleSystem>();
                system.Stop(true, ParticleSystemStopBehavior.StopEmittingAndClear);
                var main = system.main;
                main.playOnAwake = false;
                main.loop = false;
                main.duration = .21f;
                main.maxParticles = 48;
                main.startLifetime = new ParticleSystem.MinMaxCurve(.19f, .75f);
                main.startSize = new ParticleSystem.MinMaxCurve(.011f, .046f);
                main.startColor = new Color(.39f, .025f, .055f, .9f);
                main.gravityModifier = 1.1f;
                main.simulationSpace = ParticleSystemSimulationSpace.World;
                var emission = system.emission;
                emission.rateOverTime = 0;
                var shape = system.shape;
                shape.shapeType = ParticleSystemShapeType.Cone;
                shape.angle = 19;
                shape.radius = .018f;
                var collision = system.collision;
                collision.enabled = true;
                collision.type = ParticleSystemCollisionType.World;
                collision.quality = ParticleSystemCollisionQuality.Medium;
                collision.radiusScale = .3f;
                collision.maxCollisionShapes = 32;
                collision.sendCollisionMessages = true;
                var r = system.GetComponent<ParticleSystemRenderer>();
                r.sharedMaterial = material;
                r.shadowCastingMode = ShadowCastingMode.Off;
                var relay = obj.AddComponent<ARSprayCollision>();
                relay.System = system;
                relay.Owner = this;
                sprays[i] = system;
            }
        }

        public GameObject SpawnLimb(Mesh mesh, Material[] materials, Transform pose,
            bool ownsMesh, Vector3 velocity, Vector3 angularVelocity)
        {
            EnsureLimbs();
            var slot = limbs[limbNext++ % limbs.Length];
            if (limbNext >= limbs.Length) limbNext = 0;
            Release(slot);
            slot.Filter.sharedMesh = mesh;
            slot.OwnedMesh = ownsMesh ? mesh : null;
            slot.Renderer.sharedMaterials = materials;
            slot.Renderer.shadowCastingMode = ShadowCastingMode.Off;
            slot.Object.transform.SetPositionAndRotation(pose.position, pose.rotation);
            slot.Object.transform.localScale = pose.lossyScale;
            slot.Collider.center = mesh.bounds.center;
            var size = mesh.bounds.size;
            slot.Collider.size = new Vector3(Mathf.Max(.04f, size.x), Mathf.Max(.04f, size.y), Mathf.Max(.04f, size.z));
            slot.Expires = Time.unscaledTime + Mathf.Clamp(limbLifetime, .25f, 30);
            slot.Object.SetActive(true);
            slot.Body.linearVelocity = velocity;
            slot.Body.angularVelocity = angularVelocity;
            return slot.Object;
        }

        public void Spray(Vector3 position, Vector3 normal, float force)
        {
            EnsureSprays();
            var system = sprays[sprayNext++ % sprays.Length];
            if (sprayNext >= sprays.Length) sprayNext = 0;
            system.Stop(true, ParticleSystemStopBehavior.StopEmittingAndClear);
            system.transform.SetPositionAndRotation(position, Quaternion.LookRotation(normal.normalized));
            var collision = system.collision;
            collision.collidesWith = decals ? decals.RoomLayers : (LayerMask)~0;
            var main = system.main;
            main.startSpeed = new ParticleSystem.MinMaxCurve(1.15f, Mathf.Clamp(force * .18f, 1.8f, 7));
            system.Play();
            system.Emit(Mathf.Clamp(Mathf.RoundToInt(force * 1.8f), 8, 48));
        }

        internal void RecordCollision(Vector3 point, Vector3 normal, GameObject other)
        {
            if (decals && (decals.RoomLayers.value & (1 << other.layer)) != 0)
                decals.Place(point, normal, .17f);
        }

        void Update()
        {
            if (limbs == null) return;
            foreach (var slot in limbs)
                if (slot.Object.activeSelf && slot.Expires <= Time.unscaledTime) Release(slot);
        }

        static void Release(LimbSlot slot)
        {
            slot.Object.SetActive(false);
            slot.Filter.sharedMesh = null;
            if (slot.OwnedMesh) ARBloodDecalPool.DestroyOwned(slot.OwnedMesh);
            slot.OwnedMesh = null;
        }

        public void Clear()
        {
            if (limbs != null) foreach (var slot in limbs) Release(slot);
            if (sprays != null) foreach (var spray in sprays) spray.Stop(true, ParticleSystemStopBehavior.StopEmittingAndClear);
            limbNext = sprayNext = 0;
        }

        void OnDestroy()
        {
            if (limbs != null)
                foreach (var slot in limbs) if (slot.OwnedMesh) ARBloodDecalPool.DestroyOwned(slot.OwnedMesh);
            if (ownedInterior) ARBloodDecalPool.DestroyOwned(ownedInterior);
            if (ownedSpray) ARBloodDecalPool.DestroyOwned(ownedSpray);
            if (wetNormal) ARBloodDecalPool.DestroyOwned(wetNormal);
        }
    }

    sealed class ARSprayCollision : MonoBehaviour
    {
        internal ParticleSystem System;
        internal ARPooledLimbEffects Owner;
        readonly List<ParticleCollisionEvent> events = new(48);

        void OnParticleCollision(GameObject other)
        {
            var count = ParticlePhysicsExtensions.GetCollisionEvents(System, other, events);
            for (var i = 0; i < Mathf.Min(count, 8); i++)
                Owner.RecordCollision(events[i].intersection, events[i].normal, other);
        }
    }
}
