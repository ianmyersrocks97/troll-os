#ifndef TROLL_MODE_RESOLVE
#define TROLL_MODE_RESOLVE
#include "TrollVisualMath.hlsl"

TEXTURE2D_X(_TrollColor);
TEXTURE2D_X(_TrollNormal);
TEXTURE2D_X(_TrollDepthUV);
TEXTURE2D(_TrollAtlas);
TEXTURE2D(_TrollGlyphs);
TEXTURE2D(_TrollProfiles);
TEXTURE2D(_TrollTypeCases);
TEXTURE2D(_TrollOverrides);
float4 _TrollAtlasLayout, _TrollAtlasBounds, _TrollStyle, _TrollPixel, _TrollTuning, _TrollGrid, _TrollSourceSize;
float4 _TrollProjection;
float4x4 _TrollWorldFromView;

struct Surface
{
    float3 color;
    float3 normal;
    float depth;
    float2 uv;
    int id, mask;
    bool covered, authoredUV;
};

Surface SampleSurface(float2 uv)
{
    Surface surface = (Surface)0;
    float4 color = SAMPLE_TEXTURE2D_X_LOD(_TrollColor, sampler_PointClamp, uv, 0);
    float4 normal = SAMPLE_TEXTURE2D_X_LOD(_TrollNormal, sampler_PointClamp, uv, 0);
    float4 depth = SAMPLE_TEXTURE2D_X_LOD(_TrollDepthUV, sampler_PointClamp, uv, 0);
    surface.color = color.rgb;
    surface.covered = color.a > .5;
    surface.normal = normal.xyz;
    surface.id = clamp((int)round(normal.a), 0, 299);
    surface.depth = depth.r;
    surface.mask = (int)round(depth.g);
    surface.authoredUV = frac(depth.g) > .125;
    surface.uv = depth.ba;
    return surface;
}

float4 MaterialProfile(int lane, int row) { return LOAD_TEXTURE2D(_TrollProfiles, int2(lane, row)); }
float4 MaterialOverrides(int row) { return LOAD_TEXTURE2D(_TrollOverrides, int2(0, row)); }
float4 PatternBytes(int cell, int row) { return round(LOAD_TEXTURE2D(_TrollGlyphs, int2(cell, row)) * 255.); }

float LocalLight(float2 uv)
{
    return InkLuma(SAMPLE_TEXTURE2D_X_LOD(_TrollColor, sampler_PointClamp, uv, 0).rgb);
}

float2 ReadSobel(float2 uv)
{
    float2 d = _TrollSourceSize.zw;
    return SobelGradient(LocalLight(uv - d), LocalLight(uv - float2(0, d.y)), LocalLight(uv + float2(d.x, -d.y)),
        LocalLight(uv - float2(d.x, 0)), LocalLight(uv + float2(d.x, 0)),
        LocalLight(uv + float2(-d.x, d.y)), LocalLight(uv + float2(0, d.y)), LocalLight(uv + d));
}

float Glyph(float code, float2 local, float2 footprint)
{
    if (code <= 32. || any(abs(local - .5) > .5)) return 0.;
    float tile = _TrollAtlasLayout.x, columns = _TrollAtlasLayout.y;
    float2 origin = float2(fmod(code, columns), floor(code / columns)) * tile;
    const float2 crop = float2(.65, .84);
    float2 domain = lerp(_TrollAtlasBounds.xy, _TrollAtlasBounds.zw, (local - .5) * crop + .485);
    float2 texel = origin + clamp(domain * tile, .5, tile - .5);
    float3 msdf = SAMPLE_TEXTURE2D_LOD(_TrollAtlas, sampler_LinearClamp, texel * _TrollAtlasLayout.zw, 0).rgb;
    float2 activeSize = (_TrollAtlasBounds.zw - _TrollAtlasBounds.xy) * tile * crop;
    float2 rate = rcp(max(footprint * activeSize, .00001));
    float distance = MedianDistance(msdf) - .5;
    float px = max(1., _TrollTuning.w * 2. * rate.x * rate.y / (rate.x + rate.y));
    return min(1., 1.48 * saturate(distance * px + .56));
}

