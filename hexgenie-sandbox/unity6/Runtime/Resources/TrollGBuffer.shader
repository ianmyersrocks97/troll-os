Shader "Troll OS/Sandbox Lit MRT"
{
    Properties
    {
        [MainTexture] _BaseMap("Texture", 2D) = "white" {}
        [MainColor] _BaseColor("Color", Color) = (1,1,1,1)
        _MaterialId("Semantic row (zero based)", Range(0,299)) = 0
        [Enum(Protected,0,Automatic,1,Ascii,2,Pixel,3,Paper,4)] _StyleLayer("Surface style", Float) = 1
        [Toggle] _AuthoredUV("Use authored glyph UV", Float) = 0
        _GlyphUVMeters("Meters per authored UV", Float) = 1
        _Cutoff("Alpha cutoff", Range(0,1)) = 0
    }
    SubShader
    {
        Tags { "RenderPipeline"="UniversalPipeline" "Queue"="Geometry" "RenderType"="Opaque" }
        Pass
        {
            Name "Troll lit scene buffers"
            Tags { "LightMode"="TrollWorldGBuffer" }
            ZWrite On
            ZTest LEqual
            Cull Back
            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex Vertex
            #pragma fragment Fragment
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile_fragment _ _SHADOWS_SOFT
            #pragma multi_compile_instancing
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"
            #include "TrollVisualMath.hlsl"

            TEXTURE2D(_BaseMap);
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST, _BaseMap_TexelSize, _BaseColor;
                float _MaterialId, _StyleLayer, _AuthoredUV, _GlyphUVMeters, _Cutoff;
            CBUFFER_END
            float _TrollCloudShadow;

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS : NORMAL;
                float2 uv : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };
            struct Interpolators
            {
                float4 positionCS : SV_POSITION;
                float3 positionWS : TEXCOORD0;
                float3 normalWS : TEXCOORD1;
                float2 uv : TEXCOORD2;
                float4 shadowCoord : TEXCOORD3;
                UNITY_VERTEX_OUTPUT_STEREO
            };
            struct GBuffer
            {
                float4 lit : SV_Target0;
                float4 normalId : SV_Target1;
                float4 depthMaskUV : SV_Target2;
            };

            Interpolators Vertex(Attributes input)
            {
                Interpolators output;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);
                VertexPositionInputs position = GetVertexPositionInputs(input.positionOS.xyz);
                output.positionCS = position.positionCS;
                output.positionWS = position.positionWS;
                output.normalWS = TransformObjectToWorldNormal(input.normalOS);
                output.uv = input.uv;
                output.shadowCoord = GetShadowCoord(position);
                return output;
            }

            GBuffer Fragment(Interpolators input)
            {
                UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX(input);
                float2 uv = TRANSFORM_TEX(input.uv, _BaseMap);
                float2 texels = max(1., _BaseMap_TexelSize.zw);
                float2 crisp = SharpBilinear(uv * texels, fwidth(uv * texels)) / texels;
                float4 albedo = SAMPLE_TEXTURE2D(_BaseMap, sampler_LinearRepeat, crisp) * _BaseColor;
                clip(albedo.a - max(.001, _Cutoff));
                float3 normal = normalize(input.normalWS);
                Light main = GetMainLight(input.shadowCoord);
                float diffuse = saturate(dot(normal, main.direction)) * main.distanceAttenuation * main.shadowAttenuation;
                float shadow = lerp(1., CloudBands(input.positionWS.xz, _Time.y), _TrollCloudShadow);
                float3 ambient = max(.16, SampleSH(normal));
                float3 lit = albedo.rgb * (ambient + main.color * diffuse * shadow);
                float style = clamp(round(_StyleLayer), 0., 4.);
                bool authored = _AuthoredUV > .5;
                float2 surface = authored ? input.uv * max(.01, _GlyphUVMeters) : WorldPrintUV(input.positionWS, normal);
                GBuffer output;
                output.lit = float4(lit, 1.);
                output.normalId = float4(TransformWorldToViewDir(normal, true), clamp(round(_MaterialId), 0., 299.));
                // The exact quarter in the style lane keeps the integer mask intact.
                output.depthMaskUV = float4(max(0., -TransformWorldToView(input.positionWS).z), style + (authored ? .25 : 0.), surface);
                return output;
            }
            ENDHLSL
        }
    }
}
