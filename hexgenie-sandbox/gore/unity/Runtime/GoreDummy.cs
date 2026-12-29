using UnityEngine;

namespace TrollOS.Gore
{
    public static class GoreDummy
    {
        public static (GameObject root, ARLimbDismemberer arm, ARPooledLimbEffects pool, ARBloodDecalPool decals,
            HiveGoreBridge bridge) Spawn(Vector3 origin)
        {
            var root = new GameObject("Single gore demo dummy");
            root.transform.position = origin;
            var effects = new GameObject("Gore demo effects");
            effects.transform.SetParent(root.transform, false);
            var decals = effects.AddComponent<ARBloodDecalPool>();
            var pool = effects.AddComponent<ARPooledLimbEffects>();
            pool.SetDecals(decals);
            var bridge = effects.AddComponent<HiveGoreBridge>();
            bridge.SetDecals(decals);

            var body = GameObject.CreatePrimitive(PrimitiveType.Cube);
            body.name = "Jointed demo torso";
            body.transform.SetParent(root.transform, false);
            body.transform.localPosition = new Vector3(0, 1.18f, 0);
            body.transform.localScale = new Vector3(.72f, .90f, .45f);
            var bodyPhysics = body.AddComponent<Rigidbody>();
            bodyPhysics.isKinematic = true;

            var limb = GameObject.CreatePrimitive(PrimitiveType.Cube);
            limb.name = "Severable demo arm";
            limb.transform.SetParent(root.transform, false);
            limb.transform.localPosition = new Vector3(.62f, 1.20f, 0);
            limb.transform.localScale = new Vector3(.55f, .27f, .26f);
            var staticView = limb.GetComponent<MeshRenderer>();
            var visual = new GameObject("Skinned demo arm view");
            visual.transform.SetParent(limb.transform, false);
            var bone = new GameObject("Single demo arm bone").transform;
            bone.SetParent(visual.transform, false);
            var skin = visual.AddComponent<SkinnedMeshRenderer>();
            var armMesh = Object.Instantiate(limb.GetComponent<MeshFilter>().sharedMesh);
            var weights = new BoneWeight[armMesh.vertexCount];
            for (var i = 0; i < weights.Length; i++) weights[i] = new BoneWeight { boneIndex0 = 0, weight0 = 1 };
            armMesh.boneWeights = weights;
            armMesh.bindposes = new[] { bone.worldToLocalMatrix * visual.transform.localToWorldMatrix };
            skin.sharedMesh = armMesh;
            skin.sharedMaterial = staticView.sharedMaterial;
            skin.bones = new[] { bone };
            skin.rootBone = bone;
            skin.localBounds = armMesh.bounds;
            staticView.enabled = false;
            root.AddComponent<GoreDummyMeshOwner>().Mesh = armMesh;
            var arm = limb.AddComponent<ARLimbDismemberer>();
            var anchor = new GameObject("Break anchor").transform;
            anchor.SetParent(root.transform, false);
            anchor.localPosition = new Vector3(.36f, 1.20f, 0);
            arm.Configure(pool, bodyPhysics, limb.GetComponent<MeshFilter>(), anchor, bridge, skin);
            return (root, arm, pool, decals, bridge);
        }
    }

    sealed class GoreDummyMeshOwner : MonoBehaviour
    {
        internal Mesh Mesh;
        void OnDestroy() { if (Mesh) ARBloodDecalPool.DestroyOwned(Mesh); }
    }
}
