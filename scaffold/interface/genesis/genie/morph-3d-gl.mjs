// Shared zero-dependency WebGL2 3D SDF Raymarching & PBR Renderer for Trollie Morph Cursors & Paired Sandbox Crosshairs.
// Uses a single lazily-created offscreen WebGL2 canvas (zero context exhaustion) to render true 3D volumetric materials:
//   0: magnetic_ferrofluid  — glossy obsidian liquid metal with chrome studio reflections, 3D ferro-spikes & 6-node stretch/drag
//   1: stepped_clay         — 12fps stop-motion terracotta clay with 3D thumbprint bump-mapping, squash/stretch & stamped click
//   2: chroma_key_gel       — translucent lime-cyan subsurface-refractive jelly with 6-node elastic stretch/drag & bouncy splat
//   3: living_paint_dab     — thick impasto crimson/ochre oil paint with 3D bristle-ridge normal relief & viscous smear drag
//   4: braided_cord         — 3D dual-helix braided yarn rope along Verlet drag chain + 3D braided torus knot
//   5: snapping_block_swarm — 3D chamfered matte voxel blocks (generic Troll OS matte palette, soft ambient occlusion)
//   6: bleeding_ink_wash    — 3D angled bamboo sumi-e brush + glossy wet 3D ink-stretch ribbon & feathered bloom

const VERT_SRC = `#version 300 es
precision highp float;
const vec2 POS[3] = vec2[3](vec2(-1.0, -1.0), vec2(3.0, -1.0), vec2(-1.0, 3.0));
out vec2 vUv;
void main() {
  vec2 p = POS[gl_VertexID];
  vUv = p * 0.5 + 0.5;
  gl_Position = vec4(p, 0.0, 1.0);
}
`

