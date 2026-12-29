using System;
using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace TrollOS.VisualSuite.Editor
{
    public static class TrollSmoke
    {
        const string Package = "Packages/online.mominc.trollos.visual-suite/Runtime/Resources/";

        public static void Run()
        {
            string project = Directory.GetParent(Application.dataPath).FullName;
            string scratch = Path.GetFullPath(Path.GetTempPath()).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            string parent = Directory.GetParent(project).FullName;
            if (Environment.GetEnvironmentVariable("TROLL_OS_UNITY_SMOKE") != "1" ||
                !string.Equals(parent, scratch, StringComparison.OrdinalIgnoreCase) ||
                !Path.GetFileName(project).StartsWith("TrollOS-Unity6-", StringComparison.Ordinal))
                throw new InvalidOperationException("The smoke run requires a dedicated temporary TrollOS-Unity6 project.");
            string shared = Environment.GetEnvironmentVariable("TROLL_OS_GLYPH_SOURCE");
            if (string.IsNullOrEmpty(shared) || !Directory.Exists(shared))
                throw new InvalidOperationException("Set TROLL_OS_GLYPH_SOURCE to the shared ASCII catalog folder.");
            if (SystemInfo.graphicsDeviceType == GraphicsDeviceType.Null)
                throw new InvalidOperationException("Run the smoke test with a graphics device.");

            var data = ScriptableObject.CreateInstance<UniversalRendererData>();
            AssetDatabase.CreateAsset(data, AssetDatabase.GenerateUniqueAssetPath("Assets/TrollRenderer.asset"));
            var feature = ScriptableObject.CreateInstance<TrollRenderFeature>();
            feature.name = "Troll OS Visual Suite";
            data.rendererFeatures.Add(feature);
            AssetDatabase.AddObjectToAsset(feature, data);
            var pipeline = UniversalRenderPipelineAsset.Create(data);
            pipeline.msaaSampleCount = 1;
            AssetDatabase.CreateAsset(pipeline, AssetDatabase.GenerateUniqueAssetPath("Assets/TrollPipeline.asset"));
            GraphicsSettings.defaultRenderPipeline = pipeline;
            QualitySettings.renderPipeline = pipeline;

            var catalog = TrollCatalogImporter.Create(shared, AssetDatabase.GenerateUniqueAssetPath("Assets/TrollCatalog.asset"));
            if (!catalog.Ready || catalog.TypeCases.width != 96 || catalog.TypeCases.height != 32)
                throw new InvalidOperationException("The imported 300-material catalog or engraved type lookup is incomplete.");

            var camera = new GameObject("Troll OS preview camera").AddComponent<Camera>();
            camera.transform.position = new Vector3(0, 1.2f, -6);
            camera.transform.rotation = Quaternion.identity;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = new Color(.2f, .28f, .37f);
            camera.orthographic = true;
            camera.orthographicSize = 2;
            camera.allowMSAA = false;
            camera.allowHDR = false;
            var effects = camera.gameObject.AddComponent<TrollEffects>();
            effects.Catalog = catalog;
            var light = new GameObject("Troll OS key light").AddComponent<Light>();
            light.type = LightType.Directional;
            light.intensity = 1f;
            light.transform.rotation = Quaternion.Euler(45, -25, 0);

            var geometry = AssetDatabase.LoadAssetAtPath<Shader>(Package + "TrollGBuffer.shader");
            var resolve = AssetDatabase.LoadAssetAtPath<Shader>(Package + "TrollModeResolve.shader");
            if (!geometry || !resolve || !geometry.isSupported || !resolve.isSupported)
                throw new InvalidOperationException("The Troll OS shader imports are missing or unsupported.");
            var cube = Primitive(PrimitiveType.Cube, geometry, new Vector3(-1.2f, 1.1f, .4f), new Vector3(1.6f, 2, 1), 0, 1, new Color(.8f, .44f, .28f));
            cube.transform.rotation = Quaternion.Euler(13, 26, 0);
            Primitive(PrimitiveType.Sphere, geometry, new Vector3(.52f, 1.14f, 0), Vector3.one * 1.54f, 60, 1, new Color(.38f, .72f, .34f));
            var masonry = Primitive(PrimitiveType.Cube, geometry, new Vector3(2.04f, 1.21f, .26f), new Vector3(.94f, 1.88f, .8f),
                7, 1, new Color(.46f, .63f, .87f));
            var masonryMaterial = masonry.GetComponent<Renderer>().sharedMaterial;
            masonryMaterial.SetFloat("_AuthoredUV", 1f);
            masonryMaterial.SetFloat("_GlyphUVMeters", 1.25f);
            var protectedArt = Primitive(PrimitiveType.Cube, geometry, new Vector3(-.55f, .4f, -1.1f), new Vector3(.38f, .42f, .3f), 18, 0, Color.white);
            var tile = new Texture2D(2, 2, TextureFormat.RGBA32, false, true);
            tile.SetPixels(new[] { new Color(.93f, .63f, .21f), new Color(.2f, .61f, .78f), new Color(.2f, .61f, .78f), new Color(.93f, .63f, .21f) });
            tile.Apply(false);
            protectedArt.GetComponent<Renderer>().sharedMaterial.SetTexture("_BaseMap", tile);

            string evidence = Path.Combine(project, "proof");
            Directory.CreateDirectory(evidence);
            var target = new RenderTexture(960, 540, 24, RenderTextureFormat.ARGB32) { antiAliasing = 1 };
            target.Create();
            var pixels = new Texture2D(target.width, target.height, TextureFormat.RGBA32, false);
            var frames = new Dictionary<RenderMode, Color32[]>();
            Vector3 position = camera.transform.position;
            Quaternion rotation = camera.transform.rotation;
            foreach (RenderMode mode in Enum.GetValues(typeof(RenderMode)))
            {
                effects.Mode = mode;
                Color32[] frame = Capture(camera, target, pixels, Path.Combine(evidence, mode + ".png"));
                frames[mode] = frame;
                if (ShaderUtil.ShaderHasError(geometry) || ShaderUtil.ShaderHasError(resolve))
                    throw new InvalidOperationException("Unity reported an error while compiling a Troll OS shader.");
                Color32[] original = frames[RenderMode.Standard];
                int changed = ChangedPixels(original, frame);
                if (mode != RenderMode.Standard && changed < 500)
                    throw new InvalidOperationException($"{mode} changed only {changed} scene pixels.");
                if (!original[10].Equals(frame[10]) || !ProtectedPatchEqual(original, frame, target.width) ||
                    position != camera.transform.position || rotation != camera.transform.rotation)
                    throw new InvalidOperationException($"{mode} changed the background, protected art or camera pose.");
                Debug.Log($"TROLL OS {mode} {changed} changed pixels");
            }
            CheckHybrid(frames, effects, camera, target, pixels, evidence);
            effects.Mode = RenderMode.AsciiMultiScale;
            effects.StructuralMix = 0f;
            Color32[] families = Capture(camera, target, pixels, Path.Combine(evidence, "AsciiFamilyEndpoint.png"));
            Color32[] engraved = frames[RenderMode.AsciiMultiScale];
            int engravedDifference = ChangedPixels(engraved, families);
            if (engravedDifference < 500 || !ProtectedPatchEqual(engraved, families, target.width))
                throw new InvalidOperationException("Material-guided engraving should change the old family endpoint and preserve the authored art.");
            Debug.Log($"TROLL OS material engraving vs original family endpoint: {engravedDifference} changed pixels");
            effects.StructuralMix = 1f;
            float originalSize = camera.orthographicSize;
            camera.orthographicSize = .85f;
            camera.transform.position = new Vector3(-1.15f, 1.2f, position.z);
            Capture(camera, target, pixels, Path.Combine(evidence, "AsciiNear.png"));
            camera.transform.position = position;
            camera.orthographicSize = originalSize;

            var floor = Primitive(PrimitiveType.Cube, geometry, new Vector3(0f, -.21f, 1.5f), new Vector3(11f, .1f, 16f),
                8, 1, new Color(.46f, .4f, .34f));
            camera.orthographic = false;
            camera.transform.SetPositionAndRotation(new Vector3(.1f, .55f, -3.6f), Quaternion.Euler(9, 12, 0));
            Capture(camera, target, pixels, Path.Combine(evidence, "AsciiGrazing.png"));
            floor.SetActive(false);
            camera.orthographic = true;
            camera.transform.SetPositionAndRotation(position, rotation);

            effects.SetGlyph(0, 1.5f, .62f);
            if (effects.GetGlyph(0) != new Vector2(1.5f, .62f) || !effects.ResetGlyph(0) || effects.GetGlyph(0) != catalog.Defaults[0])
                throw new InvalidOperationException("The live glyph override did not restore its catalog defaults.");
            effects.Mode = RenderMode.PixelArt3D;
            effects.SnapOrthoPan = effects.CloudShadow = effects.Dither = true;
            effects.Supersampling = Samples.X4;
            effects.Resolution = VirtualHeight.P360;
            effects.Palette = ColorPalette.Colors64;
            Capture(camera, target, pixels, Path.Combine(evidence, "PixelArt3D-4x.png"));
            AssetDatabase.SaveAssets();
            Debug.Log($"TROLL OS UNITY SMOKE PASS {Application.unityVersion} {SystemInfo.graphicsDeviceName} {evidence}");
        }

        static void CheckHybrid(Dictionary<RenderMode, Color32[]> frames, TrollEffects effects, Camera camera,
            RenderTexture target, Texture2D pixels, string evidence)
        {
            Color32[] hybrid = frames[RenderMode.Hybrid];
            var clay = new RectInt(300, 244, 30, 32);
            var grass = new RectInt(534, 246, 32, 28);
            var stone = new RectInt(739, 249, 32, 29);
            if (!PatchEqual(hybrid, frames[RenderMode.AsciiMultiScale], target.width, clay) ||
                !PatchEqual(hybrid, frames[RenderMode.PixelArt3D], target.width, grass) ||
                !PatchEqual(hybrid, frames[RenderMode.RippedPaper], target.width, stone))
                throw new InvalidOperationException("Hybrid did not select ASCII clay, pixel grass and paper masonry.");

            effects.SetHybridLayer(7, HybridLayer.Standard);
            Color32[] overridden = Capture(camera, target, pixels, Path.Combine(evidence, "HybridOverride.png"));
            effects.SetHybridLayer(7, HybridLayer.Auto);
            if (!PatchEqual(overridden, frames[RenderMode.Standard], target.width, stone) || !ProtectedPatchEqual(hybrid, overridden, target.width))
                throw new InvalidOperationException("A live Hybrid Standard override did not restore the masonry or affected protected art.");
            Debug.Log("TROLL OS Hybrid defaults matched the ASCII, pixel and paper frames. The per-material Standard override passed.");
        }

        static int ChangedPixels(Color32[] a, Color32[] b)
        {
            int changed = 0;
            for (int i = 0; i < a.Length; i++)
                if (Math.Abs(a[i].r - b[i].r) + Math.Abs(a[i].g - b[i].g) + Math.Abs(a[i].b - b[i].b) > 9) changed++;
            return changed;
        }

        static GameObject Primitive(PrimitiveType type, Shader shader, Vector3 position, Vector3 scale, int id, int mask, Color color)
        {
            var item = GameObject.CreatePrimitive(type);
            item.transform.position = position;
            item.transform.localScale = scale;
            var material = new Material(shader);
            material.SetFloat("_MaterialId", id);
            material.SetFloat("_StyleLayer", mask);
            material.SetColor("_BaseColor", color);
            item.GetComponent<Renderer>().sharedMaterial = material;
            return item;
        }

        static bool ProtectedPatchEqual(Color32[] a, Color32[] b, int width) => PatchEqual(a, b, width, new RectInt(392, 151, 24, 22));

        static bool PatchEqual(Color32[] a, Color32[] b, int width, RectInt patch)
        {
            for (int y = patch.yMin; y < patch.yMax; y++)
                for (int x = patch.xMin; x < patch.xMax; x++)
                    if (!a[y * width + x].Equals(b[y * width + x])) return false;
            return true;
        }

        static Color32[] Capture(Camera camera, RenderTexture destination, Texture2D readback, string file)
        {
            var previous = RenderTexture.active;
            try
            {
                RenderPipeline.SubmitRenderRequest(camera, new UniversalRenderPipeline.SingleCameraRequest { destination = destination });
                RenderTexture.active = destination;
                readback.ReadPixels(new Rect(0, 0, destination.width, destination.height), 0, 0, false);
                readback.Apply(false);
                File.WriteAllBytes(file, readback.EncodeToPNG());
                return readback.GetPixels32();
            }
            finally { RenderTexture.active = previous; }
        }
    }
}
