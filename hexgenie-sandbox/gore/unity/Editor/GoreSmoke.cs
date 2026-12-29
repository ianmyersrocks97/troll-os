using System;
using System.IO;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using Object = UnityEngine.Object;

namespace TrollOS.Gore.Editor
{
    public static class GoreSmoke
    {
        [Serializable]
        sealed class Receipt
        {
            public bool depthTexture, remoteConsumed, originMapped, preventsEcho, skinnedSnapshot;
            public int decalCapacity, activeDecals, floorPixels, wallPixels, sliceParts, activeLimbs, sprayParticles;
            public string graphics;
        }

        public static void Run()
        {
            try
            {
                Verify();
                EditorApplication.Exit(0);
            }
            catch (Exception error)
            {
                Debug.LogException(error);
                EditorApplication.Exit(1);
            }
        }

        static void Verify()
        {
            var proof = Environment.GetEnvironmentVariable("TROLL_GORE_PROOF");
            if (string.IsNullOrEmpty(proof)) throw new InvalidOperationException("TROLL_GORE_PROOF is required.");
            Directory.CreateDirectory(proof);
            var rendererData = ScriptableObject.CreateInstance<UniversalRendererData>();
            rendererData.copyDepthMode = CopyDepthMode.AfterOpaques;
            var pipeline = UniversalRenderPipelineAsset.Create(rendererData);
            pipeline.supportsCameraDepthTexture = true;
            pipeline.supportsHDR = false;
            GraphicsSettings.defaultRenderPipeline = pipeline;
            QualitySettings.renderPipeline = pipeline;
            var report = new Receipt { graphics = SystemInfo.graphicsDeviceName };
            Require(SystemInfo.graphicsDeviceType != GraphicsDeviceType.Null, "Unity started without a GPU.");

            var roomMat = new Material(Shader.Find("Universal Render Pipeline/Unlit"));
            roomMat.SetColor("_BaseColor", new Color(.55f, .58f, .60f));
            var floor = GameObject.CreatePrimitive(PrimitiveType.Cube);
            floor.name = "Fake AR floor collider";
            floor.transform.position = new Vector3(0, -.11f, 0);
            floor.transform.localScale = new Vector3(8, .2f, 8);
            floor.GetComponent<Renderer>().sharedMaterial = roomMat;
            var uneven = GameObject.CreatePrimitive(PrimitiveType.Cube);
            uneven.transform.position = new Vector3(-.38f, .009f, -.48f);
            uneven.transform.localScale = new Vector3(1.1f, .066f, .72f);
            uneven.transform.rotation = Quaternion.Euler(-6, 0, 5);
            uneven.GetComponent<Renderer>().sharedMaterial = roomMat;
            var wall = GameObject.CreatePrimitive(PrimitiveType.Cube);
            wall.name = "Fake AR wall collider";
            wall.transform.position = new Vector3(.65f, 1.2f, 1.65f);
            wall.transform.localScale = new Vector3(4.8f, 3.0f, .2f);
            wall.GetComponent<Renderer>().sharedMaterial = roomMat;
            var light = new GameObject("URP test light").AddComponent<Light>();
            light.type = LightType.Directional;
            light.transform.rotation = Quaternion.Euler(45, 25, 0);

            var camera = new GameObject("URP verification camera").AddComponent<Camera>();
            camera.transform.SetPositionAndRotation(new Vector3(.1f, 3.5f, -5.2f),
                Quaternion.LookRotation(new Vector3(.0f, .48f, .4f) - new Vector3(.1f, 3.5f, -5.2f)));
            camera.backgroundColor = new Color(.11f, .12f, .14f);
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.GetUniversalAdditionalCameraData().requiresDepthTexture = true;
            var target = new RenderTexture(400, 300, 24, RenderTextureFormat.ARGB32);
            var image = new Texture2D(target.width, target.height, TextureFormat.RGBA32, false);
            Color32[] Capture(string filename = null)
            {
                RenderPipeline.SubmitRenderRequest(camera, new UniversalRenderPipeline.SingleCameraRequest { destination = target });
                var before = RenderTexture.active;
                RenderTexture.active = target;
                image.ReadPixels(new Rect(0, 0, target.width, target.height), 0, 0);
                image.Apply();
                RenderTexture.active = before;
                if (filename != null) File.WriteAllBytes(Path.Combine(proof, filename), image.EncodeToPNG());
                return image.GetPixels32();
            }

            var demo = GoreDummy.Spawn(new Vector3(-1.25f, 0, .35f));
            var wire = demo.bridge.Send("splatter", new Vector3(0, 1.16f, 0), Vector3.up, 12.5f);
            Require(wire != null && JsonUtility.FromJson<GoreTrigger>(wire).Valid, "Unity could not serialize the AR splatter.");
            File.WriteAllText(Path.Combine(proof, "haunt_ar.json"), wire);
            demo.decals.Warm();
            var beforePixels = Capture("room-before.png");
            var low = new Vector3(-.30f, .036f, -.54f);
            var high = new Vector3(.79f, .91f, 1.549f);
            demo.decals.Place(low, Vector3.up, .98f);
            demo.decals.Place(high, Vector3.back, .78f);
            var afterPixels = Capture("room-gore.png");
            report.depthTexture = ARBloodDecalPool.UrpDepthEnabled;
            report.floorPixels = RedsNear(camera, target, low, beforePixels, afterPixels);
            report.wallPixels = RedsNear(camera, target, high, beforePixels, afterPixels);
            Require(report.depthTexture && report.floorPixels > 20 && report.wallPixels > 20,
                $"Depth decal failed (floor={report.floorPixels}, wall={report.wallPixels}).");

            for (var i = 0; i < 66; i++) demo.decals.Place(new Vector3(i * .02f, 0, -3), Vector3.up, .16f);
            report.decalCapacity = demo.decals.Capacity;
            report.activeDecals = demo.decals.ActiveCount;
            Require(report.activeDecals == 50 && report.decalCapacity == 50, "Decal ring must cap at fifty.");

            string outgoing = null;
            demo.bridge.TriggerSent += json => outgoing = json;
            var limbCenter = demo.arm.transform.position;
            var skinnedArm = demo.arm.GetComponentInChildren<SkinnedMeshRenderer>();
            Require(skinnedArm != null && skinnedArm.enabled, "The dummy arm must be skinned before the cut.");
            report.sliceParts = demo.arm.Sever(limbCenter, Vector3.right, 12.5f);
            report.activeLimbs = demo.pool.ActiveLimbs;
            report.skinnedSnapshot = !skinnedArm.enabled && demo.arm.Detached;
            report.sprayParticles = demo.pool.ActiveParticles;
            Require(report.sliceParts == 2 && report.activeLimbs == 2 && report.skinnedSnapshot, "EzySlice did not create two pooled skinned halves.");
            Require(report.sprayParticles > 0 && report.sprayParticles <= 48, "The pooled spray did not emit its bounded particles.");
            Require(outgoing != null && JsonUtility.FromJson<GoreTrigger>(outgoing).Valid, "No valid HIVE emitter payload.");
            File.WriteAllText(Path.Combine(proof, "haunt_ar-slice.json"), outgoing);
            Capture("severed-limb.png");

            var called = false;
            demo.bridge.TriggerReceived += _ => called = true;
            demo.bridge.SetSharedOrigin(demo.root.transform);
            var previous = outgoing;
            report.remoteConsumed = demo.bridge.Consume("{\"event\":\"gore_trigger\",\"type\":\"splatter\",\"position\":[0,1,0],\"normal\":[0,1,0],\"force\":9,\"source\":\"troll_os\"}");
            report.originMapped = called;
            report.preventsEcho = previous == outgoing && !demo.bridge.Consume(outgoing);
            Require(report.remoteConsumed && report.originMapped && report.preventsEcho, "HIVE receive or echo guard failed.");
            File.WriteAllText(Path.Combine(proof, "unity-gore.json"), JsonUtility.ToJson(report, true));
            demo.pool.Clear();
            demo.decals.Clear();
            Require(demo.pool.ActiveLimbs == 0 && demo.decals.ActiveCount == 0, "Mobile pools did not clear.");
            Object.DestroyImmediate(demo.root);
            target.Release();
            Object.DestroyImmediate(target);
            Object.DestroyImmediate(image);
            Debug.Log("TROLL GORE URP VERIFIED");
        }

        static int RedsNear(Camera camera, RenderTexture target, Vector3 point, Color32[] before, Color32[] after)
        {
            var uv = camera.WorldToViewportPoint(point);
            var cx = Mathf.RoundToInt(uv.x * target.width);
            var cy = Mathf.RoundToInt(uv.y * target.height);
            var red = 0;
            for (var y = Mathf.Max(0, cy - 31); y < Mathf.Min(target.height, cy + 31); y++)
            for (var x = Mathf.Max(0, cx - 31); x < Mathf.Min(target.width, cx + 31); x++)
            {
                var index = x + y * target.width;
                var a = before[index];
                var b = after[index];
                if (b.r > b.g + 18 && b.g + 12 < a.g) red++;
            }
            return red;
        }

        static void Require(bool condition, string error)
        {
            if (!condition) throw new InvalidOperationException(error);
        }
    }
}
