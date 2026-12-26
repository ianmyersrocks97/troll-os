#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Woven burlap (Phase 4 textile pack). Plain weave: one cell = one thread crossing, warp threads over / under weft in a checkerboard, round jute threads with
// slubs and a little irregularity, dark gaps (never black). Colour = jute tan relit by the source tone, 45 percent of the source hue kept so shapes stay readable.
// DUAL shader: surface.glsl + surface_main.glsl run it on the surface (triplanar) when depth is live, in screen space (LBF_SURFACE 0) otherwise.
uniform sampler2D uSrc;
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;   // Material Size: the surface driver scales SCELL by it
#define LBF_MATSIZE
varying vec2 vUv;
const vec2 SCELL = vec2(14.0, 14.0);
const float SREL = 0.45;
// thread height in cell widths; warp = 1 when a warp (vertical) thread is on top here
float bh(vec2 p, out float warp) {
  vec2 id = floor(p), f = p - id;
  float over = mod(id.x + id.y, 2.0);
  float hx = sqrt(max(1.0 - (2.0 * f.x - 1.0) * (2.0 * f.x - 1.0), 0.0)), hy = sqrt(max(1.0 - (2.0 * f.y - 1.0) * (2.0 * f.y - 1.0), 0.0));
  float sy = sin(3.14159 * f.y), sx = sin(3.14159 * f.x);
  float wa = hx * mix(0.35, 1.0, mix(1.0 - sy, sy, over)), we = hy * mix(0.35, 1.0, mix(sx, 1.0 - sx, over));
  warp = wa >= we ? 1.0 : 0.0;
  return max(wa, we);
}
vec3 look(vec2 p, vec2 cuv, vec2 q, float aa, out vec2 dh) {
  vec2 id = floor(p), f = p - id;
  vec3 s = 0.28 * texture2D(uSrc, cuv).rgb + 0.18 * (texture2D(uSrc, cuv + vec2(q.x, q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, q.y)).rgb
         + texture2D(uSrc, cuv + vec2(q.x, -q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, -q.y)).rgb);
  float fd = 1.0 - smoothstep(0.2, 0.45, aa);          // beyond ~2 px per thread the weave fades to its average tone (no moire)
  float warp;
  float top = bh(p, warp);
  vec3 jute = mix(vec3(0.78, 0.62, 0.40), saturate3(s, 1.1), 0.45);
  vec3 base = relight(jute, 0.10 + 0.85 * pow(clamp(luma(s), 0.0, 1.0), 0.85));
  float j = hash21(id + warp * 7.0 + 3.0);
  float along = warp > 0.5 ? f.y : f.x;
  float slub = 1.0 + fd * (0.10 * (j - 0.5) + 0.05 * sin(along * 24.0 + j * 6.0));
  float lit = 0.30 + 0.80 * top;                        // gaps stay a dark thread colour, never black
  vec3 col = base * lit * slub;
  col = mix(base * 0.78, col, fd);
  float e = 0.03, w2;
  float h0 = top * 0.30;
  dh = fd * vec2(bh(p + vec2(e, 0.0), w2) * 0.30 - h0, bh(p + vec2(0.0, e), w2) * 0.30 - h0) / e;
  return col;
}
