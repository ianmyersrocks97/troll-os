using UnityEngine;
using UnityEngine.Experimental.Rendering;
using UnityEngine.Rendering;
using UnityEngine.Rendering.RenderGraphModule;
using UnityEngine.Rendering.Universal;

namespace TrollOS.VisualSuite
{
    [DisallowMultipleRendererFeature("Troll OS Visual Suite")]
    public sealed class TrollRenderFeature : ScriptableRendererFeature
    {
        Material resolve;
        TrollPass pass;

        public override void Create()
        {
            CoreUtils.Destroy(resolve);
            Shader shader = Resources.Load<Shader>("TrollModeResolve");
            resolve = shader && shader.isSupported ? CoreUtils.CreateEngineMaterial(shader) : null;
            pass = resolve ? new TrollPass(resolve) : null;
        }

        public override void AddRenderPasses(ScriptableRenderer renderer, ref RenderingData renderingData)
        {
            Camera camera = renderingData.cameraData.camera;
            if (pass == null || !camera || camera.cameraType != CameraType.Game ||
                renderingData.cameraData.renderType != CameraRenderType.Base ||
                renderingData.cameraData.cameraTargetDescriptor.msaaSamples != 1 ||
                SystemInfo.supportedRenderTargetCount < 3 ||
                !camera.TryGetComponent(out TrollEffects effects) || !effects.isActiveAndEnabled)
                return;
            renderer.EnqueuePass(pass);
        }

        protected override void Dispose(bool disposing)
        {
            CoreUtils.Destroy(resolve);
            pass = null;
        }

        sealed class TrollPass : ScriptableRenderPass
        {
            static readonly ShaderTagId Lit = new("TrollWorldGBuffer");
            static readonly int Color = Shader.PropertyToID("_TrollColor");
            static readonly int Normal = Shader.PropertyToID("_TrollNormal");
            static readonly int DepthUv = Shader.PropertyToID("_TrollDepthUV");
            static readonly int Atlas = Shader.PropertyToID("_TrollAtlas");
            static readonly int Glyphs = Shader.PropertyToID("_TrollGlyphs");
            static readonly int Profiles = Shader.PropertyToID("_TrollProfiles");
            static readonly int TypeCases = Shader.PropertyToID("_TrollTypeCases");
            static readonly int Overrides = Shader.PropertyToID("_TrollOverrides");
            static readonly int AtlasLayout = Shader.PropertyToID("_TrollAtlasLayout");
            static readonly int AtlasBounds = Shader.PropertyToID("_TrollAtlasBounds");
            static readonly int Style = Shader.PropertyToID("_TrollStyle");
            static readonly int Pixel = Shader.PropertyToID("_TrollPixel");
            static readonly int Tuning = Shader.PropertyToID("_TrollTuning");
            static readonly int Grid = Shader.PropertyToID("_TrollGrid");
            static readonly int SourceSize = Shader.PropertyToID("_TrollSourceSize");
            static readonly int Projection = Shader.PropertyToID("_TrollProjection");
            static readonly int WorldFromView = Shader.PropertyToID("_TrollWorldFromView");
            static readonly int Cloud = Shader.PropertyToID("_TrollCloudShadow");
            static readonly int BlitTexture = Shader.PropertyToID("_BlitTexture");
            static readonly int BlitScaleBias = Shader.PropertyToID("_BlitScaleBias");
            readonly Material material;
            readonly MaterialPropertyBlock properties = new();

            class GeometryData { public RendererListHandle Draws; public float CloudShadow; }
            class ResolveData
            {
                public Material Material;
                public MaterialPropertyBlock Properties;
                public TextureHandle Source, LitColor, Normal, DepthUv;
                public Texture Atlas, Glyphs, Profiles, TypeCases, Overrides;
                public Vector4 AtlasLayout, AtlasBounds, Style, Pixel, Tuning, Grid, SourceSize, Projection;
                public Matrix4x4 WorldFromView;
            }

            public TrollPass(Material material)
            {
                this.material = material;
                requiresIntermediateTexture = true;
                renderPassEvent = RenderPassEvent.AfterRenderingOpaques;
            }

