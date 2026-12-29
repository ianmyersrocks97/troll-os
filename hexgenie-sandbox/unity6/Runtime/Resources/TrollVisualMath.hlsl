#ifndef TROLL_VISUAL_MATH
#define TROLL_VISUAL_MATH

float Hash21(float2 value)
{
    float3 p = frac(float3(value.xyx) * .1031);
    p += dot(p, p.yzx + 33.33);
    return frac((p.x + p.y) * p.z);
}

float ValueNoise(float2 value)
{
    float2 cell = floor(value), blend = frac(value);
    blend = blend * blend * (3. - 2. * blend);
    return lerp(lerp(Hash21(cell), Hash21(cell + float2(1, 0)), blend.x),
                lerp(Hash21(cell + float2(0, 1)), Hash21(cell + 1.), blend.x), blend.y);
}

float2 SharpBilinear(float2 texel, float2 footprint)
{
    float2 transition = clamp(footprint * .5, .1, .5);
    return floor(texel) + .5 + .5 * clamp((frac(texel) - .5) / transition, -1., 1.);
}

float2 WorldPrintUV(float3 position, float3 normal)
{
    float3 axis = abs(normal);
    if (axis.y >= max(axis.x, axis.z)) return position.xz;
    return axis.x >= axis.z ? position.zy : position.xy;
}

float CloudBands(float2 world, float time)
{
    float2 uv = world * .085 + float2(.015, .009) * time;
    float cloud = ValueNoise(uv) * .78 + ValueNoise(uv * 2.2 + 9.) * .22;
    return cloud > .62 ? .62 : cloud > .42 ? .82 : 1.;
}

float InkLuma(float3 color) { return dot(color, float3(.2126, .7152, .0722)); }

float MedianDistance(float3 rgb)
{
    return max(min(rgb.r, rgb.g), min(max(rgb.r, rgb.g), rgb.b));
}

float2 SobelGradient(float a, float b, float c, float d, float f, float g, float h, float i)
{
    return float2(c + 2. * f + i - a - 2. * d - g, g + 2. * h + i - a - 2. * b - c);
}

float Silhouette(float depth, float otherDepth, float3 normal)
{
    float grazing = 1. - abs(normal.z);
    float threshold = max(.025, depth * lerp(.007, .06, grazing * grazing));
    return smoothstep(threshold, threshold * 2.5, otherDepth - depth);
}

float Crease(float3 normal, float3 neighbor, float2 direction)
{
    float angle = 1. - dot(normal, neighbor);
    float slope = dot(neighbor.xy - normal.xy, direction);
    return smoothstep(.12, .55, angle) * smoothstep(.015, .3, slope);
}

#endif