const FRAG_SRC = `#version 300 es
precision highp float;

in vec2 vUv;
out vec4 fragColor;

uniform int uMode;          // 0 = cursor, 1 = crosshair
uniform int uStyle;         // 0=ferro, 1=clay, 2=gel, 3=paint, 4=cord, 5=blocks, 6=ink
uniform float uTime;
uniform float uBurst;       // cursor click burst OR crosshair hit blend (0..1)
uniform float uExpand;      // crosshair gentle shoot expansion OR cursor shake/speed (0..1.5)
uniform float uLock;        // crosshair target lock blend (0..1)
uniform float uSpeed;       // normalized cursor velocity (0..1.5)
uniform float uCalm;        // 1.0 if reduced motion
uniform vec2 uNodes[6];     // 6 spring-lagged local 2D stretch/drag nodes in [-1, 1] space (uNodes[0] = head)

const float PI = 3.14159265;
const float TAU = 6.28318530;

float smin(float a, float b, float k) {
  float h = max(k - abs(a - b), 0.0) / max(k, 1e-4);
  return min(a, b) - h * h * k * 0.25;
}

float sdSphere(vec3 p, float r) { return length(p) - r; }

float sdCapsule(vec3 p, vec3 a, vec3 b, float r) {
  vec3 pa = p - a, ba = b - a;
  float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-5), 0.0, 1.0);
  return length(pa - ba * h) - r;
}

float sdTaperCapsule(vec3 p, vec3 a, vec3 b, float r1, float r2) {
  vec3 pa = p - a, ba = b - a;
  float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-5), 0.0, 1.0);
  return length(pa - ba * h) - mix(r1, r2, h);
}

float sdRoundBox(vec3 p, vec3 b, float r) {
  vec3 q = abs(p) - b;
  return length(max(q, 0.0)) + min(max(q.x, max(q.y, q.z)), 0.0) - r;
}

float sdTorus(vec3 p, vec2 t) {
  vec2 q = vec2(length(p.xy) - t.x, p.z);
  return length(q) - t.y;
}

float sdCone(vec3 p, vec3 a, vec3 b, float ra, float rb) {
  return sdTaperCapsule(p, a, b, ra, rb);
}

mat2 rot2(float a) {
  float c = cos(a), s = sin(a);
  return mat2(c, -s, s, c);
}

float hash1(float n) { return fract(sin(n * 127.1 + 311.7) * 43758.5453); }

// Returns vec2(signedDistance, materialTag)
vec2 mapCursor(vec3 p) {
  float t = uCalm > 0.5 ? 0.0 : uTime;
  float burst = uCalm > 0.5 ? 0.0 : uBurst;
  vec3 n0 = vec3(uNodes[0], 0.0);
  vec3 n1 = vec3(uNodes[1], -0.02);
  vec3 n2 = vec3(uNodes[2], -0.04);
  vec3 n3 = vec3(uNodes[3], -0.06);
  vec3 n4 = vec3(uNodes[4], -0.08);
  vec3 n5 = vec3(uNodes[5], -0.10);

  // ---------------- 0: MAGNETIC FERROFLUID (3D Liquid Chrome-Black Metaballs + Spikes)
  if (uStyle == 0) {
    float disp = uCalm > 0.5 ? 0.0 : clamp(uExpand, 0.0, 1.0) * (1.0 - burst);
    if (burst > 0.05) {
      // Click: razor-sharp 3D ferrofluid needle striking hotspot + radial crown spikes
      vec3 tip = n0;
      vec3 base = n0 + vec3(0.0, -0.44 - burst * 0.16, -0.08);
      float d = sdTaperCapsule(p, tip, base, 0.025, 0.17 + burst * 0.05);
      // 8 radial liquid crown spikes around impact point
      for (int i = 0; i < 8; i++) {
        float a = float(i) * TAU / 8.0 + t * 1.5;
        vec3 spEnd = tip + vec3(cos(a) * (0.20 + burst * 0.22), sin(a) * (0.14 + burst * 0.15) - 0.05, 0.06);
        d = smin(d, sdTaperCapsule(p, tip + vec3(0.0, -0.04, 0.0), spEnd, 0.045, 0.008), 0.04);
      }
      return vec2(d, 0.0);
    }
    // 6-node viscous ferrofluid stretch & drag metaball chain!
    float d = sdSphere(p - n0, 0.175);
    d = smin(d, sdTaperCapsule(p, n0, n1, 0.145, 0.115), 0.11);
    d = smin(d, sdTaperCapsule(p, n1, n2, 0.112, 0.085), 0.10);
    d = smin(d, sdTaperCapsule(p, n2, n3, 0.082, 0.062), 0.09);
    d = smin(d, sdTaperCapsule(p, n3, n4, 0.058, 0.040), 0.07);
    d = smin(d, sdSphere(p - n5, 0.036), 0.05);
    // Pointed magnetic ferro-tip anchored at hotspot
    d = smin(d, sdTaperCapsule(p, n0 + vec3(0.0, 0.02, 0.02), n0 + vec3(-0.08, 0.16, 0.05), 0.08, 0.015), 0.05);
    // Real 3D ferro-spike ridges oscillating on surface
    vec3 q = p - n0;
    float spikes = sin(q.x * 26.0 + t * 4.5) * sin(q.y * 26.0 - t * 3.8) * cos(q.z * 22.0);
    d -= max(0.0, spikes) * (0.036 + disp * 0.04);
    // Shake dispersion: satellite glossy chrome-black droplets orbit outward
    if (disp > 0.18) {
      for (int i = 0; i < 6; i++) {
        float a = float(i) * TAU / 6.0 + t * (2.6 + float(i) * 0.3);
        float rad = 0.22 + disp * (0.20 + hash1(float(i) * 3.7) * 0.18);
        vec3 dp = n0 + vec3(cos(a) * rad, sin(a) * rad, sin(a * 2.0 + t) * 0.12);
        d = smin(d, sdSphere(p - dp, 0.048 + hash1(float(i) * 9.1) * 0.03), 0.04);
      }
    }
    return vec2(d, 0.0);
  }

  // ---------------- 1: STEPPED CLAY (3D 12fps Stop-Motion Sculpted Clay + Stretch/Drag)
  if (uStyle == 1) {
    float qT = uCalm > 0.5 ? 0.0 : floor(t * 12.0) / 12.0;
    vec3 center = n0 + vec3(0.08, -0.08, 0.0);
    if (burst > 0.06) {
      // Click: 3D squashed stamped clay puck with concave thumbprint dent (Lipschitz-safe!)
      vec3 q = p - center;
      float sq = max(0.45, 1.0 - burst * 0.52);
      q.z /= sq;
      float disc = (sdSphere(q, 0.28 + burst * 0.09)) * sq;
      float dent = sdSphere(p - (center + vec3(0.0, 0.0, 0.24)), 0.14);
      float d = max(disc, -dent);
      d += sin(length(p.xy - center.xy) * 52.0) * 0.004;
      return vec2(d, 1.0);
    }
    // 12fps stepped organic clay body stretching & dragging along 6-node smear chain!
    vec3 q = p - center;
    float wob = sin(q.x * 14.0 + qT * 7.0) * cos(q.y * 13.0 - qT * 5.0) * 0.016;
    float d = sdSphere(q, 0.21) + wob;
    // Soft clay smear drag tail behind moving ball
    d = smin(d, sdTaperCapsule(p, center, n1 + vec3(0.08, -0.08, -0.03), 0.17, 0.12), 0.10);
    d = smin(d, sdTaperCapsule(p, n1 + vec3(0.08, -0.08, -0.03), n2 + vec3(0.08, -0.08, -0.05), 0.11, 0.075), 0.08);
    d = smin(d, sdSphere(p - (n3 + vec3(0.08, -0.08, -0.07)), 0.062), 0.05);
    d = smin(d, sdSphere(p - (n4 + vec3(0.08, -0.08, -0.08)), 0.042), 0.03);
    // Procedural 3D thumbprint ridge texture pressed into the clay
    float thumb = sin(length(q.xy - vec2(0.02, -0.02)) * 58.0 + atan(q.y, q.x) * 2.0) * 0.006;
    d += thumb;
    // Crisp clay bead tip right at hotspot
    d = min(d, sdSphere(p - n0, 0.045));
    return vec2(d, 1.0);
  }

  // ---------------- 2: CHROMA KEY GEL (3D Translucent Refractive Jelly + Elastic Stretch & Drag!)
  if (uStyle == 2) {
    vec3 head = n0 + vec3(0.05, -0.05, 0.0);
    if (burst > 0.06) {
      // Click: 3D bouncy gelatinous star splat with satellite droplets (Lipschitz-safe!)
      vec3 q = p - head;
      float sq = max(0.48, 1.0 - burst * 0.48);
      q.z /= sq;
      float ang = atan(q.y, q.x);
      float splatR = 0.24 + burst * 0.08 + 0.075 * sin(ang * 7.0 + t * 4.0);
      float d = (length(q) - splatR) * sq;
      for (int i = 0; i < 6; i++) {
        float a = float(i) * TAU / 6.0 + 0.4;
        float dr = 0.30 + burst * 0.16;
        d = smin(d, sdSphere(p - (head + vec3(cos(a) * dr, sin(a) * dr, 0.02)), 0.055), 0.05);
      }
      return vec2(d, 2.0);
    }
    // 6-node elastic 3D jelly spine: stretches into glowing viscous necks & drags smoothly behind motion!
    float pulse = sin(t * 5.0) * 0.012;
    float d = sdSphere(p - head, 0.19 + pulse);
    d = smin(d, sdTaperCapsule(p, head, n1 + vec3(0.05, -0.05, -0.01), 0.16, 0.125), 0.13);
    d = smin(d, sdTaperCapsule(p, n1 + vec3(0.05, -0.05, -0.01), n2 + vec3(0.05, -0.05, -0.03), 0.12, 0.092), 0.12);
    d = smin(d, sdTaperCapsule(p, n2 + vec3(0.05, -0.05, -0.03), n3 + vec3(0.05, -0.05, -0.05), 0.088, 0.068), 0.10);
    d = smin(d, sdTaperCapsule(p, n3 + vec3(0.05, -0.05, -0.05), n4 + vec3(0.05, -0.05, -0.07), 0.065, 0.052), 0.08);
    // Trailing bulbous elastic tail droplet (classic jelly dumbbell stretch!)
    d = smin(d, sdSphere(p - (n5 + vec3(0.05, -0.05, -0.08)), 0.075), 0.08);
    // Hotspot tip droplet
    d = smin(d, sdSphere(p - n0, 0.052), 0.04);
    return vec2(d, 2.0);
  }

  // ---------------- 3: LIVING PAINT DAB (3D Impasto Oil Paint + Viscous Smear Drag & Bristle Relief)
  if (uStyle == 3) {
    vec3 head = n0 + vec3(0.07, -0.07, 0.0);
    if (burst > 0.06) {
      // Click: heavy paint slap squeezing thick 3D ridges radially outward (Lipschitz-safe!)
      vec3 q = p - head;
      float sq = max(0.48, 1.0 - burst * 0.46);
      q.z /= sq;
      float ang = atan(q.y, q.x);
      float r = 0.26 + burst * 0.10 + 0.05 * sin(ang * 5.0) + 0.028 * cos(ang * 11.0);
      float d = (length(q) - r) * sq;
      d -= abs(sin(ang * 8.0 + length(q.xy) * 14.0)) * 0.018;
      return vec2(d, 3.0);
    }
    // Thick 3D viscous impasto paint smear dragging along the 6-node path!
    vec3 q = p - head;
    float d = sdSphere(vec3(q.x * 0.85, q.y * 1.1, q.z * 1.35), 0.19);
    d = smin(d, sdTaperCapsule(p, head, n1 + vec3(0.07, -0.07, -0.02), 0.155, 0.125), 0.10);
    d = smin(d, sdTaperCapsule(p, n1 + vec3(0.07, -0.07, -0.02), n2 + vec3(0.07, -0.07, -0.04), 0.12, 0.095), 0.09);
    d = smin(d, sdTaperCapsule(p, n2 + vec3(0.07, -0.07, -0.04), n3 + vec3(0.07, -0.07, -0.06), 0.09, 0.068), 0.08);
    d = smin(d, sdTaperCapsule(p, n3 + vec3(0.07, -0.07, -0.06), n4 + vec3(0.07, -0.07, -0.07), 0.065, 0.042), 0.06);
    // Procedural 3D bristle striations & palette-knife ridge relief
    float bristle = sin((p.x + p.y) * 34.0 + sin(p.y * 18.0)) * 0.015;
    d -= bristle;
    d = smin(d, sdSphere(p - n0, 0.048), 0.03);
    return vec2(d, 3.0);
  }

  // ---------------- 4: BRAIDED CORD (3D Helical Twisted Yarn Tube + Verlet Drag + 3D Knot)
  if (uStyle == 4) {
    float cinch = 1.0 - burst * 0.28;
    // 3D knotted torus head anchored at hotspot
    vec3 qk = p - n0;
    qk.xz *= rot2(0.45);
    float d = sdTorus(qk, vec2(0.11 * cinch, 0.045));
    // Cross-wrapped central knot strand
    d = smin(d, sdCapsule(qk, vec3(-0.10 * cinch, -0.08 * cinch, 0.03), vec3(0.10 * cinch, 0.08 * cinch, 0.03), 0.042), 0.02);
    // Continuous 3D Verlet braided rope dragging behind cursor
    vec3 a = n0, b = n1, c = n2, e = n3, f = n4, g = n5;
    float r = 0.056;
    float rope = sdCapsule(p, a, b, r);
    rope = smin(rope, sdCapsule(p, b, c, r * 0.96), 0.03);
    rope = smin(rope, sdCapsule(p, c, e, r * 0.92), 0.03);
    rope = smin(rope, sdCapsule(p, e, f, r * 0.88), 0.03);
    rope = smin(rope, sdCapsule(p, f, g, r * 0.82), 0.03);
    // Dual-helix 3D braided weave groove relief
    float twist = sin((p.x * 26.0 + p.y * 26.0) + p.z * 20.0) * sin((p.x * 26.0 - p.y * 26.0) - p.z * 20.0);
    rope += twist * 0.013;
    d = smin(d, rope, 0.025);
    return vec2(d, 4.0);
  }

  // ---------------- 5: SNAPPING BLOCK SWARM (3D Chamfered Matte Voxel Cursor — Generic Troll OS Palette)
  if (uStyle == 5) {
    float rattle = (uCalm > 0.5 ? 0.0 : clamp(uSpeed * 0.7 + uExpand * 0.4, 0.0, 1.0)) * (1.0 - burst);
    float pull = 1.0 - burst * 0.24;
    // 6 interlocking chamfered matte voxel cubes arranged as an isometric 3D arrow pointer
    vec3 offsets[6] = vec3[6](
      vec3(0.00,  0.00,  0.08),
      vec3(0.02, -0.17,  0.04),
      vec3(0.16, -0.13,  0.02),
      vec3(0.04, -0.34,  0.00),
      vec3(0.30, -0.24, -0.02),
      vec3(0.18, -0.30, -0.04)
    );
    float bestD = 1e5;
    float bestTag = 50.0;
    for (int i = 0; i < 6; i++) {
      vec3 o = offsets[i] * pull;
      vec3 jit = rattle > 0.01
        ? vec3(sin(t * 20.0 + float(i) * 2.1), cos(t * 18.0 + float(i) * 3.3), sin(t * 15.0 + float(i))) * rattle * 0.085
        : vec3(0.0);
      // Slight trailing drag on back blocks when moving fast
      vec3 lag = mix(n0, n2, float(i) / 5.0) - n0;
      vec3 q = p - (n0 + o + jit + lag * 0.45);
      q.xz *= rot2(0.58 + rattle * 0.22 * sin(t * 14.0 + float(i)));
      q.yz *= rot2(0.42);
      float bd = sdRoundBox(q, vec3(0.068), 0.016);
      if (bd < bestD) { bestD = bd; bestTag = 50.0 + float(i); }
    }
    return vec2(bestD, bestTag);
  }

  // ---------------- 6: BLEEDING INK WASH (3D Sumi-e Brush + Stretching Wet 3D Ink Ribbon)
  {
    // Wet 3D ink ribbon stretching & dragging along the 6-node cursor path!
    float ink = sdTaperCapsule(p, n0, n1, 0.065 + burst * 0.14, 0.055);
    ink = smin(ink, sdTaperCapsule(p, n1, n2, 0.055, 0.045), 0.05);
    ink = smin(ink, sdTaperCapsule(p, n2, n3, 0.045, 0.032), 0.05);
    ink = smin(ink, sdTaperCapsule(p, n3, n4, 0.032, 0.020), 0.04);
    if (burst > 0.05) {
      // Feathered wet ink bloom puddle at click point (Lipschitz-safe!)
      vec3 q = p - n0;
      q.z *= 1.8;
      float ang = atan(q.y, q.x);
      float splash = (length(q) - (0.18 + burst * 0.16 + 0.045 * sin(ang * 5.0) + 0.025 * cos(ang * 9.0))) * 0.52;
      ink = smin(ink, splash, 0.06);
    }
    // 3D angled calligraphic sumi-e brush anchored so bristle tip touches n0!
    vec3 dir = normalize(vec3(-0.55, 0.72, 0.42));
    vec3 bristleBase = n0 + dir * 0.24;
    vec3 ferruleEnd = n0 + dir * 0.36;
    vec3 handleEnd = n0 + dir * 0.68;
    float bristles = sdTaperCapsule(p, n0, bristleBase, 0.014, 0.062);
    float ferrule = sdCapsule(p, bristleBase, ferruleEnd, 0.054);
    float handle = sdTaperCapsule(p, ferruleEnd, handleEnd, 0.052, 0.042);

    float bestD = ink;
    float tag = 60.0; // wet indigo-black ink
    if (bristles < bestD) { bestD = bristles; tag = 61.0; }
    if (ferrule < bestD) { bestD = ferrule; tag = 62.0; }
    if (handle < bestD) { bestD = handle; tag = 63.0; }
    return vec2(bestD, tag);
  }
}

// ---------------------------------------------------------------- 3D Paired Sandbox Crosshairs SDF
vec2 mapCrosshair(vec3 p) {
  float t = uCalm > 0.5 ? 0.0 : uTime;
  float alt = uBurst;          // hit confirm alternate form (0..1)
  float expAmt = uExpand;      // gentle outward expansion on shoot
  float r = 0.36 - uLock * 0.07 + expAmt * 0.24;

  // ---------------- 0: MAGNETIC FERROFLUID 3D Crosshair
  if (uStyle == 0) {
    if (alt > 0.14) {
      // Alternate Hit Form: 4 razor-sharp 3D piercing ferro-needles pinching center in X!
      vec3 q = p;
      q.xy *= rot2(PI * 0.25);
      float inner = max(0.06, 0.18 * (1.0 - alt));
      float outer = 0.56 + alt * 0.12;
      float d = 1e5;
      for (int i = 0; i < 4; i++) {
        vec3 qi = q;
        qi.xy *= rot2(float(i) * PI * 0.5);
        d = smin(d, sdTaperCapsule(qi, vec3(0.0, inner, 0.04), vec3(0.0, outer, -0.02), 0.015, 0.055), 0.025);
      }
      d = min(d, sdSphere(p, 0.055));
      return vec2(d, 100.0); // hit-highlighted ferro
    }
    // Idle / Shoot: glossy 3D ferrofluid torus ring with 4 sharp cardinal spikes
    float d = sdTorus(p, vec2(r, 0.055 - expAmt * 0.012));
    for (int i = 0; i < 4; i++) {
      float a = float(i) * PI * 0.5;
      vec3 spA = vec3(cos(a) * r, sin(a) * r, 0.0);
      vec3 spB = vec3(cos(a) * (r + 0.20 + expAmt * 0.10), sin(a) * (r + 0.20 + expAmt * 0.10), 0.03);
      d = smin(d, sdTaperCapsule(p, spA, spB, 0.058, 0.012), 0.045);
    }
    // Disperse floating 3D glossy ferro-droplets on shoot!
    if (expAmt > 0.10) {
      for (int i = 0; i < 4; i++) {
        float a = float(i) * PI * 0.5 + PI * 0.25 + t * 1.4;
        float dr = r + 0.14 + expAmt * 0.18;
        d = smin(d, sdSphere(p - vec3(cos(a) * dr, sin(a) * dr, 0.02), 0.042), 0.03);
      }
    }
    d = min(d, sdSphere(p, 0.042));
    return vec2(d, 0.0);
  }

  // ---------------- 1: STEPPED CLAY 3D Crosshair (12fps)
  if (uStyle == 1) {
    float qT = uCalm > 0.5 ? 0.0 : floor(t * 12.0) / 12.0;
    if (alt > 0.14) {
      // Alternate Hit Form: 3D squashed stamped clay X-cross + concave center seal (Lipschitz-safe!)
      vec3 q = p;
      q.xy *= rot2(PI * 0.25);
      q.z /= 0.62;
      float arm = 0.44 + alt * 0.08;
      float d = smin(sdCapsule(q, vec3(-arm, 0.0, 0.0), vec3(arm, 0.0, 0.0), 0.10),
                     sdCapsule(q, vec3(0.0, -arm, 0.0), vec3(0.0, arm, 0.0), 0.10), 0.06) * 0.62;
      float dent = sdSphere(p - vec3(0.0, 0.0, 0.18), 0.11);
      d = max(d, -dent);
      d += sin(length(p.xy) * 48.0) * 0.004;
      return vec2(d, 101.0);
    }
    // Idle / Shoot: 4 hand-pinched 3D terracotta clay wedges around center clay bead
    float d = sdSphere(p, 0.065);
    for (int i = 0; i < 4; i++) {
      float a = float(i) * PI * 0.5 + PI * 0.25;
      float j = uCalm > 0.5 ? 0.0 : (hash1(qT * 11.0 + float(i) * 3.7) - 0.5) * 0.03;
      vec3 c1 = vec3(cos(a - 0.34 + j) * r, sin(a - 0.34 + j) * r, 0.0);
      vec3 c2 = vec3(cos(a + 0.34 + j) * r, sin(a + 0.34 + j) * r, 0.0);
      d = min(d, sdCapsule(p, c1, c2, 0.072));
    }
    d += sin(p.x * 42.0) * cos(p.y * 42.0) * 0.006;
    return vec2(d, 1.0);
  }

  // ---------------- 2: CHROMA KEY GEL 3D Crosshair (Translucent Jelly Ring + Nubs)
  if (uStyle == 2) {
    if (alt > 0.14) {
      // Alternate Hit Form: centripetal 3D hot-magenta refractive jelly splat + bouncy droplets (Lipschitz-safe!)
      vec3 q = p;
      q.z /= 0.62;
      float ang = atan(q.y, q.x);
      float sr = 0.30 + alt * 0.09 + 0.11 * sin(ang * 8.0);
      float d = (length(q) - sr) * 0.62;
      for (int i = 0; i < 6; i++) {
        float a = float(i) * TAU / 6.0 + t * 2.0;
        float dr = 0.48 + alt * 0.14;
        d = smin(d, sdSphere(p - vec3(cos(a) * dr, sin(a) * dr, 0.02), 0.055), 0.045);
      }
      return vec2(d, 102.0);
    }
    // Idle / Shoot: luminous translucent 3D jelly torus + 4 floating jelly pointer nubs
    float d = sdTorus(p, vec2(r, 0.068));
    for (int i = 0; i < 4; i++) {
      float a = float(i) * PI * 0.5;
      float nr = r + 0.16 + expAmt * 0.12;
      d = smin(d, sdSphere(p - vec3(cos(a) * nr, sin(a) * nr, 0.02), 0.062), 0.05);
    }
    d = min(d, sdSphere(p, 0.052));
    return vec2(d, 2.0);
  }

  // ---------------- 3: LIVING PAINT DAB 3D Crosshair (Sculpted Impasto Oil Ring / Starburst)
  if (uStyle == 3) {
    if (alt > 0.14) {
      // Alternate Hit Form: 3D palette-knife radial impasto starburst
      float d = sdSphere(p, 0.09);
      for (int i = 0; i < 8; i++) {
        float a = float(i) * TAU / 8.0 + 0.2;
        float len = 0.42 + alt * 0.18 + mod(float(i), 2.0) * 0.08;
        d = smin(d, sdTaperCapsule(p, vec3(cos(a) * 0.08, sin(a) * 0.08, 0.03),
                                      vec3(cos(a) * len, sin(a) * len, -0.02), 0.065, 0.022), 0.04);
      }
      d -= sin(atan(p.y, p.x) * 16.0) * 0.012;
      return vec2(d, 103.0);
    }
    // Idle / Shoot: 4 sculpted multicolored 3D impasto oil arcs forming a thick painterly ring
    float d = sdSphere(p, 0.06);
    for (int i = 0; i < 4; i++) {
      float a = float(i) * PI * 0.5 + PI * 0.25;
      vec3 c1 = vec3(cos(a - 0.36) * r, sin(a - 0.36) * r, 0.0);
      vec3 c2 = vec3(cos(a + 0.36) * r, sin(a + 0.36) * r, 0.0);
      d = smin(d, sdCapsule(p, c1, c2, 0.075), 0.03);
    }
    d -= sin((p.x + p.y) * 36.0) * 0.011;
    return vec2(d, 3.0);
  }

  // ---------------- 4: BRAIDED CORD 3D Crosshair (4 Braided Clover Loops -> Taut 3D X-Knot)
  if (uStyle == 4) {
    if (alt > 0.14) {
      // Alternate Hit Form: cinched taut 3D braided X-knot
      vec3 q = p;
      q.xy *= rot2(PI * 0.25);
      float arm = 0.44 + alt * 0.08;
      float d = smin(sdCapsule(q, vec3(-arm, 0.0, 0.01), vec3(arm, 0.0, 0.01), 0.056),
                     sdCapsule(q, vec3(0.0, -arm, -0.01), vec3(0.0, arm, -0.01), 0.056), 0.03);
      d = smin(d, sdTorus(p, vec2(0.11, 0.045)), 0.025);
      d += sin((p.x + p.y) * 32.0) * sin((p.x - p.y) * 32.0) * 0.011;
      return vec2(d, 104.0);
    }
    // Idle / Shoot: 4 3D braided yarn clover loops around central knotted ring
    float d = sdTorus(p, vec2(0.10, 0.042));
    for (int i = 0; i < 4; i++) {
      vec3 q = p;
      q.xy *= rot2(float(i) * PI * 0.5);
      q -= vec3(0.0, r + 0.08, 0.0);
      q.x *= 1.45;
      d = smin(d, sdTorus(q, vec2(0.15, 0.042)), 0.025);
    }
    d += sin((p.x + p.y) * 32.0) * sin((p.x - p.y) * 32.0) * 0.01;
    return vec2(d, 4.0);
  }

  // ---------------- 5: SNAPPING BLOCK SWARM 3D Crosshair (4 Chamfered Matte Voxels + Center)
  if (uStyle == 5) {
    float dist = alt > 0.14 ? max(0.24, r * 0.65) : r + 0.08;
    float bestD = 1e5;
    float bestTag = 50.0;
    vec3 pos[5] = vec3[5](
      vec3(0.0, 0.0, 0.05),
      vec3(0.0,  dist, 0.0),
      vec3( dist, 0.0, 0.0),
      vec3(0.0, -dist, 0.0),
      vec3(-dist, 0.0, 0.0)
    );
    for (int i = 0; i < 5; i++) {
      vec3 q = p - pos[i];
      q.xz *= rot2(0.62 + (alt > 0.14 ? PI * 0.25 : 0.0));
      q.yz *= rot2(0.46);
      float sz = i == 0 ? 0.068 + alt * 0.02 : 0.095 + alt * 0.025;
      float bd = sdRoundBox(q, vec3(sz), 0.02);
      if (bd < bestD) { bestD = bd; bestTag = alt > 0.14 ? 105.0 : (50.0 + float(i)); }
    }
    return vec2(bestD, bestTag);
  }

  // ---------------- 6: BLEEDING INK WASH 3D Crosshair (Wet Sumi-e Wedges -> Vermilion Splash)
  {
    if (alt > 0.14) {
      vec3 q = p;
      q.z *= 1.8;
      float ang = atan(q.y, q.x);
      float sr = 0.36 + alt * 0.12 + 0.065 * sin(ang * 5.0) + 0.038 * cos(ang * 9.0);
      float d = (length(q) - sr) * 0.52;
      return vec2(d, 106.0);
    }
    float d = sdSphere(p, 0.062);
    for (int i = 0; i < 4; i++) {
      float a = float(i) * PI * 0.5;
      vec3 pA = vec3(cos(a) * r, sin(a) * r, 0.02);
      vec3 pB = vec3(cos(a) * (r + 0.24), sin(a) * (r + 0.24), -0.02);
      d = smin(d, sdTaperCapsule(p, pA, pB, 0.026, 0.068), 0.03);
    }
    return vec2(d, 60.0);
  }
}

vec2 mapScene(vec3 p) {
  return uMode == 0 ? mapCursor(p) : mapCrosshair(p);
}

vec3 calcNormal(vec3 p) {
  const vec2 e = vec2(0.0028, 0.0);
  return normalize(vec3(
    mapScene(p + e.xyy).x - mapScene(p - e.xyy).x,
    mapScene(p + e.yxy).x - mapScene(p - e.yxy).x,
    mapScene(p + e.yyx).x - mapScene(p - e.yyx).x
  ));
}

vec4 shadeMaterial(vec3 p, vec3 n, vec3 v, float tag) {
  vec3 l1 = normalize(vec3(-0.55, 0.72, 0.85));
  vec3 l2 = normalize(vec3(0.68, -0.35, 0.52));
  float diff1 = max(dot(n, l1), 0.0);
  float diff2 = max(dot(n, l2), 0.0);
  float fres = pow(1.0 - max(dot(n, v), 0.0), 3.0);
  vec3 h1 = normalize(l1 + v);
  vec3 h2 = normalize(l2 + v);

  // 0 / 100: MAGNETIC FERROFLUID — Obsidian Chrome Liquid Metal
  if (tag < 0.5 || abs(tag - 100.0) < 0.5) {
    bool isHit = tag > 50.0;
    vec3 r = reflect(-v, n);
    // Synthetic studio dome reflection bands (super glossy liquid chrome feel)
    float env = smoothstep(-0.15, 0.65, r.y) * 0.55 + pow(max(dot(r, l1), 0.0), 12.0) * 1.4 + pow(max(dot(r, l2), 0.0), 8.0) * 0.6;
    vec3 base = vec3(0.03, 0.035, 0.055);
    vec3 spec = vec3(0.86, 0.92, 1.0) * pow(max(dot(n, h1), 0.0), 48.0) * 1.35;
    vec3 rimCol = isHit ? vec3(1.0, 0.30, 0.36) : vec3(0.75, 0.84, 1.0);
    vec3 col = base + vec3(0.24, 0.27, 0.35) * env + spec + rimCol * fres * (isHit ? 1.55 : 0.95);
    return vec4(col, 1.0);
  }

  // 1 / 101: STEPPED CLAY — Warm Sculpted Terracotta Plasticine
  if (abs(tag - 1.0) < 0.5 || abs(tag - 101.0) < 0.5) {
    bool isHit = tag > 50.0;
    vec3 albedo = isHit ? vec3(1.0, 0.43, 0.28) : vec3(0.82, 0.39, 0.27);
    vec3 shadow = vec3(0.30, 0.13, 0.10);
    float spec = pow(max(dot(n, h1), 0.0), 14.0) * 0.28;
    vec3 col = mix(shadow, albedo, 0.28 + diff1 * 0.72) + vec3(0.95, 0.72, 0.55) * diff2 * 0.22 + vec3(1.0, 0.88, 0.74) * (spec + fres * 0.32);
    return vec4(col, 1.0);
  }

  // 2 / 102: CHROMA KEY GEL — Translucent Subsurface Refractive Jelly
  if (abs(tag - 2.0) < 0.5 || abs(tag - 102.0) < 0.5) {
    bool isHit = tag > 50.0;
    vec3 coreCol = isHit ? vec3(1.0, 0.32, 0.84) : vec3(0.45, 0.95, 0.22);
    vec3 rimCol  = isHit ? vec3(0.38, 0.96, 1.0) : vec3(0.25, 0.95, 0.96);
    float sss = pow(1.0 - abs(dot(n, v)), 1.6);
    float spec = pow(max(dot(n, h1), 0.0), 54.0) * 1.45;
    float spec2 = pow(max(dot(n, h2), 0.0), 22.0) * 0.45;
    vec3 col = coreCol * (0.42 + diff1 * 0.58) + rimCol * (fres * 0.95 + sss * 0.28) + vec3(1.0) * (spec + spec2);
    float alpha = clamp(0.76 + fres * 0.24 + spec * 0.25, 0.0, 1.0);
    return vec4(col, alpha);
  }

  // 3 / 103: LIVING PAINT DAB — Rich Swirling Impasto Oil/Gouache
  if (abs(tag - 3.0) < 0.5 || abs(tag - 103.0) < 0.5) {
    bool isHit = tag > 50.0;
    float swirl = 0.5 + 0.5 * sin(p.x * 11.0 + p.y * 9.0 + atan(p.y, p.x) * 2.0);
    vec3 c1 = isHit ? vec3(1.0, 0.82, 0.30) : vec3(0.86, 0.22, 0.20);
    vec3 c2 = isHit ? vec3(1.0, 0.34, 0.22) : vec3(0.96, 0.56, 0.22);
    vec3 c3 = isHit ? vec3(1.0, 0.95, 0.72) : vec3(0.20, 0.38, 0.70);
    vec3 albedo = mix(c1, c2, swirl);
    if (uMode == 1 && !isHit) albedo = mix(albedo, c3, smoothstep(0.55, 0.9, sin(atan(p.y, p.x) * 2.0)));
    float clearcoat = pow(max(dot(n, h1), 0.0), 36.0) * 0.85;
    vec3 col = albedo * (0.34 + diff1 * 0.66 + diff2 * 0.18) + vec3(1.0, 0.95, 0.84) * (clearcoat + fres * 0.3);
    return vec4(col, 1.0);
  }

  // 4 / 104: BRAIDED CORD — Warm Multi-Gauge Woven Hemp/Ochre Yarn
  if (abs(tag - 4.0) < 0.5 || abs(tag - 104.0) < 0.5) {
    bool isHit = tag > 50.0;
    float weave = 0.5 + 0.5 * sin((p.x + p.y) * 34.0);
    vec3 darkStrand = isHit ? vec3(0.92, 0.34, 0.28) : vec3(0.52, 0.34, 0.23);
    vec3 liteStrand = isHit ? vec3(1.0, 0.82, 0.32) : vec3(0.88, 0.72, 0.53);
    vec3 albedo = mix(darkStrand, liteStrand, weave);
    // Fuzzy velvet/cloth rim sheen (Oren-Nayar / velvet fresnel)
    vec3 col = albedo * (0.36 + diff1 * 0.64) + vec3(0.98, 0.90, 0.76) * fres * 0.45;
    return vec4(col, 1.0);
  }

  // 50..55 / 105: SNAPPING BLOCK SWARM — Generic Matte Chamfered Voxel Blocks (Troll OS palette, no brand hexes!)
  if ((tag >= 49.5 && tag <= 56.5) || abs(tag - 105.0) < 0.5) {
    bool isHit = tag > 100.0;
    int idx = int(tag - 50.0);
    vec3 pal[6] = vec3[6](
      vec3(0.92, 0.76, 0.50), // sand #eac280
      vec3(0.56, 0.68, 0.60), // sage #8fae9a
      vec3(0.79, 0.50, 0.35), // terracotta #ca805a
      vec3(0.36, 0.57, 0.55), // slate #5c928c
      vec3(0.98, 0.94, 0.84), // cream #fff1d6
      vec3(0.51, 0.38, 0.30)  // umber #83604d
    );
    vec3 albedo = isHit ? vec3(0.98, 0.84, 0.58) : pal[clamp(idx, 0, 5)];
    float spec = pow(max(dot(n, h1), 0.0), 18.0) * 0.25;
    vec3 col = albedo * (0.35 + diff1 * 0.65 + diff2 * 0.2) + vec3(1.0, 0.96, 0.88) * (spec + fres * 0.22);
    return vec4(col, 1.0);
  }

  // 60..63 / 106: BLEEDING INK WASH — Wet Sumi-e Indigo Ink + 3D Bamboo Brush
  {
    if (abs(tag - 106.0) < 0.5) {
      // Vermilion hanko hit splash
      vec3 col = vec3(0.88, 0.24, 0.22) * (0.45 + diff1 * 0.55) + vec3(1.0, 0.86, 0.82) * (pow(max(dot(n, h1), 0.0), 32.0) * 0.75 + fres * 0.45);
      return vec4(col, 0.94);
    }
    if (abs(tag - 63.0) < 0.5) {
      // Warm bamboo handle
      vec3 col = vec3(0.56, 0.45, 0.35) * (0.38 + diff1 * 0.62) + vec3(0.95, 0.88, 0.76) * pow(max(dot(n, h1), 0.0), 20.0) * 0.35;
      return vec4(col, 1.0);
    }
    if (abs(tag - 62.0) < 0.5) {
      // Dark brushed-steel ferrule
      vec3 col = vec3(0.24, 0.28, 0.35) * (0.4 + diff1 * 0.6) + vec3(0.88, 0.93, 1.0) * (pow(max(dot(n, h1), 0.0), 40.0) * 0.9 + fres * 0.4);
      return vec4(col, 1.0);
    }
    // Wet glossy indigo-black sumi-e ink & ink-soaked bristles (with crisp paper-blue rim for dark-bg legibility)
    vec3 col = vec3(0.16, 0.24, 0.42) * (0.42 + diff1 * 0.58) + vec3(0.70, 0.82, 0.98) * (pow(max(dot(n, h1), 0.0), 36.0) * 0.95 + fres * 0.75);
    return vec4(col, 0.95);
  }
}

void main() {
  vec2 uv = vUv * 2.0 - 1.0;
  // Perspective 3D camera looking straight along -Z onto the cursor/reticle volume
  vec3 ro = vec3(0.0, 0.0, 2.55);
  vec3 rd = normalize(vec3(uv * 0.95, -2.15));

  float t = 0.0;
  float minD = 1e5;
  float hitTag = -1.0;
  bool hit = false;
  for (int i = 0; i < 56; i++) {
    vec3 p = ro + rd * t;
    vec2 res = mapScene(p);
    minD = min(minD, res.x);
    if (res.x < 0.0022) {
      hit = true;
      hitTag = res.y;
      break;
    }
    t += res.x * 0.68;
    if (t > 4.2) break;
  }

  if (!hit) {
    // Subtle soft volumetric rim halo around wet ink / gel / hit burst
    float glow = exp(-max(minD, 0.0) * 28.0) * (uStyle == 2 || uStyle == 6 || uBurst > 0.12 ? 0.26 : 0.08);
    if (glow < 0.015) discard;
    vec3 gCol = uStyle == 2 ? vec3(0.45, 0.98, 0.35)
              : uStyle == 6 ? (uBurst > 0.14 ? vec3(0.92, 0.28, 0.26) : vec3(0.48, 0.64, 0.88))
              : uBurst > 0.14 ? vec3(1.0, 0.45, 0.42) : vec3(0.65, 0.75, 0.92);
    fragColor = vec4(gCol * glow, glow);
    return;
  }

  vec3 pos = ro + rd * t;
  vec3 n = calcNormal(pos);
  vec4 shaded = shadeMaterial(pos, n, -rd, hitTag);
  // Subtle edge anti-aliasing via grazing normal softening
  fragColor = vec4(shaded.rgb * shaded.a, shaded.a);
}
`

