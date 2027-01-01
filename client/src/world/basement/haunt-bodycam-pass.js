// WebGL2 HDR post-processing pipeline porting BodycamDarkness.shader + HauntWorldRestyle.hlsl
// (all 14 WORLD_* modes / 18 HauntStyle presets) and implementing:
// - Step 9: Multi-pass separable HDR Bloom (half-res + quarter-res ping-pong)
// - Step 11: Per-object (rigid + skinned) & depth-reconstructed camera Motion Blur
// - Step 12: Linear-HDR Filmic ACES Tone Mapping with survival-horror split-toning
// - Step 14: Depth-aware raymarched height-stratified Volumetric Fog with light scatter
// Enforces safety floors: <= 3 Hz flicker, walking floor >= 0.22 adult / >= 0.40 KidMode,
// KidMode grain <= 0.045 / pixel <= 2 / zero scanlines, and full freeze on ALL-STOP.

import {THREE} from '../stage.js'
import {BODYCAM_DEFAULTS, WORLD_MODES, computeEffectiveBodycamParams} from './haunt-data.js'
export {BODYCAM_DEFAULTS, WORLD_MODES, computeEffectiveBodycamParams}

const VERT = /* glsl */`
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`

const BLOOM_EXTRACT_FRAG = /* glsl */`
  precision highp float;
  uniform sampler2D tInput;
  uniform float uThreshold, uKnee;
  varying vec2 vUv;
  void main() {
    vec3 c = max(texture2D(tInput, vUv).rgb, vec3(0.0));
    float br = max(c.r, max(c.g, c.b));
    float soft = clamp(br - uThreshold + uKnee, 0.0, 2.0 * uKnee);
    soft = (soft * soft) / max(4.0 * uKnee, 1e-4);
    float contrib = max(soft, br - uThreshold) / max(br, 1e-4);
    gl_FragColor = vec4(min(c * contrib, vec3(8.0)), 1.0);
  }
`

const BLUR_FRAG = /* glsl */`
  precision highp float;
  uniform sampler2D tInput;
  uniform vec2 uDir;
  varying vec2 vUv;
  void main() {
    vec3 sum = texture2D(tInput, vUv).rgb * 0.227027;
    sum += texture2D(tInput, clamp(vUv + uDir * 1.384615, 0.0, 1.0)).rgb * 0.316216;
    sum += texture2D(tInput, clamp(vUv - uDir * 1.384615, 0.0, 1.0)).rgb * 0.316216;
    sum += texture2D(tInput, clamp(vUv + uDir * 3.230769, 0.0, 1.0)).rgb * 0.070270;
    sum += texture2D(tInput, clamp(vUv - uDir * 3.230769, 0.0, 1.0)).rgb * 0.070270;
    gl_FragColor = vec4(sum, 1.0);
  }
`

const VEL_VERT_RIGID = /* glsl */`
  uniform mat4 uPrevModel;
  uniform mat4 uPrevViewProj;
  varying vec4 vCurrClip;
  varying vec4 vPrevClip;
  void main() {
    vec4 currW = modelMatrix * vec4(position, 1.0);
    vec4 prevW = uPrevModel * vec4(position, 1.0);
    vCurrClip = projectionMatrix * viewMatrix * currW;
    vPrevClip = uPrevViewProj * prevW;
    gl_Position = vCurrClip;
  }
`

const VEL_VERT_SKINNED = /* glsl */`
  #include <common>
  #include <skinning_pars_vertex>
  uniform mat4 uPrevModel;
  uniform mat4 uPrevViewProj;
  varying vec4 vCurrClip;
  varying vec4 vPrevClip;
  void main() {
    vec3 transformed = position;
    #include <skinbase_vertex>
    #include <skinning_vertex>
    vec4 currW = modelMatrix * vec4(transformed, 1.0);
    vec4 prevW = uPrevModel * vec4(transformed, 1.0);
    vCurrClip = projectionMatrix * viewMatrix * currW;
    vPrevClip = uPrevViewProj * prevW;
    gl_Position = vCurrClip;
  }
`

const VEL_FRAG = /* glsl */`
  precision highp float;
  varying vec4 vCurrClip;
  varying vec4 vPrevClip;
  void main() {
    vec2 cUv = (vCurrClip.xy / max(abs(vCurrClip.w), 1e-4)) * 0.5 + 0.5;
    vec2 pUv = (vPrevClip.xy / max(abs(vPrevClip.w), 1e-4)) * 0.5 + 0.5;
    vec2 vel = clamp(cUv - pUv, vec2(-0.032), vec2(0.032));
    gl_FragColor = vec4(vel, 0.0, 1.0);
  }
`

