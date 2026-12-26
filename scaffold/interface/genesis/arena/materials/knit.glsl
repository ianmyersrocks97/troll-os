#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Knitted (LB 0.16 material synthesis, single screen-space pass after the knit_pre_h/knit_pre_v footprint averages). Offset rows of interlocking
// V stitches (two rounded plied yarn legs per stitch); each stitch takes ONE colour, the area average over its footprint, so no photograph survives
// under the yarn. Legs overlap the rows above/below with contact shadows, a dark recess shows between them, fuzzy rim. Frame-anchored grid, per-stitch
// seeds (no flicker). uMatSize scales stitch width and height (28 x 32 ref px authored, clamped 3.5..100 ref px).
uniform sampler2D uPass1;
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;
varying vec2 vUv;
vec2 kST() { float w = clamp(28.0 * clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.25, 4.0), 3.5, 100.0); return vec2(w, w * 32.0 / 28.0); }
// ---- shared stitch core (identical text in knit.glsl and knit_s.glsl; edit knit_core in both). Offset rows of interlocking V stitches.
const float KHH = 32.0 / 28.0;   // stitch height in stitch widths
const float KR = 0.225;           // yarn radius, stitch widths
vec3 knitYarn(vec2 uv, vec2 id) {
  vec3 s = texture2D(uPass1, clamp(uv, 0.0, 1.0)).rgb;          // area average over the stitch footprint (prefilter passes)
  vec3 y = saturate3(s, 1.22);
  y = mix(y, vec3(softQuant(y.r, 8.0, 0.2), softQuant(y.g, 8.0, 0.2), softQuant(y.b, 8.0, 0.2)), 0.5);
  y = y * 0.92 + 0.045;                                          // dark stitches stay readable as yarn
  return y * (0.92 + 0.16 * hash21(id + vec2(8.3, 1.9)));
}
// one yarn leg: shade (cylinder + side light + ply twist) and coverage; also the surface-relief height and gradient wrt u
void knitLeg(vec2 u, vec2 a, vec2 b, float fz, float aa, float fd, out float m, out float sh, out float hgt, out vec2 grad) {
  vec2 ba = b - a, pa = u - a;
  float t = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0);
  vec2 dv = pa - ba * t;
  float d = length(dv);
  m = 1.0 - smoothstep(KR * fz - aa, KR * fz + aa, d);
  vec2 dir = normalize(ba);
  float al = dot(pa, dir), ac = dot(pa, vec2(-dir.y, dir.x));
  float k = clamp(d / KR, 0.0, 1.0);
  float cyl = sqrt(1.0 - k * k);
  float ply = 1.0 - fd * 0.10 + fd * 0.10 * sin(al * 24.0 - ac * 7.0);
  sh = (0.52 + 0.62 * cyl - 0.20 * ac / KR + 0.14 * fd * pow(cyl, 5.0)) * ply;
  hgt = 0.16 * cyl;
  grad = -0.16 * (d / (KR * KR)) / max(cyl, 0.3) * dv / max(d, 1e-4);
}
vec3 knitShade(vec2 p, vec2 cuv0, vec2 cellUV, float aa, out vec2 dh) {
  float fd = 1.0 - smoothstep(0.12, 0.4, aa);
  vec2 c0 = floor(p) + 0.5;
  vec3 col = knitYarn(cuv0, c0) * 0.34;                              // gap / recess under everything
  float topH = 0.0;
  vec2 topG = vec2(0.0);
  for (int jr = 0; jr < 3; jr++) {                                   // upper row first, lower rows lie over it
    float j = floor(p.y) + 1.0 - float(jr);
    float off = 0.5 * mod(j, 2.0);
    float ic = floor(p.x - off);
    float nb = (p.x - off - ic) < 0.5 ? -1.0 : 1.0;
    for (int kc = 0; kc < 2; kc++) {
      float i = kc == 0 ? ic : ic + nb;
      vec2 c = vec2(i + 0.5 + off, j + 0.5);
      vec3 y = knitYarn(cuv0 + (c - c0) * cellUV, vec2(i, j));
      vec2 u = vec2(p.x - c.x, (p.y - c.y) * KHH);
      float fz = 1.0 + 0.09 * fd * snoise(p * vec2(5.0, 4.0) + vec2(i, j));
      for (int lg = 0; lg < 2; lg++) {
        float sd = lg == 0 ? -1.0 : 1.0;                             // left leg, then right leg (lies slightly over)
        vec2 a = vec2(0.36 * sd, 0.60), b = vec2(0.02 * sd, -0.56);
        float m, sh, hg; vec2 gr;
        // contact shadow cast down-right onto whatever is beneath
        vec2 ba = b - a; vec2 pa = u - vec2(0.07, -0.10) - a;
        float ds = length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0));
        col *= 1.0 - 0.5 * (1.0 - smoothstep(KR * 0.8, KR * 1.7, ds));
        knitLeg(u, a, b, fz, aa, fd, m, sh, hg, gr);
        col = mix(col, y * sh * (1.0 + 0.04 * sd), m);
        topH = mix(topH, hg, m); topG = mix(topG, gr, m);
      }
    }
  }
  col *= 1.0 + 0.05 * fd * snoise(p * vec2(11.0, 9.0));
  dh = fd * vec2(topG.x, topG.y * KHH);
  return col;
}
void main() {
  vec2 st = kST();
  vec2 grid = uSize / (st * uRef);
  vec2 p = vUv * grid;
  vec2 dh;
  vec3 c = knitShade(p, (floor(p) + 0.5) / grid, 1.0 / grid, 0.8 / (st.x * uRef), dh);
  gl_FragColor = vec4(clamp(c, 0.0, 1.0), 1.0);
}