float3 GlyphCellRandom(float2 cell, int row)
{
    uint3 v = uint3(asuint((int)cell.x), asuint((int)cell.y), (uint)(row + 1));
    v = v * 1664525u + 1013904223u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    v ^= v >> 16u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    return (float3)(v >> 8u) / 16777216.;
}

float GlyphPhaseRandom(float2 p)
{
    p = frac(p * float2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return frac(p.x * p.y);
}

float MaterialPhase(int shape, float2 p, float3 normal, float bend, float seed)
{
    float x = p.x, y = p.y;
    float stagger = frac(y * .5) * 2.;
    float random = GlyphPhaseRandom(p + seed * 19.);
    float phase = x;
    if (shape == 0) phase = x + floor(y * .5);
    if (shape == 1) phase = y + floor(x * .25);
    if (shape == 2) phase = x + stagger * 2. + floor(y * .5);
    if (shape == 3) phase = frac(x * .5) * 2. + 2. * stagger;
    if (shape == 4) phase = frac(x * .5) * 2. + stagger * 2. + floor(y * .5);
    if (shape == 5) phase = random * 131.;
    if (shape == 6) phase = x + sign(normal.z + .0001) * y;
    if (shape == 7) { float2 q = frac((p + .5) / 8.) * 8. - 4.; phase = atan2(q.y, q.x + .00001) * 1.91 + length(q) * 1.52; }
    if (shape == 8) phase = x * .5 + floor(1.35 * sin((x + .5) * .61 + seed) + y);
    if (shape == 9) phase = y + floor(GlyphPhaseRandom(float2(x, seed)) * 8.) + sin(x * .6 + y * .22);
    if (shape == 10) phase = GlyphPhaseRandom(floor(p / 3.) + seed) * 53. + random * 1.7;
    if (shape == 11) phase = y + floor(sin(x * .9 + y * .21) * 1.65) + random;
    if (shape == 12) { float2 q = frac(p / 6.) * 6.; phase = q.x == q.y ? 0. : q.x + q.y == 5. ? 1. : q.x == 0. ? 2. : 3.; }
    if (shape == 13) phase = abs(frac(x / 6.) * 6. - 3.) + floor(y * .5);
    if (shape == 14) phase = floor(abs(x - sin(y * .89) * 2. - y * .7)) + stagger;
    if (shape == 15) phase = random * 51.;
    return floor(phase + floor((normal.x - normal.y) * 1.36 + .5) + min(3., floor(bend * 2.)));
}

float4 ContourTap(float2 uv, float2 delta, float depth, float3 normal)
{
    float2 q = uv + delta * _TrollSourceSize.zw;
    float z = SAMPLE_TEXTURE2D_X_LOD(_TrollDepthUV, sampler_PointClamp, q, 0).r;
    float3 n = SAMPLE_TEXTURE2D_X_LOD(_TrollNormal, sampler_PointClamp, q, 0).xyz;
    float spacing = z > 0. ? (z - depth) / max(.08, depth) : 1.;
    return float4(n - normal, clamp(spacing * 5., -1., 1.));
}

float2 GlyphContour(float2 uv, Surface s)
{
    float4 tl = ContourTap(uv, float2(-1,1), s.depth, s.normal), tc = ContourTap(uv, float2(0,1), s.depth, s.normal);
    float4 tr = ContourTap(uv, float2(1,1), s.depth, s.normal), ml = ContourTap(uv, float2(-1,0), s.depth, s.normal);
    float4 mr = ContourTap(uv, float2(1,0), s.depth, s.normal), bl = ContourTap(uv, float2(-1,-1), s.depth, s.normal);
    float4 bc = ContourTap(uv, float2(0,-1), s.depth, s.normal), br = ContourTap(uv, float2(1,-1), s.depth, s.normal);
    float4 dx = (tr + 2. * mr + br - tl - 2. * ml - bl) * .25;
    float4 dy = (tl + 2. * tc + tr - bl - 2. * bc - br) * .25;
    float2 gradient = float2(dx.w, dy.w) * lerp(.38, 1., smoothstep(.04, .45, abs(s.normal.z)));
    [unroll] for (int i = 0; i < 3; i++)
    {
        float2 g = float2(dx[i], dy[i]);
        if (dot(g, g) > dot(gradient, gradient)) gradient = g;
    }
    return gradient;
}

static const int FamilyRows[6] = { 0, 80, 60, 4, 20, 88 };

struct Engraving
{
    Surface face;
    float3 worldNormal;
    float2 toScreenX, toScreenY;
    float density, jitter, bend;
    int count, materialPhase, family, familyRow, stroke;
};

float3 EngravingColor(float2 q)
{
    return SAMPLE_TEXTURE2D_X_LOD(_TrollColor, sampler_PointClamp, q, 0).rgb;
}

float CellTone(float2 screen, float2 delta, float2 spanX, float2 spanY, Surface s)
{
    float2 origin = screen + delta;
    float2 a = .27 * (spanX + spanY), b = .27 * (spanX - spanY);
    float3 c0 = EngravingColor(origin + a), c1 = EngravingColor(origin - a);
    float3 c2 = EngravingColor(origin + b), c3 = EngravingColor(origin - b);
    float3 lit = lerp((c0 + c1 + c2 + c3) * .25, max(max(c0, c1), max(c2, c3)), .32);
    float4 id = SAMPLE_TEXTURE2D_X_LOD(_TrollNormal, sampler_PointClamp, origin, 0);
    if (abs(id.a - s.id) > .25 || dot(id.xyz, id.xyz) < .1) lit = s.color;
    return saturate((InkLuma(lit) - .08) / .92);
}

float GlyphOctave(float2 coord, float2 fw, float2 inv, float2 screen, Engraving p)
{
    float2 plane = coord * inv, footprint = fw * inv;
    if (p.stroke != 0) return Glyph(p.stroke, frac(plane), footprint);

    float2 cell = floor(plane);
    float3 random = GlyphCellRandom(cell, p.face.id);
    if (random.x >= p.density) return 0.;
    float2 spanX = p.toScreenX / inv.x, spanY = p.toScreenY / inv.y;
    float2 position = .5 - frac(plane);
    float2 delta = clamp(spanX * position.x + spanY * position.y, -20. * _TrollSourceSize.zw, 20. * _TrollSourceSize.zw);
    float tone = CellTone(screen, delta, spanX, spanY, p.face);
    int index = clamp((int)floor(pow(tone, .85) * 12. + (random.y - .5) * .66), 1, 11);
    float native = PatternBytes(1 + index, p.familyRow).b;
    float phase = MaterialPhase(p.materialPhase, cell, p.worldNormal, p.bend, p.face.id + 1.);
    int slot = 1 + (int)floor(frac(phase / p.count) * p.count);
    float motif = PatternBytes(slot, p.face.id).r;
    float textureTone = PatternBytes(1 + index, p.face.id).a;
    bool structural = GlyphCellRandom(cell, p.face.id + 339).z < _TrollStyle.y;

    // These candidates are measured from the same 8×12 bitmap as the web press.
    float exposure = clamp(sqrt(tone) * 1.02 + (random.y - .5) * .185, .04, .999);
    int band = (int)floor(exposure * 32.);
    int shape = structural ? max(0, (int)(motif <= 32. ? textureTone : motif) - 32) : 0;
    float4 cuts = LOAD_TEXTURE2D(_TrollTypeCases, int2(shape, band));
    float code = round(cuts[min(3, (int)(random.x * 4.))] * 255.);
    if (structural)
    {
        float literal = p.family == 2 ? .22 : .41;
        if (random.z < literal) code = random.z < literal * .31 || motif <= 32. ? textureTone : motif;
    }
    else if (random.z < .38) code = native;
    float2 offset = (random.yz * 2. - 1.) * p.jitter * .62;
    float fit = 1. + .28 * p.jitter;
    float2 glyphUv = (frac(plane) - .5 - offset) * fit + .5;
    float coverage = Glyph(code, glyphUv, footprint * fit);
    if (p.family == 4 && structural)
    {
        const float2 weave = float2(.88, 1.13);
        float2 fiber = plane * weave + float2(.37, .53);
        float dye = GlyphCellRandom(floor(fiber), p.face.id + 41).x;
        float density = smoothstep(.18 + .36 * dye, .40 + .36 * dye, tone + .12 * abs(p.worldNormal.z));
        float thread = PatternBytes(1 + max(1, index - 2), p.familyRow).b;
        coverage = max(coverage, Glyph(thread, frac(fiber), footprint * weave) * density * .53);
    }
    return coverage;
}

void FaceUVJacobian(float2 screen, Surface s, float3 worldNormal, float ySign, out float2 du, out float2 dv)
{
    bool ortho = _TrollTuning.z > .5;
    #if UNITY_UV_STARTS_AT_TOP
        const float up = -1.;
    #else
        const float up = 1.;
    #endif
    float2 ndc = (screen * 2. - 1.) * float2(1., up);
    float3 ray = ortho ? float3(0., 0., -1.) : normalize(float3((ndc + _TrollProjection.zw) * _TrollProjection.xy, -1.));
    float distanceFactor = ortho ? 1. : max(.05, s.depth);
    float2 step = 2. * distanceFactor * _TrollProjection.xy * _TrollSourceSize.zw;
    float3 axisX = float3(step.x, 0., 0.);
    float3 axisY = float3(0., step.y * up * ySign, 0.);
    float facing = dot(s.normal, ray);
    float safeFacing = (facing < 0. ? -1. : 1.) * max(.025, abs(facing));
    axisX -= ray * (dot(s.normal, axisX) / safeFacing);
    axisY -= ray * (dot(s.normal, axisY) / safeFacing);
    du = WorldPrintUV(mul((float3x3)_TrollWorldFromView, axisX), worldNormal);
    dv = WorldPrintUV(mul((float3x3)_TrollWorldFromView, axisY), worldNormal);
}

float2 SignedFaceAxes(float3 normal)
{
    float3 axis = abs(normal);
    if (axis.y >= max(axis.x, axis.z)) return float2(1., -sign(normal.y));
    return axis.x >= axis.z ? float2(-sign(normal.x), 1.) : float2(sign(normal.z), 1.);
}

float2 AuthoredAxis(float2 screen, float2 pixel, float2 pitch, Surface s, float2 fallback)
{
    [unroll] for (int side = 1; side >= -1; side -= 2)
    {
        Surface neighbor = SampleSurface(screen + pixel * side);
        if (!neighbor.authoredUV || neighbor.id != s.id || dot(neighbor.normal, s.normal) < .72 ||
            abs(neighbor.depth - s.depth) > .07 * s.depth) continue;
        float2 delta = (neighbor.uv - s.uv) * side;
        float2 axis = delta / pitch;
        if (dot(axis, axis) >= 1.e-12) return delta;
    }
    return fallback;
}

float3 Ascii(Surface s, float2 screen, float4 changes, float2 dt, float2 ds, float2 normalRate, float idBreak, float ySign)
{
    if (_TrollStyle.w < .5) return s.color;
    float luminance = InkLuma(s.color);
    const float3 ink = float3(.010, .014, .021);
    if (luminance < .08) return ink;
    float4 profile = MaterialProfile(0, s.id);
    float scale = changes.x > 0. ? changes.x : profile.x;
    float4 rules = MaterialProfile(1, s.id);
    float2 pitch = max(.01, profile.yz * scale * _TrollStyle.z);
    if (changes.x <= 0.)
    {
        float reference = profile.x * _TrollStyle.z;
        float bounded = profile.x < .15 ? clamp(reference, .12, .14) :
            profile.x < .22 ? clamp(reference, .16, .21) : clamp(reference, .22, .264);
        pitch = clamp(bounded * profile.yz, .12, .264);
    }
    float3 worldNormal = mul((float3x3)_TrollWorldFromView, s.normal);
    float2 contour = GlyphContour(screen, s) * float2(1., ySign);
    float strength = length(contour);
    bool discontinuity = strength > .36 || idBreak > .5;
    float2 pixel = _TrollSourceSize.zw * float2(1., ySign);
    float2 orientation = SignedFaceAxes(worldNormal);
    float2 surfaceUV = s.uv;
    if (discontinuity)
    {
        FaceUVJacobian(screen, s, worldNormal, ySign, dt, ds);
        dt *= orientation;
        ds *= orientation;
        if (s.authoredUV)
        {
            dt = AuthoredAxis(screen, float2(pixel.x, 0.), pitch, s, dt);
            ds = AuthoredAxis(screen, float2(0., pixel.y), pitch, s, ds);
        }
    }
    if (!s.authoredUV)
    {
        surfaceUV *= orientation;
        if (!discontinuity)
        {
            dt *= orientation;
            ds *= orientation;
        }
    }
    if (s.id == 60 || s.id == 70 || s.id == 77)
    {
        float wave = _Time.y * 1.6 + surfaceUV.y * 2.;
        surfaceUV.x += sin(wave) * .027;
        float gradient = cos(wave) * .054;
        dt.x += gradient * dt.y;
        ds.x += gradient * ds.y;
    }
    if (s.id >= 80 && s.id <= 83) surfaceUV += float2(.18, s.id == 82 ? .7 : .035) * _Time.y;
    if (s.id == 84 || s.id == 85 || s.id == 94 || s.id == 172) surfaceUV.y += _Time.y * .85;
    if (s.id == 87 || s.id == 96 || s.id == 100 || s.id == 102 || s.id == 113) surfaceUV.y -= _Time.y * .64;
    float2 coordinate = surfaceUV / pitch;
    float2 dx = dt / pitch, dy = ds / pitch;
    float2 fw = max(abs(dx) + abs(dy), .000001);
    float2 tangent = dx * -contour.y + dy * contour.x;
    float gx = tangent.y, gy = -tangent.x;
    float ax = abs(gx), ay = abs(gy);
    float2 need = log2(max(.0001, fw * float2(7., 8.5)));
    float lod = clamp(max(need.x, need.y), -10., 14.);
    float t = smoothstep(.12, .53, frac(lod));
    float det = dx.x * dy.y - dx.y * dy.x;
    float2 inverseX = abs(det) > 1.e-9 ? float2(dy.y, -dx.y) / det : float2(1., 0.);
    float2 inverseY = abs(det) > 1.e-9 ? float2(-dy.x, dx.x) / det : float2(0., 1.);
    float2 along = float2(length(inverseX), length(inverseY));
    // At grazing angles the inverse Jacobian measures the full length of the glyph along a row.
    float2 shear = clamp(log2(max(1., along * fw)), 0., 1.35);
    float2 subdivision = floor(max(0., lod - need + shear + float2(.66, .12)));
    float2 inv = exp2(subdivision - floor(lod));
    Engraving engraved;
    engraved.face = s;
    engraved.worldNormal = worldNormal;
    engraved.toScreenX = inverseX * pixel;
    engraved.toScreenY = inverseY * pixel;
    engraved.density = changes.y >= 0. ? changes.y : profile.w;
    engraved.jitter = rules.x;
    float2 surfaceRate = max(.001, float2(length(dt), length(ds)));
    engraved.bend = clamp(length(normalRate / surfaceRate) * scale, 0., 1.5);
    engraved.count = max(1, (int)PatternBytes(0, s.id).r);
    engraved.materialPhase = (int)rules.w;
    engraved.family = clamp((int)rules.z, 0, 5);
    engraved.familyRow = FamilyRows[engraved.family];
    engraved.stroke = strength > .36 ? (ax > ay * 1.9 ? 124 : ay > ax * 1.9 ? 45 : gx * gy > 0. ? 92 : 47) : 0;
    float glyph = t < 1. ? GlyphOctave(coordinate, fw, inv, screen, engraved) : 0.;
    if (t > 0.) glyph = lerp(glyph, GlyphOctave(coordinate, fw, inv * .5, screen, engraved), t);
    return lerp(ink, max(s.color, .075), glyph);
}

static const float2 Neighbors[8] = {
    float2(-1,-1), float2(0,-1), float2(1,-1), float2(-1,0),
    float2(1,0), float2(-1,1), float2(0,1), float2(1,1)
};

bool SameSurface(Surface a, Surface b)
{
    float tolerance = max(.035, a.depth * lerp(.009, .045, 1. - abs(a.normal.z)));
    return b.covered && a.id == b.id && a.mask == b.mask && abs(a.depth - b.depth) < tolerance && dot(a.normal, b.normal) > .72;
}

float2 PixelGrid()
{
    return float2(round(_TrollGrid.y * _TrollSourceSize.x / _TrollSourceSize.y), _TrollGrid.y);
}

float3 PixelArt(Surface fine, float2 screen, float2 dt, float2 ds)
{
    float2 grid = PixelGrid();
    float2 phase = _TrollGrid.zw;
    float2 cell = floor(screen * grid + phase) - phase;
    float2 center = (cell + .5) / grid;
    Surface chosen = SampleSurface(center);
    if (!SameSurface(fine, chosen)) chosen = fine;
    float outline = 0., crease = 0.;
    [unroll] for (int i = 0; i < 8; i++)
    {
        float2 dir = Neighbors[i];
        Surface neighbor = SampleSurface(center + dir / grid);
        float neighborDepth = neighbor.covered ? neighbor.depth : chosen.depth + 10.;
        outline = max(outline, Silhouette(chosen.depth, neighborDepth, chosen.normal));
        if (neighbor.covered && neighbor.mask > 0 && abs(neighborDepth - chosen.depth) < max(.12, chosen.depth * .04))
            crease = max(crease, Crease(chosen.normal, neighbor.normal, normalize(dir)) * (.55 + .45 * max(0., dot(normalize(dir), float2(.6, .8)))));
    }

    int ss = _TrollPixel.x > 2.5 ? 4 : 2;
    float3 color = 0.;
    float weight = 0.;
    [loop] for (int y = 0; y < ss; y++)
    [loop] for (int x = 0; x < ss; x++)
    {
        float2 offset = (float2(x, y) + .5) / ss;
        float2 tapUv = (cell + offset) / grid;
        Surface tap = SampleSurface(tapUv);
        if (!SameSurface(chosen, tap)) continue;
        color += tap.color;
        weight += 1.;
    }
    color = weight > 0. ? color / weight : chosen.color;

    // Reproject the nearest world texel into the image using local surface derivatives.
    float determinant = dt.x * ds.y - ds.x * dt.y;
    if (abs(determinant) > .0000001)
    {
        float2 nearest = (floor(fine.uv * _TrollPixel.y) + .5) / _TrollPixel.y - fine.uv;
        float2 delta = float2(ds.y * nearest.x - ds.x * nearest.y, dt.x * nearest.y - dt.y * nearest.x) / determinant;
        float2 surfaceUv = screen + clamp(delta, -3., 3.) * _TrollSourceSize.zw;
        Surface stable = SampleSurface(surfaceUv);
        if (SameSurface(chosen, stable))
        {
            float2 crisp = SharpBilinear(surfaceUv * _TrollSourceSize.xy, .33) * _TrollSourceSize.zw;
            float3 sharpColor = SAMPLE_TEXTURE2D_X_LOD(_TrollColor, sampler_LinearClamp, crisp, 0).rgb;
            color = lerp(color, lerp(sharpColor, stable.color, outline), .6);
        }
    }

    float feature = saturate(max(outline, crease * .72) * _TrollPixel.w);
    color = lerp(color, chosen.color * .46, feature * .86);
    float bands = _TrollPixel.z - 1.;
    float luma = max(.001, InkLuma(color));
    float stepLight = max(.10, floor(saturate(luma) * bands + .5) / bands);
    color *= lerp(1., stepLight / luma, .64);
    if (_TrollTuning.y > .5)
    {
        float2 pattern = fmod(floor(cell + phase), 4.);
        float dither = (fmod(pattern.x * 2. + pattern.y * 3. + fmod(pattern.y, 2.) * 5., 16.) - 7.5) / 255.;
        color = max(0., color + dither);
    }
    if (_TrollTuning.x > 0.)
    {
        float3 levels = float3(3., 3., _TrollTuning.x > 32. ? 3. : 1.);
        color = floor(saturate(color) * levels + .5) / levels;
    }
    return color;
}

float3 Paper(Surface s, float2 screen)
{
    float gray = InkLuma(s.color);
    float2 fiber = s.uv * float2(92., 390.);
    float grain = ValueNoise(fiber) * .065 + Hash21(floor(fiber * 1.8)) * .029;
    float layer = floor(saturate(gray + grain * .4) * 5.) * .2;
    float3 pulp = lerp(float3(.12, .083, .06), float3(.98, .87, .67), layer);
    float3 pigment = lerp(pulp, pulp * max(.48, s.color / max(.18, gray)), .32);
    float tear = ValueNoise(s.uv * 88.) * .26 + .18;
    float ridge = smoothstep(tear, tear + .31, length(ReadSobel(screen)));
    return max(0., lerp(pigment - grain, float3(.94, .87, .68) - grain, ridge * .54));
}

int AutomaticHybridMode(int id)
{
    int family = _TrollStyle.w > .5 ? (int)MaterialProfile(1, id).z : -1;
    bool masonry = (id >= 7 && id <= 10) || id == 17 || id == 19 || id == 48 || id == 56;
    bool landscape = id == 59 || family == 1 || family == 2;
    return landscape ? 2 : masonry ? 3 : 1;
}

float4 ResolveTrollMode(float2 uv)
{
    Surface surface = SampleSurface(uv);
    float2 dt = ddx(surface.uv), ds = ddy(surface.uv);
    float2 normalRate = float2(length(ddx(surface.normal)), length(ddy(surface.normal)));
    float idBreak = fwidth((float)surface.id);
    float ySign = ddy(uv.y) >= 0. ? 1. : -1.;
    if (!surface.covered) return SAMPLE_TEXTURE2D_X_LOD(_BlitTexture, sampler_LinearClamp, uv, 0);
    int mode = (int)_TrollStyle.x;
    if (mode == 0 || surface.mask == 0) return float4(surface.color, 1.);
    float4 changes = MaterialOverrides(surface.id);
    if (mode == 4)
    {
        int overrideMode = (int)changes.z;
        int authoredMode = surface.mask > 1 ? surface.mask - 1 : AutomaticHybridMode(surface.id);
        mode = overrideMode > 0 ? overrideMode : authoredMode;
        if (mode == 4) return float4(surface.color, 1.);
    }
    if (mode == 1) return float4(Ascii(surface, uv, changes, dt, ds, normalRate, idBreak, ySign), 1.);
    if (mode == 2) return float4(PixelArt(surface, uv, dt, ds), 1.);
    if (mode == 3) return float4(Paper(surface, uv), 1.);
    return float4(surface.color, 1.);
}

#endif
