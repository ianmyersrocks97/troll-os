#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Embroidery (Phase 4 textile pack). One short satin stitch (3 parallel threads) per cell, thread colour = area-averaged source (lightly quantised), stitch
// direction follows the local tone: along edges where the source has contrast (so outlines and shapes keep their form), a fixed lean elsewhere.
// Linen ground shows between stitches. DUAL shader: surface (triplanar) when depth is live, screen space otherwise.
uniform sampler2D uSrc;
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;   // Material Size: the surface driver scales SCELL by it
#define LBF_MATSIZE
varying vec2 vUv;
const vec2 SCELL = vec2(24.0, 24.0);
const float SREL = 0.40;
// stitch frame: dv = along the stitch, nv = across
void frame(vec2 c, vec2 q, vec2 cuv, out vec2 dv) {
  float lTR = luma(texture2D(uSrc, cuv + vec2(q.x, q.y) * 1.6).rgb), lTL = luma(texture2D(uSrc, cuv + vec2(-q.x, q.y) * 1.6).rgb);
  float lBR = luma(texture2D(uSrc, cuv + vec2(q.x, -q.y) * 1.6).rgb), lBL = luma(texture2D(uSrc, cuv + vec2(-q.x, -q.y) * 1.6).rgb);
  float gx = lTR + lBR - lTL - lBL, gy = lTR + lTL - lBR - lBL, g = length(vec2(gx, gy));
  float a0 = 0.8 + (hash21(c + 4.1) - 0.5) * 0.5;
  vec2 d0 = vec2(cos(a0), sin(a0));
  vec2 dt = g > 1e-4 ? vec2(-gy, gx) / g : d0;
  if (dot(dt, d0) < 0.0) dt = -dt;                      // keep a consistent sense so neighbouring stitches do not flip
  dv = normalize(mix(d0, dt, smoothstep(0.03, 0.14, g)));
}
float eh(vec2 f, vec2 dv) {                             // stitch height in cell widths
  vec2 nv = vec2(-dv.y, dv.x);
  float a = dot(f, dv), b = dot(f, nv);
  float fb = fract(b / 0.2 + 0.5) - 0.5;
  float cyl = sqrt(max(1.0 - 4.0 * fb * fb, 0.0));
  float m = (1.0 - smoothstep(0.30, 0.36, abs(a))) * (1.0 - smoothstep(0.27, 0.31, abs(b)));
  return 0.10 * cyl * m;
}
vec3 look(vec2 p, vec2 cuv, vec2 q, float aa, out vec2 dh) {
  vec2 c = floor(p), f = p - c - 0.5;
  vec2 dv;
  frame(c, q, cuv, dv);
  vec2 nv = vec2(-dv.y, dv.x);
  vec3 s = 0.28 * texture2D(uSrc, cuv).rgb + 0.18 * (texture2D(uSrc, cuv + vec2(q.x, q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, q.y)).rgb
         + texture2D(uSrc, cuv + vec2(q.x, -q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, -q.y)).rgb);
  float fd = 1.0 - smoothstep(0.2, 0.45, aa);
  vec3 th = saturate3(s, 1.25);
  th = mix(th, vec3(softQuant(th.r, 7.0, 0.25), softQuant(th.g, 7.0, 0.25), softQuant(th.b, 7.0, 0.25)), 0.5);
  float a = dot(f, dv), b = dot(f, nv);
  float tb = b / 0.2 + 0.5, idx = floor(tb), fb = tb - idx - 0.5;
  float cyl = sqrt(max(1.0 - 4.0 * fb * fb, 0.0));
  float m = (1.0 - smoothstep(0.34 - aa, 0.34 + aa, abs(a))) * (1.0 - smoothstep(0.30 - aa, 0.30 + aa, abs(b)));
  float jit = 0.94 + 0.12 * hash21(c + idx * 3.7);
  float sheen = fd * 0.28 * pow(cyl, 6.0) * (0.55 + 0.45 * sin(a * 7.0 + 1.0));
  vec3 thread = th * jit * (0.62 + 0.52 * mix(0.8, cyl, fd)) + sheen;
  vec3 linen = vec3(0.90, 0.86, 0.76) * (0.90 + fd * 0.06 * sin(p.x * 18.85) * sin(p.y * 18.85));
  linen = mix(linen, s * 0.6 + 0.25, 0.14);
  float shadow = 1.0 - 0.28 * (1.0 - smoothstep(0.0, 0.16, max(abs(a) - 0.34, abs(b) - 0.30)));   // soft contact shadow of the stitch on the ground
  vec3 col = mix(linen * shadow, thread, m);
  float e = 0.03, h0 = eh(f, dv);
  dh = fd * vec2(eh(f + vec2(e, 0.0), dv) - h0, eh(f + vec2(0.0, e), dv) - h0) / e;
  return col;
}