const FRAG = /* glsl */`
  precision highp float;
  uniform sampler2D _BlitTexture;
  uniform sampler2D _SceneDepth;
  uniform sampler2D _BloomHalf;
  uniform sampler2D _BloomQuarter;
  uniform sampler2D _VelocityTex;
  uniform vec2 _Res;
  uniform float _Near, _Far;
  uniform vec4 _HP0; // x time, y darkness, z flashlight intensity, w grain strength
  uniform vec4 _HP1; // x vignette, y chroma, z scanline, w macroblock freq
  uniform vec4 _HP2; // x flash uv.x, y flash uv.y, z inner r, w outer r
  uniform vec4 _HP3; // x flicker, y band, z exposure, w aces mix
  uniform vec4 _HP4; // x black lift, y saturation, z fx on, w dropout
  uniform vec4 _HP5; // x ambient floor, y grain size, z tint strength, w barrel
  uniform vec4 _HP6; // x chroma bleed, y room light taken, zw unused
  uniform vec4 _HP7; // x env depth on, y depth fog density, z flash range, w frost
  uniform vec3 _HTint;
  uniform float _HauntWorldMode, _HauntWorldMix, _HauntWorldFloor, _HauntStyleAge, _HauntKidMode;
  uniform vec4 _HauntWorldLook;
  uniform vec4 _HauntWorldQuant;
  uniform float _Passthrough;
  uniform float _HdrBloomOn, _BloomStrength;
  uniform float _MotionBlurOn, _MotionBlurScale;
  uniform float _AcesLinearOn;
  uniform float _VolFogOn, _VolFogSteps, _FogTime, _VolFogScale;
  uniform mat4 _InvViewProj, _PrevViewProj;
  uniform vec3 _CamPos, _CamDir;
  varying vec2 vUv;

  float Hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
  }
  float Hash13(vec3 p3) {
    p3 = fract(p3 * 0.1031);
    p3 += dot(p3, p3.zyx + 31.32);
    return fract((p3.x + p3.y) * p3.z);
  }
  float PatNoise(vec3 p) {
    vec3 c = floor(p), f = p - c;
    f = f * f * (3.0 - 2.0 * f);
    float a = mix(Hash13(c), Hash13(c + vec3(1,0,0)), f.x);
    float b = mix(Hash13(c + vec3(0,1,0)), Hash13(c + vec3(1,1,0)), f.x);
    float d = mix(Hash13(c + vec3(0,0,1)), Hash13(c + vec3(1,0,1)), f.x);
    float e = mix(Hash13(c + vec3(0,1,1)), Hash13(c + vec3(1,1,1)), f.x);
    return mix(mix(a, b, f.y), mix(d, e, f.y), f.z);
  }
  float PatBayer2(vec2 a) { a = floor(a); return fract(a.x * 0.5 + a.y * a.y * 0.75); }
  float PatBayer4(vec2 a) { a = mod(floor(a), 4.0); return PatBayer2(a * 0.5) * 0.25 + PatBayer2(a); }
  float PatSteps(float x, float n, float aa) {
    x = clamp(x, 0.0, 1.0) * n;
    float c = floor(x);
    return clamp((c + smoothstep(1.0 - max(aa * n, 0.04), 1.0, x - c)) / n, 0.0, 1.0);
  }
  float PatHatch(vec2 p, float dark, float levels, float aa) {
    vec2 w0 = vec2(0.7071, 0.7071), w1 = vec2(0.7071, -0.7071), w2 = vec2(0.10, 0.995), w3 = vec2(0.995, 0.10);
    float ink = 0.0;
    float bend = 0.18 * sin(p.x * 0.61 + 1.7 * sin(p.y * 0.37));
    for (int k = 0; k < 4; k++) {
      vec2 wk = k == 0 ? w0 : k == 1 ? w1 : k == 2 ? w2 : w3;
      float width = 0.34 * clamp(dark * levels - float(k), 0.0, 1.0) * step(float(k) + 0.5, levels);
      float d = abs(fract(dot(p, wk) + bend + float(k) * 0.31) - 0.5);
      ink = max(ink, (1.0 - smoothstep(width - aa, width + aa, d)) * step(0.01, width));
    }
    return clamp(ink, 0.0, 1.0);
  }
  float PatGlyph(vec2 q, float level) {
    vec2 dotAt = floor(vec2(q.x, 1.0 - q.y) * 6.0);
    if (max(dotAt.x, dotAt.y) > 4.5 || level < 0.0) return 0.0;
    float bits = level < 3.5 ? (level < 1.5 ? (level < 0.5 ? 4096.0 : 65600.0) : (level < 2.5 ? 332772.0 : 15255086.0))
                             : (level < 5.5 ? (level < 4.5 ? 23385164.0 : 15252014.0) : (level < 6.5 ? 13199452.0 : 11512810.0));
    return mod(floor(bits / floor(exp2(dotAt.x + dotAt.y * 5.0) + 0.5)), 2.0);
  }
  float PatStitch(vec2 uv) {
    vec2 c = vec2(abs(fract(uv.x) - 0.5), fract(uv.y));
    float d = abs(c.x - mix(0.10, 0.38, fract(c.y + 0.15))) * 4.2;
    return sqrt(clamp(1.0 - d * d, 0.0, 1.0)) * (0.75 + 0.25 * sin(clamp(c.y, 0.0, 1.0) * 3.14159265));
  }
  vec3 AcesFilm(vec3 x) {
    return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
  }
  float WorldLum(vec3 c) { return dot(c, vec3(0.299, 0.587, 0.114)); }
  vec3 LinearToSRGB(vec3 c) {
    c = clamp(c, 0.0, 1.0);
    return mix(c * 12.92, 1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), c));
  }
  vec3 SampleRawLinear(vec2 uv) {
    return max(texture2D(_BlitTexture, clamp(uv, 0.0, 1.0)).rgb, vec3(0.0));
  }
  vec3 WorldTap(vec2 uv) { return LinearToSRGB(SampleRawLinear(uv)); }
  float RawDepth(vec2 uv) { return texture2D(_SceneDepth, clamp(uv, 0.0, 1.0)).r; }
  float WorldDepth(vec2 uv) {
    if (_HP7.x < 0.5) return 0.0;
    float z = RawDepth(uv) * 2.0 - 1.0;
    return (2.0 * _Near * _Far) / max(_Far + _Near - z * (_Far - _Near), 1e-4);
  }
  vec3 ReconstructWorldPos(vec2 uv, float depthVal) {
    vec4 ndc = vec4(uv * 2.0 - 1.0, depthVal * 2.0 - 1.0, 1.0);
    vec4 wp = _InvViewProj * ndc;
    return wp.xyz / max(abs(wp.w), 1e-4);
  }

  vec3 EvalVolumetricFog(vec2 uv, float rawD, float linearDist) {
    float maxDist = min(max(linearDist, 0.2), 18.0);
    vec3 worldEnd = ReconstructWorldPos(uv, rawD);
    vec3 rayDir = normalize(worldEnd - _CamPos);
    float jitter = Hash12(uv * _Res + fract(_FogTime) * 37.0);
    vec3 scatter = vec3(0.0);
    float steps = max(4.0, _VolFogSteps);
    float stepLen = maxDist / steps;
    float trans = 1.0;
    bool kid = _HauntKidMode > 0.5;
    vec3 ambCol = kid ? vec3(0.14, 0.18, 0.24) : vec3(0.016, 0.025, 0.042);

    for (int i = 0; i < 14; i++) {
      if (float(i) >= steps) break;
      float t = (float(i) + jitter) * stepLen;
      vec3 p = _CamPos + rayDir * t;
      // Low-lying height-stratified floor fog pool (0..1.45m) with slow noise wisps
      float hPool = exp(-max(p.y, 0.0) * 1.45);
      float wisp = 0.65 + 0.55 * PatNoise(p * 0.52 + vec3(_FogTime * 0.14, 0.0, -_FogTime * 0.11));
      float density = (0.006 + (kid ? 0.022 : 0.044) * hPool) * wisp * max(0.3, _VolFogScale);
      float alpha = 1.0 - exp(-density * stepLen);

      vec3 lightSum = ambCol;
      // Flashlight cone scatter
      vec3 toP = p - _CamPos;
      float dTorch = length(toP);
      float cone = smoothstep(0.68, 0.96, dot(toP / max(dTorch, 1e-4), _CamDir));
      lightSum += vec3(0.95, 0.90, 0.78) * cone * (0.95 / (1.0 + 0.16 * dTorch * dTorch));
      // Center pendant bulb warm scatter
      float dBulb = length(p - vec3(0.0, 2.82, 0.0));
      lightSum += vec3(1.0, 0.84, 0.56) * (0.72 / (1.0 + 0.34 * dBulb * dBulb));
      // Primary Troll OS green CRT scatter (subtle local glow)
      float dCrt = length(p - vec3(5.85, 1.48, 2.28));
      lightSum += vec3(0.28, 0.95, 0.54) * (0.28 / (1.0 + 0.75 * dCrt * dCrt));
      // Furnace ember warm scatter
      float dFurn = length(p - vec3(5.6, 1.15, -5.15));
      lightSum += vec3(1.0, 0.38, 0.14) * (0.48 / (1.0 + 0.55 * dFurn * dFurn));
      // Moonlight window scatter (SE + NE + ES)
      float dW1 = length(p - vec3(3.85, 2.35, 6.2));
      float dW2 = length(p - vec3(2.65, 2.35, -6.2));
      float dW3 = length(p - vec3(7.1, 2.35, 4.65));
      lightSum += vec3(0.42, 0.66, 1.0) * (0.78 / (1.0 + 0.36 * dW1 * dW1) + 0.72 / (1.0 + 0.36 * dW2 * dW2) + 0.60 / (1.0 + 0.36 * dW3 * dW3));

      scatter += trans * lightSum * alpha;
      trans *= 1.0 - alpha * (kid ? 0.36 : 0.62);
      if (trans < 0.12) break;
    }
    return scatter;
  }

  vec3 EvalWorldMode(int mode, vec3 col, vec3 feed, vec2 uv, vec2 pixel, vec2 px, float metres, float lit, float lum, float edge) {
    float cell = clamp(_HauntWorldLook.x, 1.0, 24.0);
    float steps = clamp(_HauntWorldLook.y, 2.0, 16.0);
    float inkOn = _HauntWorldLook.z;
    float tooth = _HauntWorldLook.w;
    bool kid = _HauntKidMode > 0.5;
    vec3 tint = _HTint;
    vec3 made = col;

    if (mode == 2 || mode == 3) {
      float flat_ = PatSteps(lum, steps, 0.05) + 0.5 / steps;
      made = col * (flat_ / max(lum, 0.02));
      made = mix(vec3(WorldLum(made)), made, mode == 3 ? 1.20 : 1.35);
      made *= 1.0 - edge * inkOn * (mode == 3 ? 0.45 : 0.85);
    } else if (mode == 4) {
      vec3 tube = tint * (0.10 + 1.15 * lum) + pow(lum, 3.0) * 0.35;
      float stripe = mod(floor(pixel.x / 2.0), 3.0);
      vec3 rgbMask = vec3(stripe < 0.5 ? 1.0 : 0.0, stripe > 0.5 && stripe < 1.5 ? 1.0 : 0.0, stripe > 1.5 ? 1.0 : 0.0);
      tube *= mix(vec3(1.0), vec3(0.82) + 0.54 * rgbMask, tooth * 0.6);
      if (!kid) tube *= 1.0 - 0.14 * (0.5 + 0.5 * cos(pixel.y * 6.2831853 / max(cell, 3.0)));
      made = tube * (1.0 + 0.05 * sin(_HauntStyleAge * 1.3 + uv.y * 5.0));
    } else if (mode == 5) {
      float cut = PatBayer4(pixel / max(cell, 1.0)) - 0.46875;
      float tone = floor(clamp(lum, 0.0, 1.0) * (steps - 1.0) + 0.5 + cut * 0.98) / (steps - 1.0);
      made = mix(tint * 0.05, tint, clamp(tone, 0.0, 1.0));
    } else if (mode == 6) {
      float rag = PatNoise(vec3(pixel / 26.0, 1.0)) * 0.7 + PatNoise(vec3(pixel / 7.0, 2.0)) * 0.3 - 0.5;
      float at = metres > 0.0 ? log2(max(metres, 0.3)) * 1.6 + 4.0 + rag * 0.22 : lum * steps + rag * 0.35;
      float sheet = floor(at), tear = 1.0 - smoothstep(0.02, 0.10, fract(at));
      float fibre = PatNoise(vec3(pixel.x / 2.2, pixel.y / 14.0, 3.0));
      vec3 kraft = mix(vec3(1.0, 0.96, 0.88), vec3(0.86, 0.74, 0.58), Hash12(vec2(sheet, 5.0)));
      made = kraft * (0.12 + PatSteps(lum, steps, 0.08) * 0.95 + 0.5 / steps) * mix(1.0, 0.86 + 0.28 * fibre, tooth);
      made = mix(made, vec3(0.98, 0.97, 0.94) * clamp(0.35 + lum, 0.0, 1.0), tear * 0.8);
    } else if (mode == 7 || mode == 8) {
      float big = min(max(_HauntWorldQuant.y, 1.0), kid ? 2.0 : 4.0);
      vec2 corner = floor(pixel / big);
      made = big > 1.5 ? WorldTap(uv + ((corner + 0.5) * big - pixel) * px) * lit : col;
      if (mode == 7) {
        made = floor(clamp(made, 0.0, 1.0) * 31.0 + (PatBayer4(corner) - 0.46875) * _HauntWorldQuant.x + 0.5) / 31.0;
      } else {
        float top = max(made.r, max(made.g, made.b));
        made *= max(floor(clamp(top, 0.0, 1.0) * steps + 0.5), 0.5) / steps / max(top, 0.02);
        vec2 far_ = px * big * 2.0;
        float a = WorldDepth(uv + vec2(far_.x, 0.0)), b = WorldDepth(uv - vec2(far_.x, 0.0));
        float c = WorldDepth(uv + vec2(0.0, far_.y)), d = WorldDepth(uv - vec2(0.0, far_.y));
        float jump = metres > 0.0 ? max(max(a, b), max(c, d)) - metres : 0.0;
        float back = metres > 0.0 ? metres - min(min(a, b), min(c, d)) : 0.0;
        made *= 1.0 - 0.65 * inkOn * smoothstep(0.12, 0.30, jump);
        made *= 1.0 + 0.25 * inkOn * smoothstep(0.12, 0.30, back);
      }
    } else if (mode == 9) {
      float size = max(cell, 6.0);
      vec2 at = floor(pixel / size), q = pixel / size - at;
      float tone = WorldLum(WorldTap(uv + ((at + 0.5) * size - pixel) * px)) * lit;
      float own = Hash12(at), roll = Hash12(at + floor(_HauntStyleAge * 0.5 + own * 13.0) * 1.7);
      float mark = PatGlyph(q, clamp(floor(tone * 8.0 + roll * 2.0 - 0.6), 0.0, 7.0));
      made = mix(vec3(lum) * tint, col, 0.35) * 0.80 + tint * mark * (0.10 + 0.55 * tone);
    } else if (mode == 10) {
      vec2 r = px * 3.5 * max(cell, 1.0);
      vec3 wet = (WorldTap(uv + r) + WorldTap(uv - r) + WorldTap(uv + vec2(r.x, -r.y)) + WorldTap(uv + vec2(-r.x, r.y))) * 0.25 * lit;
      float grain = PatNoise(vec3(pixel / 3.1, 7.0)) * 0.6 + PatNoise(vec3(pixel / 9.0, 8.0)) * 0.4;
      float pool = smoothstep(0.02, 0.14, abs(WorldLum(wet) - lum));
      made = mix(wet, col, 0.35);
      made = mix(vec3(WorldLum(made)), made, 1.20);
      made = mix(made, made * lit + (1.0 - made) * 0.22 * min(lit, 1.0), 0.8);
      made *= 1.0 - 0.30 * pool * inkOn;
      made *= 1.0 + tooth * 0.22 * (grain - 0.5);
    } else if (mode == 11) {
      float ink = PatHatch(pixel / max(cell, 4.0), clamp(1.0 - lum * 1.35, 0.0, 1.0), min(steps, 4.0), 0.12);
      float grain = PatNoise(vec3(pixel / 2.7, 4.0));
      vec3 paper = mix(vec3(0.95, 0.93, 0.88), clamp(col * 1.4, 0.0, 1.0), 0.25) * clamp(0.35 + lum * 1.2, 0.0, 1.0) * mix(1.0, 0.90 + 0.20 * grain, tooth);
      made = paper * (1.0 - 0.90 * max(ink, edge * inkOn));
    } else if (mode == 12) {
      vec2 r = px * max(cell, 2.0);
      vec3 best = col / max(lit, 0.05);
      float calm = 9.0;
      for (int k = 0; k < 4; k++) {
        vec2 way = vec2(k == 0 || k == 3 ? 1.0 : -1.0, k < 2 ? 1.0 : -1.0) * r;
        vec3 a = WorldTap(uv + way * 0.5), b = WorldTap(uv + way * vec2(1.4, 0.5)), c = WorldTap(uv + way * vec2(0.5, 1.4));
        vec3 mean = (a + b + c) / 3.0;
        float rough = dot(abs(a - mean) + abs(b - mean) + abs(c - mean), vec3(1.0));
        if (rough < calm) { calm = rough; best = mean; }
      }
      float mark = PatNoise(vec3((pixel.x + pixel.y) / 22.0, (pixel.x - pixel.y) / 4.0, 6.0));
      made = mix(vec3(WorldLum(best)), best, 1.25) * lit;
      made *= 1.0 + tooth * 0.30 * (mark - 0.5);
    } else if (mode == 13) {
      float size = clamp(cell, 6.0, 16.0);
      vec2 at = pixel / size, mid = (floor(at) + 0.5) * size;
      float stitch = PatStitch(at);
      made = mix(col, WorldTap(uv + (mid - pixel) * px) * lit, 0.55);
      made *= mix(1.0, 0.62 + 0.55 * stitch, tooth);
    }
    return made;
  }

  void main() {
    vec2 uv = vUv;
    if (_Passthrough > 0.5) {
      gl_FragColor = vec4(WorldTap(uv), 1.0);
      return;
    }
    float aspect = _Res.x / max(_Res.y, 1.0);
    float t = _HP0.x;
    float fx = _HP4.z;

    vec2 fromCenter = uv - 0.5;
    vec2 sampleUV = uv;
    float bandMask = 0.0;
    if (fx > 0.5) {
      float barrelK = _HP5.w;
      vec2 ac = fromCenter * vec2(aspect, 1.0);
      float r2 = dot(ac, ac);
      sampleUV = clamp(0.5 + fromCenter * (1.0 + barrelK * (r2 - 0.35)), 0.0, 1.0);

      vec2 block = floor(_Res * sampleUV / 16.0);
      float blockRoll = Hash13(vec3(block, floor(t * 3.0)));
      float blockHit = step(1.0 - _HP1.w * 0.02, blockRoll);
      sampleUV = mix(sampleUV, (block + 0.5) * 16.0 / _Res, blockHit);

      float slot = floor(t / 7.0);
      float inSlot = fract(t / 7.0) * 7.0;
      float bandActive = step(0.45, Hash12(vec2(slot, 3.7))) * step(inSlot, 0.4);
      float bandY = fract(Hash12(vec2(slot, 9.1)) + inSlot * 0.8);
      bandMask = bandActive * (1.0 - smoothstep(0.0, 0.035, abs(uv.y - bandY))) * _HP3.y;
      sampleUV.x = clamp(sampleUV.x + bandMask * (Hash12(vec2(floor(uv.y * 90.0), floor(t * 3.0))) - 0.5) * 0.06, 0.0, 1.0);
    }

    float rawD = RawDepth(sampleUV);
    float metres = WorldDepth(sampleUV);

    // Sample scene buffer (linear HDR if _AcesLinearOn > 0.5, else legacy sRGB)
    vec3 linearCol = SampleRawLinear(sampleUV);
    if (_MotionBlurOn > 0.5 && _MotionBlurScale > 0.001) {
      vec4 objVel = texture2D(_VelocityTex, sampleUV);
      vec2 vel = vec2(0.0);
      if (objVel.a > 0.5) {
        vel = objVel.xy;
      } else if (_HP7.x > 0.5) {
        vec3 wp = ReconstructWorldPos(sampleUV, rawD);
        vec4 prevClip = _PrevViewProj * vec4(wp, 1.0);
        vec2 prevUv = (prevClip.xy / max(abs(prevClip.w), 1e-4)) * 0.5 + 0.5;
        vel = clamp(sampleUV - prevUv, vec2(-0.032), vec2(0.032));
      }
      vel *= _MotionBlurScale;
      float vLen = length(vel);
      if (vLen > 0.0008) {
        vec3 acc = linearCol;
        for (int s = 1; s < 8; s++) {
          float k = (float(s) / 7.0 - 0.5);
          acc += SampleRawLinear(sampleUV + vel * k);
        }
        linearCol = acc * 0.125;
      }
    }

    // Step 14: Depth-aware raymarched height-stratified Volumetric Fog (linear HDR)
    if (_VolFogOn > 0.5 && _HP7.x > 0.5) {
      vec3 fogLight = EvalVolumetricFog(sampleUV, rawD, metres);
      linearCol = linearCol * (1.0 - min(0.28, WorldLum(fogLight) * 0.45)) + fogLight * (_HauntKidMode > 0.5 ? 0.55 : 0.88);
    }

    // Step 9: Multi-pass separable HDR Bloom added in linear HDR before tone mapping
    if (_HdrBloomOn > 0.5) {
      vec3 bloom = texture2D(_BloomHalf, sampleUV).rgb * 0.65 + texture2D(_BloomQuarter, sampleUV).rgb * 0.85;
      linearCol += bloom * _BloomStrength;
    }

    // Chromatic aberration & bleed
    vec3 feed = _AcesLinearOn > 0.5 ? linearCol : LinearToSRGB(linearCol);
    float bleed = _HP6.x;
    vec3 col;
    if (fx > 0.5 && (_HP1.y > 0.001 || bleed > 0.001)) {
      vec2 caOff = fromCenter * (_HP1.y * 0.012) * (0.35 + dot(fromCenter, fromCenter) * 4.0);
      vec2 bleedOff = vec2(bleed * 0.0045, 0.0);
      vec3 tapL = _AcesLinearOn > 0.5 ? SampleRawLinear(sampleUV + caOff + bleedOff) : WorldTap(sampleUV + caOff + bleedOff);
      vec3 tapR = _AcesLinearOn > 0.5 ? SampleRawLinear(sampleUV - caOff - bleedOff) : WorldTap(sampleUV - caOff - bleedOff);
      col = vec3(tapL.r, feed.g, tapR.b);
      vec3 avgTap = (tapL + feed + tapR) * 0.3333333;
      float lumaC = WorldLum(col), lumaAvg = WorldLum(avgTap);
      col = vec3(lumaC) + mix(col - lumaC, avgTap - lumaAvg, clamp(bleed, 0.0, 1.0));
    } else {
      col = feed;
    }

    // Flashlight cone + safe <= 3 Hz flicker
    vec2 fl = vec2((uv.x - _HP2.x) * aspect, uv.y - _HP2.y);
    float cone = 1.0 - smoothstep(_HP2.z, max(_HP2.w, _HP2.z + 0.01), length(fl));
    cone *= cone;
    float flicker = 1.0 - _HP3.x * (0.5 + 0.5 * Hash13(vec3(floor(t * 3.0), 1.0, 2.0)));

    float depthReach = 1.0;
    float depthFog = 1.0;
    if (metres > 0.15 && metres < 22.0) {
      float d = clamp(metres, 0.2, 14.0);
      depthReach = 1.0 / (1.0 + pow(d / max(_HP7.z, 1.2), 2.1));
      depthFog = mix(0.32, 1.0, exp(-_HP7.y * max(d - 1.35, 0.0)));
    }

    float walkFloor = max(_HauntWorldFloor, _HauntKidMode > 0.5 ? 0.40 : 0.22);
    float lit = _HP5.x + _HP0.z * cone * flicker * depthReach * (1.0 - _HP5.x);
    float gain = mix(1.0, lit * depthFog, _HP0.y);
    gain *= 1.0 + 0.35 * cone * cone * _HP0.z * _HP0.y * depthReach;
    col *= max(gain * max(0.20, 1.0 - _HP6.y), walkFloor);

    // Step 12: Linear-HDR Filmic ACES Tone Mapping + survival-horror split-tone vs legacy sRGB
    if (_AcesLinearOn > 0.5) {
      float expScale = _HP3.z * (_HauntKidMode > 0.5 ? 1.80 : 1.32);
      vec3 hdr = max(col * expScale, vec3(0.0));
      vec3 mapped = AcesFilm(hdr);
      // Cool steel-blue shadows / warm tungsten highlights (gentle neutral-warm in KidMode)
      float mLum = WorldLum(mapped);
      vec3 shadowTint = _HauntKidMode > 0.5 ? vec3(0.96, 0.98, 1.02) : vec3(0.84, 0.91, 1.08);
      vec3 highTint = _HauntKidMode > 0.5 ? vec3(1.02, 1.0, 0.96) : vec3(1.08, 0.97, 0.86);
      mapped *= mix(shadowTint, highTint, smoothstep(0.12, 0.72, mLum));
      // Subtle filmic contrast S-curve
      mapped = mix(mapped, smoothstep(0.0, 1.0, mapped), _HauntKidMode > 0.5 ? 0.14 : 0.30);
      col = LinearToSRGB(mapped);
    } else {
      vec3 graded = AcesFilm(col * _HP3.z);
      col = mix(col, graded, _HP3.w);
    }

    float luma = WorldLum(col);
    col = mix(vec3(luma), col, _HP4.y);
    col *= mix(vec3(1.0), _HTint, _HP5.z);
    float vig = smoothstep(0.95, 0.25, length(fromCenter * vec2(aspect * 0.75, 1.0) * 1.15));
    col *= mix(1.0, vig, _HP1.x);

    if (fx > 0.5) {
      vec2 gp = floor(uv * _Res / max(_HP5.y, 1.0));
      float frameId = floor(t * 24.0);
      float n1 = Hash13(vec3(gp, frameId));
      float n2 = Hash13(vec3(gp + 17.0, frameId + 5.0));
      float shadow = 1.0 - smoothstep(0.0, 0.55, WorldLum(col));
      col += (n1 + n2 - 1.0) * _HP0.w * (0.30 + 0.70 * shadow) * vec3(1.0, 0.92, 0.96);

      if (_HauntKidMode < 0.5 && _HP1.z > 0.001) {
        col *= 1.0 - _HP1.z * (0.5 + 0.5 * cos(uv.y * 540.0 * 6.2831853));
      }
      col += bandMask * 0.08;

      if (_HP7.w > 0.01) {
        float edgeF = smoothstep(0.32, 0.72, length(fromCenter * vec2(aspect * 0.82, 1.0)));
        float crys = Hash12(floor(uv * _Res / 3.0) + floor(t * 2.0) * 0.01);
        float fm = clamp(edgeF * (0.65 + 0.35 * crys), 0.0, 1.0) * _HP7.w * 0.72;
        col = mix(col, vec3(0.76, 0.89, 0.98) * (0.35 + 0.65 * WorldLum(col)), fm);
      }
      if (_HauntKidMode < 0.5 && _HP4.w > 0.001) {
        col = mix(col, vec3(n1) * 0.15, _HP4.w);
      }
    }

    col = clamp(col * (1.0 - _HP4.x) + _HP4.x, 0.0, 1.0);

    // HauntWorldRestyle (modes 2..13)
    int mode = int(floor(_HauntWorldMode + 0.5));
    if (mode >= 2 && _HauntWorldMix > 0.001) {
      vec2 pixel = uv * _Res;
      vec2 px = 1.0 / max(_Res, vec2(1.0));
      float flum = WorldLum(col);
      vec3 feedSrgb = _AcesLinearOn > 0.5 ? LinearToSRGB(feed) : feed;
      float lumRatio = (flum + 0.015) / (WorldLum(feedSrgb) + 0.015);
      float lx = WorldLum(WorldTap(sampleUV + vec2(px.x, 0.0)));
      float ly = WorldLum(WorldTap(sampleUV + vec2(0.0, px.y)));
      float edge = smoothstep(0.05, 0.16, abs(lx - flum) + abs(ly - flum));
      vec3 made = EvalWorldMode(mode, col, feedSrgb, sampleUV, pixel, px, metres, lumRatio, flum, edge);
      float mixAmt = min(_HauntWorldMix, _HauntKidMode > 0.5 ? 0.60 : 1.0);
      col = mix(col, made, mixAmt);
    }

    // WorldKeepWalkable: never darker than walkFloor * feed luminance
    float hold = _HauntKidMode > 0.5 ? 1.0 : (1.0 - _HP4.w);
    vec3 safeFeed = _AcesLinearOn > 0.5 ? LinearToSRGB(clamp(feed, 0.0, 1.0)) : clamp(feed, 0.0, 1.0);
    float least = WorldLum(safeFeed) * walkFloor * hold;
    col = clamp(col, 0.0, 1.0) + max(0.0, least - WorldLum(clamp(col, 0.0, 1.0)));

    gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
  }
`