const STYLE_TO_GL = {
  magnetic_ferrofluid: 0,
  stepped_clay: 1,
  chroma_key_gel: 2,
  living_paint_dab: 3,
  braided_cord: 4,
  snapping_block_swarm: 5,
  bleeding_ink_wash: 6,
}

export function isWebGL3DStyle(styleId) {
  return Object.hasOwn(STYLE_TO_GL, styleId)
}

let sharedRenderer = null
let glUnavailable = false

function compileShader(gl, type, src) {
  const s = gl.createShader(type)
  gl.shaderSource(s, src)
  gl.compileShader(s)
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
    const log = gl.getShaderInfoLog(s)
    gl.deleteShader(s)
    throw new Error('Morph3D shader compile error: ' + log)
  }
  return s
}

function getSharedRenderer() {
  if (glUnavailable) return null
  if (sharedRenderer) return sharedRenderer
  const doc = globalThis.document
  if (!doc?.createElement) { glUnavailable = true; return null }
  try {
    const canvas = doc.createElement('canvas')
    const SIZE = 168
    canvas.width = SIZE
    canvas.height = SIZE
    const gl = canvas.getContext('webgl2', {alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, preserveDrawingBuffer: true})
    if (!gl) { glUnavailable = true; return null }
    const vs = compileShader(gl, gl.VERTEX_SHADER, VERT_SRC)
    const fs = compileShader(gl, gl.FRAGMENT_SHADER, FRAG_SRC)
    const prog = gl.createProgram()
    gl.attachShader(prog, vs)
    gl.attachShader(prog, fs)
    gl.linkProgram(prog)
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      throw new Error('Morph3D link error: ' + gl.getProgramInfoLog(prog))
    }
    gl.deleteShader(vs)
    gl.deleteShader(fs)
    const vao = gl.createVertexArray()
    const loc = {
      uMode: gl.getUniformLocation(prog, 'uMode'),
      uStyle: gl.getUniformLocation(prog, 'uStyle'),
      uTime: gl.getUniformLocation(prog, 'uTime'),
      uBurst: gl.getUniformLocation(prog, 'uBurst'),
      uExpand: gl.getUniformLocation(prog, 'uExpand'),
      uLock: gl.getUniformLocation(prog, 'uLock'),
      uSpeed: gl.getUniformLocation(prog, 'uSpeed'),
      uCalm: gl.getUniformLocation(prog, 'uCalm'),
      uNodes: gl.getUniformLocation(prog, 'uNodes[0]'),
    }
    const nodesBuf = new Float32Array(12)
    sharedRenderer = {canvas, gl, prog, vao, loc, nodesBuf, size: SIZE}
    return sharedRenderer
  } catch {
    glUnavailable = true
    return null
  }
}

