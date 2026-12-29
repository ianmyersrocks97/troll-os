using EzySlice;
using UnityEngine;

namespace TrollOS.Gore
{
    [DisallowMultipleComponent, RequireComponent(typeof(Rigidbody))]
    public sealed class ARLimbDismemberer : MonoBehaviour
    {
        [SerializeField] Rigidbody parentBody;
        [SerializeField] CharacterJoint limbJoint;
        [SerializeField] SkinnedMeshRenderer skinnedLimb;
        [SerializeField] MeshFilter staticLimb;
        [SerializeField] Transform breakAnchor;
        [SerializeField] ARPooledLimbEffects pool;
        [SerializeField] HiveGoreBridge bridge;
        [SerializeField] float breakForce = 320;
        [SerializeField] float breakTorque = 180;
        bool detached;

        public bool Detached => detached;

        public void Configure(ARPooledLimbEffects effects, Rigidbody connected, MeshFilter source,
            Transform anchor = null, HiveGoreBridge events = null, SkinnedMeshRenderer animated = null)
        {
            pool = effects;
            parentBody = connected;
            staticLimb = source;
            skinnedLimb = animated;
            breakAnchor = anchor;
            bridge = events;
            ConfigureJoint();
        }

        void Awake() => ConfigureJoint();

        void ConfigureJoint()
        {
            if (!limbJoint) limbJoint = GetComponent<CharacterJoint>();
            if (!limbJoint && parentBody) limbJoint = gameObject.AddComponent<CharacterJoint>();
            if (!limbJoint) return;
            if (parentBody) limbJoint.connectedBody = parentBody;
            limbJoint.breakForce = Mathf.Max(1, breakForce);
            limbJoint.breakTorque = Mathf.Max(1, breakTorque);
            limbJoint.enableCollision = false;
            if (breakAnchor) limbJoint.anchor = transform.InverseTransformPoint(breakAnchor.position);
        }

        void OnJointBreak(float force)
        {
            var anchor = breakAnchor ? breakAnchor : transform;
            Sever(anchor.position, anchor.up, Mathf.Clamp(force * .045f, 3, 70), "tear");
        }

        public int Sever(Vector3 point, Vector3 normal, float impulse, string trigger = "slice")
        {
            if (detached || !pool || normal.sqrMagnitude < 1e-7f || !float.IsFinite(impulse)) return 0;
            var sourceRenderer = skinnedLimb ? (Renderer)skinnedLimb : staticLimb ? staticLimb.GetComponent<Renderer>() : null;
            if (!sourceRenderer) return 0;
            var sourcePose = sourceRenderer.transform;
            var ownedSnapshot = skinnedLimb ? new Mesh { name = "Detached limb snapshot" } : null;
            if (ownedSnapshot) skinnedLimb.BakeMesh(ownedSnapshot, false);
            var snapshot = ownedSnapshot ? ownedSnapshot : staticLimb.sharedMesh;
            if (!snapshot)
            {
                if (ownedSnapshot) ARBloodDecalPool.DestroyOwned(ownedSnapshot);
                return 0;
            }
            var temporary = new GameObject("Gore slice snapshot");
            temporary.transform.SetPositionAndRotation(sourcePose.position, sourcePose.rotation);
            temporary.transform.localScale = sourcePose.lossyScale;
            temporary.AddComponent<MeshFilter>().sharedMesh = snapshot;
            temporary.AddComponent<MeshRenderer>().sharedMaterials = sourceRenderer.sharedMaterials;
            var body = GetComponent<Rigidbody>();
            var axis = normal.normalized;
            var direction = axis * Mathf.Clamp(impulse * .06f, .2f, 5);
            try
            {
                var parts = temporary.SliceInstantiate(point, axis, new TextureRegion(0, 0, 1, 1), pool.Interior);
                var count = 0;
                if (parts != null)
                {
                    foreach (var piece in parts)
                    {
                        if (!piece) continue;
                        var mesh = piece.GetComponent<MeshFilter>().sharedMesh;
                        var materials = piece.GetComponent<MeshRenderer>().sharedMaterials;
                        pool.SpawnLimb(mesh, materials, piece.transform, true,
                            body.linearVelocity + direction * (count == 0 ? 1 : -1), body.angularVelocity);
                        ARBloodDecalPool.DestroyOwned(piece);
                        count++;
                    }
                }
                if (count == 0)
                {
                    pool.SpawnLimb(snapshot, sourceRenderer.sharedMaterials, sourcePose, ownedSnapshot,
                        body.linearVelocity + direction, body.angularVelocity);
                    ownedSnapshot = null;
                    count = 1;
                }
                detached = true;
                sourceRenderer.enabled = false;
                foreach (var collider in GetComponents<Collider>()) collider.enabled = false;
                body.isKinematic = true;
                if (limbJoint) ARBloodDecalPool.DestroyOwned(limbJoint);
                pool.Spray(point, axis, impulse);
                bridge?.Send(trigger, point, axis, Mathf.Clamp(impulse, 0, 1024));
                return count;
            }
            finally
            {
                ARBloodDecalPool.DestroyOwned(temporary);
                if (ownedSnapshot) ARBloodDecalPool.DestroyOwned(ownedSnapshot);
            }
        }
    }
}