export function createHauntBodycamPass({renderer, presetsJson = null} = {}) {
  const presets = Array.isArray(presetsJson?.presets) ? presetsJson.presets : []
  const presetById = new Map(presets.map(p => [p.presetId, p]))

  const hasFloat = Boolean(
    renderer?.extensions?.get?.('EXT_color_buffer_float') ||
    renderer?.extensions?.get?.('EXT_color_buffer_half_float')
  )
  const hdrType = hasFloat ? THREE.HalfFloatType : THREE.UnsignedByteType

  const settings = {
    ...BODYCAM_DEFAULTS,
    dropout: 0,
    frost: 0,
    sputter: 0,
    chromaPulse: 0,
    roomLight: 1.0,
    presetId: null,
  }

  let hdrBloomOn = false
  let motionBlurOn = false
  let acesLinearOn = false
  let volFogOn = false
  let volFogScale = 1.0
  let isFrozen = false
  let leanMode = false
  let dynamicObjectsGetter = null
  let lastCamDir = new THREE.Vector3(0, 0, -1)

  let rt = null
  let bloomHalfA = null, bloomHalfB = null
  let bloomQtrA = null, bloomQtrB = null
  let velocityRT = null
  let rtW = 0, rtH = 0
  let timeSec = 0, styleAge = 0, fogTime = 0
  let disposed = false
  let hasPrevVP = false
  const prevViewProj = new THREE.Matrix4()
  const currViewProj = new THREE.Matrix4()
  const invViewProj = new THREE.Matrix4()
  const meshVelCache = new WeakMap()
  const lastSceneStats = {calls: 0, triangles: 0, lines: 0, points: 0, geometries: 0, textures: 0, programs: 0}

  const fsScene = new THREE.Scene()
  const fsCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
  const fsGeo = new THREE.PlaneGeometry(2, 2)

  const bloomExtractMat = new THREE.ShaderMaterial({
    uniforms: {tInput: {value: null}, uThreshold: {value: 0.72}, uKnee: {value: 0.42}},
    vertexShader: VERT, fragmentShader: BLOOM_EXTRACT_FRAG, depthTest: false, depthWrite: false,
  })
  const blurMat = new THREE.ShaderMaterial({
    uniforms: {tInput: {value: null}, uDir: {value: new THREE.Vector2(1 / 640, 0)}},
    vertexShader: VERT, fragmentShader: BLUR_FRAG, depthTest: false, depthWrite: false,
  })

  const uniforms = {
    _BlitTexture: {value: null},
    _SceneDepth: {value: null},
    _BloomHalf: {value: null},
    _BloomQuarter: {value: null},
    _VelocityTex: {value: null},
    _Res: {value: new THREE.Vector2(1280, 720)},
    _Near: {value: 0.08},
    _Far: {value: 60.0},
    _HP0: {value: new THREE.Vector4(0, 0.85, 1.0, 0.036)},
    _HP1: {value: new THREE.Vector4(0.55, 0.3, 0, 0)},
    _HP2: {value: new THREE.Vector4(0.5, 0.5, 0.12, 0.55)},
    _HP3: {value: new THREE.Vector4(0.06, 0.5, 1.15, 0.65)},
    _HP4: {value: new THREE.Vector4(0.035, 0.85, 1.0, 0.0)},
    _HP5: {value: new THREE.Vector4(0.07, 1.6, 0.25, 0.06)},
    _HP6: {value: new THREE.Vector4(0.035, 0.0, 0, 0)},
    _HP7: {value: new THREE.Vector4(1.0, 0.24, 4.2, 0.0)},
    _HTint: {value: new THREE.Vector3(0.85, 1.0, 0.9)},
    _HauntWorldMode: {value: 1.0},
    _HauntWorldMix: {value: 0.0},
    _HauntWorldFloor: {value: 0.22},
    _HauntStyleAge: {value: 0.0},
    _HauntKidMode: {value: 0.0},
    _HauntWorldLook: {value: new THREE.Vector4(8, 5, 0.65, 0.55)},
    _HauntWorldQuant: {value: new THREE.Vector4(0.85, 1)},
    _Passthrough: {value: 0.0},
    _HdrBloomOn: {value: 0.0},
    _BloomStrength: {value: 0.56},
    _MotionBlurOn: {value: 0.0},
    _MotionBlurScale: {value: 1.0},
    _AcesLinearOn: {value: 0.0},
    _VolFogOn: {value: 0.0},
    _VolFogSteps: {value: 12.0},
    _FogTime: {value: 0.0},
    _VolFogScale: {value: 1.0},
    _InvViewProj: {value: invViewProj},
    _PrevViewProj: {value: prevViewProj},
    _CamPos: {value: new THREE.Vector3()},
    _CamDir: {value: new THREE.Vector3(0, 0, -1)},
  }
  const fsMat = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: VERT,
    fragmentShader: FRAG,
    depthTest: false,
    depthWrite: false,
  })
  const fsQuad = new THREE.Mesh(fsGeo, fsMat)
  fsScene.add(fsQuad)

  function disposeTargets() {
    if (rt) { rt.depthTexture?.dispose(); rt.dispose(); rt = null }
    for (const t of [bloomHalfA, bloomHalfB, bloomQtrA, bloomQtrB, velocityRT]) t?.dispose()
    bloomHalfA = bloomHalfB = bloomQtrA = bloomQtrB = velocityRT = null
  }

  function ensureTarget(w, h) {
    if (rt && rtW === w && rtH === h) return rt
    disposeTargets()
    const depthTex = new THREE.DepthTexture(w, h)
    depthTex.type = THREE.UnsignedIntType
    rt = new THREE.WebGLRenderTarget(w, h, {
      type: hdrType,
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      depthBuffer: true,
      depthTexture: depthTex,
    })
    const hw = Math.max(2, Math.round(w * 0.5)), hh = Math.max(2, Math.round(h * 0.5))
    const qw = Math.max(2, Math.round(w * 0.25)), qh = Math.max(2, Math.round(h * 0.25))
    const mkRT = (rw, rh, depth = false) => new THREE.WebGLRenderTarget(rw, rh, {
      type: hdrType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: depth,
    })
    bloomHalfA = mkRT(hw, hh)
    bloomHalfB = mkRT(hw, hh)
    bloomQtrA = mkRT(qw, qh)
    bloomQtrB = mkRT(qw, qh)
    velocityRT = mkRT(hw, hh, true)
    rtW = w; rtH = h
    return rt
  }

  function renderQuad(mat, target) {
    fsQuad.material = mat
    renderer.setRenderTarget(target)
    renderer.clear()
    renderer.render(fsScene, fsCam)
  }

  const velScene = new THREE.Scene()
  const velMeshPool = []
  function renderVelocityPass(camera) {
    if (!motionBlurOn || isFrozen || !velocityRT || !hasPrevVP) return
    const roots = dynamicObjectsGetter ? dynamicObjectsGetter() : []
    const prevRT = renderer.getRenderTarget()
    const prevClearCol = new THREE.Color()
    renderer.getClearColor(prevClearCol)
    const prevClearAlpha = renderer.getClearAlpha()
    renderer.setRenderTarget(velocityRT)
    renderer.setClearColor(0x000000, 0)
    renderer.clear()
    if (!roots || roots.length === 0) {
      renderer.setClearColor(prevClearCol, prevClearAlpha)
      renderer.setRenderTarget(prevRT)
      return
    }
    const saved = []
    velScene.children.length = 0
    for (const root of roots) {
      if (!root || !root.visible) continue
      root.traverse(o => {
        if (!o.isMesh || !o.visible || !o.geometry) return
        let entry = meshVelCache.get(o)
        if (!entry) {
          entry = {
            prevWorld: o.matrixWorld.clone(),
            mat: new THREE.ShaderMaterial({
              uniforms: {
                uPrevModel: {value: o.matrixWorld.clone()},
                uPrevViewProj: {value: prevViewProj},
              },
              vertexShader: o.isSkinnedMesh ? VEL_VERT_SKINNED : VEL_VERT_RIGID,
              fragmentShader: VEL_FRAG,
            }),
          }
          meshVelCache.set(o, entry)
        }
        entry.mat.uniforms.uPrevModel.value.copy(entry.prevWorld)
        entry.mat.uniforms.uPrevViewProj.value.copy(prevViewProj)
        saved.push({o, parent: o.parent, mat: o.material, entry})
      })
    }
    // Render dynamic object velocities directly via temporary layer override
    const prevMask = camera.layers.mask
    for (const s of saved) {
      s.prevLayerMask = s.o.layers.mask
      s.o.layers.set(2)
      s.o.material = s.mat === s.entry.mat ? s.mat : s.entry.mat
    }
    camera.layers.set(2)
    // Find the main scene from the first saved root
    const mainScene = saved[0]?.o?.parent ? (() => { let p = saved[0].o; while (p.parent) p = p.parent; return p })() : null
    if (mainScene && mainScene.isScene) renderer.render(mainScene, camera)
    camera.layers.mask = prevMask
    for (const s of saved) {
      s.o.layers.mask = s.prevLayerMask
      s.o.material = s.mat
      s.entry.prevWorld.copy(s.o.matrixWorld)
    }
    renderer.setClearColor(prevClearCol, prevClearAlpha)
    renderer.setRenderTarget(prevRT)
  }

  function renderBloomPasses(sourceTex) {
    if (!hdrBloomOn || !bloomHalfA || !bloomHalfB || !bloomQtrA || !bloomQtrB) return
    bloomExtractMat.uniforms.tInput.value = sourceTex
    bloomExtractMat.uniforms.uThreshold.value = settings.kidMode ? 1.25 : 1.15
    bloomExtractMat.uniforms.uKnee.value = 0.38
    renderQuad(bloomExtractMat, bloomHalfA)

    const hw = bloomHalfA.width, hh = bloomHalfA.height
    blurMat.uniforms.tInput.value = bloomHalfA.texture
    blurMat.uniforms.uDir.value.set(1.5 / hw, 0)
    renderQuad(blurMat, bloomHalfB)
    blurMat.uniforms.tInput.value = bloomHalfB.texture
    blurMat.uniforms.uDir.value.set(0, 1.5 / hh)
    renderQuad(blurMat, bloomHalfA)

    const qw = bloomQtrA.width, qh = bloomQtrA.height
    blurMat.uniforms.tInput.value = bloomHalfA.texture
    blurMat.uniforms.uDir.value.set(2.2 / qw, 0)
    renderQuad(blurMat, bloomQtrB)
    blurMat.uniforms.tInput.value = bloomQtrB.texture
    blurMat.uniforms.uDir.value.set(0, 2.2 / qh)
    renderQuad(blurMat, bloomQtrA)
  }

  function setPreset(presetId) {
    if (!presetId || presetId === 'default') { settings.presetId = null; return true }
    const p = presetById.get(presetId)
    if (!p) return false
    if (settings.kidMode && !p.kidSafe) return false
    settings.presetId = presetId
    return true
  }

  function setKidMode(on) {
    settings.kidMode = Boolean(on)
    if (settings.kidMode) {
      settings.dropout = 0
      const cur = settings.presetId ? presetById.get(settings.presetId) : null
      if (cur && !cur.kidSafe) settings.presetId = 'kid_storybook_knitted'
    }
  }

  function getActivePreset() {
    return settings.presetId ? presetById.get(settings.presetId) || null : null
  }

  function syncUniforms(camera) {
    const preset = getActivePreset()
    const eff = computeEffectiveBodycamParams(settings, preset)
    uniforms._Res.value.set(Math.max(1, rtW), Math.max(1, rtH))
    uniforms._Near.value = camera?.near || 0.08
    uniforms._Far.value = camera?.far || 60.0
    uniforms._HP0.value.set(timeSec, eff.darkness, settings.flashlightIntensity, eff.grain)
    uniforms._HP1.value.set(
      settings.vignetteStrength,
      Math.min(1, settings.chromaBaseline + settings.chromaPulse),
      eff.scanline,
      settings.macroblockStrength
    )
    uniforms._HP2.value.set(0.5, 0.5, settings.flashlightInnerRadius, settings.flashlightOuterRadius)
    uniforms._HP3.value.set(
      Math.min(1, settings.flashlightFlicker + settings.sputter),
      eff.trackingBand,
      settings.exposure,
      settings.acesMix
    )
    uniforms._HP4.value.set(
      settings.blackLift,
      settings.saturation,
      settings.grainAndDistortionEnabled ? 1.0 : 0.0,
      eff.dropout
    )
    uniforms._HP5.value.set(settings.ambientFloor, settings.grainSize, eff.tintStrength, settings.barrelDistortionStrength)
    uniforms._HP6.value.set(settings.chromaBleedStrength, Math.max(0, 1.0 - settings.roomLight), 0, 0)
    uniforms._HP7.value.set(rt?.depthTexture ? 1.0 : 0.0, settings.depthFogDensity, settings.flashlightRangeMeters, settings.frost)
    uniforms._HTint.value.set(eff.tint[0], eff.tint[1], eff.tint[2])
    uniforms._HauntWorldMode.value = eff.worldMode
    uniforms._HauntWorldMix.value = eff.worldMix
    uniforms._HauntWorldFloor.value = eff.walkFloor
    uniforms._HauntStyleAge.value = styleAge
    uniforms._HauntKidMode.value = eff.kidMode ? 1.0 : 0.0
    uniforms._HauntWorldLook.value.set(eff.cell, eff.steps, eff.inkOn, eff.tooth)
    uniforms._HauntWorldQuant.value.set(eff.dither, eff.pixelSize)
    uniforms._HdrBloomOn.value = hdrBloomOn ? 1.0 : 0.0
    uniforms._BloomStrength.value = eff.kidMode ? 0.22 : 0.30
    uniforms._MotionBlurOn.value = motionBlurOn && hasPrevVP && !isFrozen ? 1.0 : 0.0
    uniforms._MotionBlurScale.value = isFrozen ? 0.0 : 1.0
    uniforms._AcesLinearOn.value = acesLinearOn ? 1.0 : 0.0
    uniforms._VolFogOn.value = volFogOn ? 1.0 : 0.0
    uniforms._VolFogSteps.value = leanMode ? 8.0 : 12.0
    uniforms._FogTime.value = fogTime
    uniforms._VolFogScale.value = volFogScale
    if (camera) {
      uniforms._CamPos.value.copy(camera.position)
      camera.getWorldDirection(lastCamDir)
      uniforms._CamDir.value.copy(lastCamDir)
    }
  }

  function tick(dtSec, {frozen = false} = {}) {
    isFrozen = Boolean(frozen)
    if (isFrozen) return
    const dt = Math.max(0, Math.min(0.1, Number.isFinite(dtSec) ? dtSec : 0))
    timeSec = (timeSec + dt) % 3600
    styleAge = (styleAge + dt) % 3600
    fogTime = (fogTime + dt) % 3600
    if (settings.chromaPulse > 0) settings.chromaPulse = Math.max(0, settings.chromaPulse - 2.5 * dt)
    if (settings.dropout > 0) settings.dropout = Math.max(0, settings.dropout - 4.0 * dt)
    if (settings.frost > 0) settings.frost = Math.max(0, settings.frost - 0.22 * dt)
    if (settings.sputter > 0) settings.sputter = Math.max(0, settings.sputter - 0.8 * dt)
  }

  function render(scene, camera) {
    if (disposed || !renderer) return
    const prevTarget = renderer.getRenderTarget()
    const prevAutoClear = renderer.autoClear
    const size = renderer.getDrawingBufferSize(new THREE.Vector2())
    const w = Math.max(2, Math.round(size.x))
    const h = Math.max(2, Math.round(size.y))
    const target = ensureTarget(w, h)

    camera.updateMatrixWorld()
    currViewProj.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
    invViewProj.copy(currViewProj).invert()

    // Main 3D HDR scene pass
    renderer.autoClear = true
    renderer.setRenderTarget(target)
    renderer.clear()
    renderer.render(scene, camera)
    lastSceneStats.calls = renderer.info.render.calls
    lastSceneStats.triangles = renderer.info.render.triangles
    lastSceneStats.lines = renderer.info.render.lines
    lastSceneStats.points = renderer.info.render.points
    lastSceneStats.geometries = renderer.info.memory.geometries
    lastSceneStats.textures = renderer.info.memory.textures
    lastSceneStats.programs = renderer.info.programs ? renderer.info.programs.length : 0

    // Optional Step 11 velocity & Step 9 bloom passes
    if (motionBlurOn && !isFrozen && hasPrevVP) renderVelocityPass(camera)
    if (hdrBloomOn) renderBloomPasses(target.texture)

    uniforms._BlitTexture.value = target.texture
    uniforms._SceneDepth.value = target.depthTexture
    uniforms._BloomHalf.value = bloomHalfA?.texture || target.texture
    uniforms._BloomQuarter.value = bloomQtrA?.texture || target.texture
    uniforms._VelocityTex.value = velocityRT?.texture || target.texture
    uniforms._Passthrough.value = settings.bodycamEnabled ? 0.0 : 1.0
    syncUniforms(camera)

    renderQuad(fsMat, null)
    renderer.setRenderTarget(prevTarget)
    renderer.autoClear = prevAutoClear

    if (!isFrozen) {
      prevViewProj.copy(currViewProj)
      hasPrevVP = true
    }
  }

  return {
    settings,
    presets,
    getActivePreset,
    getPresetId: () => settings.presetId || 'default',
    setPreset,
    setKidMode,
    setGrainEnabled: on => { settings.grainAndDistortionEnabled = Boolean(on) },
    setHdrBloomEnabled: on => { hdrBloomOn = Boolean(on) },
    setMotionBlurEnabled: on => { motionBlurOn = Boolean(on); if (!on) hasPrevVP = false },
    setAcesLinearEnabled: on => { acesLinearOn = Boolean(on) },
    setVolumetricFogEnabled: on => { volFogOn = Boolean(on) },
    setFogDensityScale: s => { volFogScale = Math.max(0.4, Math.min(2.2, Number(s) || 1.0)) },
    setLeanMode: on => { leanMode = Boolean(on) },
    setDynamicObjectsGetter: fn => { dynamicObjectsGetter = fn },
    pulseChroma: amt => { settings.chromaPulse = Math.min(1, Math.max(settings.chromaPulse, amt)) },
    pulseDropout: amt => { if (!settings.kidMode) settings.dropout = Math.min(1, Math.max(settings.dropout, amt)) },
    pulseFrost: amt => { settings.frost = Math.min(1, Math.max(settings.frost, amt)) },
    pulseSputter: amt => { settings.sputter = Math.min(0.6, Math.max(settings.sputter, amt)) },
    getEffectiveParams: () => computeEffectiveBodycamParams(settings, getActivePreset()),
    getLastSceneStats: () => ({...lastSceneStats}),
    tick,
    render,
    dispose() {
      disposed = true
      disposeTargets()
      fsGeo.dispose()
      fsMat.dispose()
      bloomExtractMat.dispose()
      blurMat.dispose()
    },
  }
}
