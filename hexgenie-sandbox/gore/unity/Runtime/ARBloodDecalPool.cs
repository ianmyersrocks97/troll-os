using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace TrollOS.Gore
{
    [DisallowMultipleComponent]
    public sealed class ARBloodDecalPool : MonoBehaviour
    {
        [SerializeField] Material decalMaterial;
        [SerializeField, Range(1, 50)] int capacity = 50;
        [SerializeField, Range(.02f, .4f)] float depth = .14f;
        [SerializeField] LayerMask roomLayers = ~0;

        GameObject[] slots;
        Material ownedMaterial;
        Texture2D mask;
        int next;
        int placed;

        public int ActiveCount => slots == null ? 0 : Mathf.Min(placed, slots.Length);
        public int Capacity => Mathf.Clamp(capacity, 1, 50);
        public LayerMask RoomLayers => roomLayers;
        public static bool UrpDepthEnabled => GraphicsSettings.currentRenderPipeline is UniversalRenderPipelineAsset asset &&
            asset.supportsCameraDepthTexture;

        public void Warm()
        {
            if (slots != null) return;
            var material = decalMaterial;
            if (!material)
            {
                var shader = Resources.Load<Shader>("TrollOS.Gore/URP_NiloCatExtension_ScreenSpaceDecal_Unlit");
                if (!shader) throw new System.InvalidOperationException("The gore decal shader is missing.");
                ownedMaterial = new Material(shader) { name = "Troll OS pooled blood decal" };
                mask = CreateMask();
                ownedMaterial.SetTexture("_MainTex", mask);
                ownedMaterial.SetColor("_Color", new Color(.48f, .01f, .028f, .78f));
                ownedMaterial.SetFloat("_ProjectionAngleDiscardEnable", 1);
                ownedMaterial.SetFloat("_ProjectionAngleDiscardThreshold", .04f);
                ownedMaterial.EnableKeyword("_ProjectionAngleDiscardEnable");
                material = ownedMaterial;
            }
            slots = new GameObject[Capacity];
            for (var i = 0; i < slots.Length; i++)
            {
                var cube = GameObject.CreatePrimitive(PrimitiveType.Cube);
                cube.name = $"Gore decal {i + 1}";
                cube.transform.SetParent(transform, false);
                cube.layer = gameObject.layer;
                cube.GetComponent<Collider>().enabled = false;
                var r = cube.GetComponent<MeshRenderer>();
                r.sharedMaterial = material;
                r.shadowCastingMode = ShadowCastingMode.Off;
                r.receiveShadows = false;
                r.lightProbeUsage = LightProbeUsage.Off;
                r.reflectionProbeUsage = ReflectionProbeUsage.Off;
                cube.SetActive(false);
                slots[i] = cube;
            }
        }

        public GameObject Place(Vector3 hit, Vector3 normal, float size)
        {
            if (!Finite(hit) || !Finite(normal) || !float.IsFinite(size) || normal.sqrMagnitude < 1e-7f) return null;
            Warm();
            var slot = slots[next++ % slots.Length];
            if (next >= slots.Length) next = 0;
            placed = Mathf.Min(slots.Length, placed + 1);
            normal.Normalize();
            var up = Mathf.Abs(Vector3.Dot(normal, Vector3.up)) > .8f ? Vector3.right : Vector3.up;
            var rotation = Quaternion.LookRotation(normal, up);
            slot.transform.SetPositionAndRotation(hit + normal * .008f, rotation);
            size = Mathf.Clamp(size, .05f, 2f);
            slot.transform.localScale = new Vector3(size, size, Mathf.Clamp(depth, .02f, .4f));
            slot.SetActive(true);
            return slot;
        }

        static bool Finite(Vector3 v) => float.IsFinite(v.x) && float.IsFinite(v.y) && float.IsFinite(v.z);
        public void Clear()
        {
            if (slots == null) return;
            foreach (var slot in slots) slot.SetActive(false);
            next = placed = 0;
        }

        void OnDestroy()
        {
            if (ownedMaterial) DestroyOwned(ownedMaterial);
            if (mask) DestroyOwned(mask);
        }

        internal static void DestroyOwned(Object asset)
        {
            if (Application.isPlaying) Destroy(asset);
            else DestroyImmediate(asset);
        }

        static Texture2D CreateMask()
        {
            const int size = 64;
            var pixels = new Color32[size * size];
            for (var y = 0; y < size; y++)
            {
                for (var x = 0; x < size; x++)
                {
                    var p = new Vector2((x + .5f) / size - .5f, (y + .5f) / size - .5f);
                    var angle = Mathf.Atan2(p.y, p.x);
                    var rim = .30f + Mathf.Sin(angle * 7 + .9f) * .035f + Mathf.Cos(angle * 13) * .031f;
                    var alpha = 1 - Mathf.SmoothStep(0, 1, (p.magnitude - rim + .026f) / .065f);
                    var fleck = Mathf.Repeat(Mathf.Sin(x * 19.31f + y * 61.17f) * 43758.54f, 1);
                    alpha = Mathf.Max(alpha, fleck > .92f && p.magnitude < .46f ? .38f : 0);
                    pixels[y * size + x] = new Color32(255, 255, 255, (byte)Mathf.RoundToInt(alpha * 255));
                }
            }
            var texture = new Texture2D(size, size, TextureFormat.RGBA32, true) {
                name = "Gore decal mask", wrapMode = TextureWrapMode.Clamp
            };
            texture.SetPixels32(pixels);
            texture.Apply(true, true);
            return texture;
        }
    }
}