            public override void RecordRenderGraph(RenderGraph graph, ContextContainer context)
            {
                var resources = context.Get<UniversalResourceData>();
                var cameraData = context.Get<UniversalCameraData>();
                var camera = cameraData.camera;
                if (resources.isActiveTargetBackBuffer || !camera.TryGetComponent(out TrollEffects settings)) return;

                var rendering = context.Get<UniversalRenderingData>();
                var lighting = context.Get<UniversalLightData>();
                var drawing = RenderingUtils.CreateDrawingSettings(Lit, rendering, cameraData, lighting, cameraData.defaultOpaqueSortFlags);
                var filter = new FilteringSettings(RenderQueueRange.opaque, camera.cullingMask);
                var draws = graph.CreateRendererList(new RendererListParams(rendering.cullResults, drawing, filter));
                TextureHandle original = resources.activeColorTexture;
                TextureDesc desc = graph.GetTextureDesc(original);
                desc.clearBuffer = true;
                desc.clearColor = UnityEngine.Color.clear;
                desc.filterMode = FilterMode.Point;
                desc.format = GraphicsFormat.R16G16B16A16_SFloat;
                desc.name = "Troll lit color";
                var lit = graph.CreateTexture(desc);
                desc.name = "Troll signed normal and semantic ID";
                var normal = graph.CreateTexture(desc);
                desc.format = GraphicsFormat.R32G32B32A32_SFloat;
                desc.name = "Troll linear depth, style mask and surface UV";
                var depthUv = graph.CreateTexture(desc);

                using (var builder = graph.AddRasterRenderPass<GeometryData>("Troll OS lit GBuffer", out var data))
                {
                    data.Draws = draws;
                    data.CloudShadow = settings.CloudShadow ? 1f : 0f;
                    builder.UseRendererList(draws);
                    builder.SetRenderAttachment(lit, 0, AccessFlags.Write);
                    builder.SetRenderAttachment(normal, 1, AccessFlags.Write);
                    builder.SetRenderAttachment(depthUv, 2, AccessFlags.Write);
                    builder.SetRenderAttachmentDepth(resources.activeDepthTexture, AccessFlags.ReadWrite);
                    builder.AllowGlobalStateModification(true);
                    builder.SetRenderFunc(static (GeometryData data, RasterGraphContext ctx) =>
                    {
                        ctx.cmd.SetGlobalFloat(Cloud, data.CloudShadow);
                        ctx.cmd.DrawRendererList(data.Draws);
                    });
                }

                desc = graph.GetTextureDesc(original);
                desc.name = "Troll OS resolved camera color";
                desc.clearBuffer = false;
                var output = graph.CreateTexture(desc);
                bool ready = settings.Catalog && settings.Catalog.Ready;
                Vector2 grid = new((int)settings.Resolution * (16f / 9f), (int)settings.Resolution);
                Vector2 phase = Vector2.zero;
                if (settings.SnapOrthoPan && camera.orthographic)
                {
                    float pxPerMeter = grid.y / Mathf.Max(.001f, camera.orthographicSize * 2f);
                    phase.x = Mathf.Repeat(Vector3.Dot(camera.transform.right, camera.transform.position) * pxPerMeter, 1f);
                    phase.y = Mathf.Repeat(Vector3.Dot(camera.transform.up, camera.transform.position) * pxPerMeter, 1f);
                }
                using (var builder = graph.AddRasterRenderPass<ResolveData>("Troll OS exclusive mode resolve", out var data))
                {
                    data.Material = material;
                    data.Properties = properties;
                    data.Source = original;
                    data.LitColor = lit;
                    data.Normal = normal;
                    data.DepthUv = depthUv;
                    data.Atlas = ready ? settings.Catalog.Atlas : Texture2D.blackTexture;
                    data.Glyphs = ready ? settings.Catalog.Glyphs : Texture2D.blackTexture;
                    data.Profiles = ready ? settings.Catalog.Profiles : Texture2D.blackTexture;
                    data.TypeCases = ready ? settings.Catalog.TypeCases : Texture2D.blackTexture;
                    data.Overrides = settings.Lookup;
                    data.AtlasLayout = ready ? settings.Catalog.AtlasLayout : Vector4.one;
                    data.AtlasBounds = ready ? settings.Catalog.AtlasBounds : new Vector4(0f, 0f, 1f, 1f);
                    data.Style = new Vector4((int)settings.Mode, settings.StructuralMix, settings.ReferenceCell, ready ? 1 : 0);
                    data.Pixel = new Vector4((int)settings.Supersampling, settings.TexelsPerMeter, settings.CelBands, settings.FeaturePreservation);
                    data.Tuning = new Vector4((int)settings.Palette, settings.Dither ? 1f : 0f, camera.orthographic ? 1f : 0f,
                        ready ? settings.Catalog.AtlasRange : 4f);
                    data.Grid = new Vector4(grid.x, grid.y, phase.x, phase.y);
                    var size = cameraData.cameraTargetDescriptor;
                    data.SourceSize = new Vector4(size.width, size.height, 1f / size.width, 1f / size.height);
                    var lens = camera.projectionMatrix;
                    data.Projection = new Vector4(1f / Mathf.Max(.0001f, Mathf.Abs(lens[0, 0])),
                        1f / Mathf.Max(.0001f, Mathf.Abs(lens[1, 1])), lens[0, 2], lens[1, 2]);
                    data.WorldFromView = camera.cameraToWorldMatrix;
                    builder.UseTexture(original);
                    builder.UseTexture(lit);
                    builder.UseTexture(normal);
                    builder.UseTexture(depthUv);
                    builder.SetRenderAttachment(output, 0, AccessFlags.Write);
                    builder.SetRenderFunc(static (ResolveData data, RasterGraphContext ctx) =>
                    {
                        var block = data.Properties;
                        block.Clear();
                        block.SetTexture(BlitTexture, (Texture)data.Source);
                        block.SetVector(BlitScaleBias, new Vector4(1, 1, 0, 0));
                        block.SetTexture(Color, (Texture)data.LitColor);
                        block.SetTexture(Normal, (Texture)data.Normal);
                        block.SetTexture(DepthUv, (Texture)data.DepthUv);
                        block.SetTexture(Atlas, data.Atlas);
                        block.SetTexture(Glyphs, data.Glyphs);
                        block.SetTexture(Profiles, data.Profiles);
                        block.SetTexture(TypeCases, data.TypeCases);
                        block.SetTexture(Overrides, data.Overrides);
                        block.SetVector(AtlasLayout, data.AtlasLayout);
                        block.SetVector(AtlasBounds, data.AtlasBounds);
                        block.SetVector(Style, data.Style);
                        block.SetVector(Pixel, data.Pixel);
                        block.SetVector(Tuning, data.Tuning);
                        block.SetVector(Grid, data.Grid);
                        block.SetVector(SourceSize, data.SourceSize);
                        block.SetVector(Projection, data.Projection);
                        block.SetMatrix(WorldFromView, data.WorldFromView);
                        ctx.cmd.DrawProcedural(Matrix4x4.identity, data.Material, 0, MeshTopology.Triangles, 3, 1, block);
                    });
                }
                resources.cameraColor = output;
            }
        }
    }
}