/**
 * Renders a real WebGL2 3D SDF cursor or crosshair onto the shared offscreen canvas and returns it.
 * Returns null if WebGL2 is unavailable (Node unit tests / headless Lite), allowing seamless fallback.
 */
export function renderMorph3D({
  mode,      // 'cursor' | 'crosshair'
  styleId,
  time = 0,
  burst = 0,
  expand = 0,
  lock = 0,
  speed = 0,
  calm = false,
  nodes = null, // array of 6 {x, y} local offsets in [-1, 1] (Y-up in GL)
}) {
  if (!isWebGL3DStyle(styleId)) return null
  const r = getSharedRenderer()
  if (!r) return null
  const {gl, prog, vao, loc, nodesBuf, size, canvas} = r

  gl.viewport(0, 0, size, size)
  gl.clearColor(0, 0, 0, 0)
  gl.clear(gl.COLOR_BUFFER_BIT)
  gl.useProgram(prog)
  gl.bindVertexArray(vao)

  gl.uniform1i(loc.uMode, mode === 'crosshair' ? 1 : 0)
  gl.uniform1i(loc.uStyle, STYLE_TO_GL[styleId])
  gl.uniform1f(loc.uTime, Number.isFinite(time) ? time : 0)
  gl.uniform1f(loc.uBurst, Math.max(0, Math.min(1, burst)))
  gl.uniform1f(loc.uExpand, Math.max(0, Math.min(1.5, expand)))
  gl.uniform1f(loc.uLock, Math.max(0, Math.min(1, lock)))
  gl.uniform1f(loc.uSpeed, Math.max(0, Math.min(1.5, speed)))
  gl.uniform1f(loc.uCalm, calm ? 1 : 0)

  if (nodes && nodes.length >= 6) {
    for (let i = 0; i < 6; i++) {
      nodesBuf[i * 2] = Math.max(-0.92, Math.min(0.92, nodes[i].x))
      nodesBuf[i * 2 + 1] = Math.max(-0.92, Math.min(0.92, nodes[i].y))
    }
  } else {
    nodesBuf.fill(0)
  }
  gl.uniform2fv(loc.uNodes, nodesBuf)
  gl.drawArrays(gl.TRIANGLES, 0, 3)
  gl.bindVertexArray(null)
  return canvas
}
