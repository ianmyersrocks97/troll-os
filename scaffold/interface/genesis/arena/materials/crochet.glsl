#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Crochet (Phase 4 textile pack). Staggered rows of raised yarn loops joined by short chain strands. The openings are SUGGESTED by shading: a dark-but-warm
// yarn tone with soft edges (never transparency, never black voids); the pattern is static in the plane, so nothing crawls.
// Colour = source (area-averaged per loop, softly quantised). DUAL shader: surface (triplanar) when depth is live, screen space otherwise.
uniform sampler2D uSrc;
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;   // Material Size: the surface driver scales SCELL by it
#define LBF_MATSIZE
varying vec2 vUv;
const vec2 SCELL = vec2(30.0, 30.0);
const float SREL = 0.50;
const float TW = 0.12;   // yarn half thickness
float yh(vec2 f) {       // yarn height in cell widths: ring + chain strand
  float rd = abs(length(f * vec2(1.0, 1.1)) - 0.26);
  float st = sdSeg(f, vec2(0.0, 0.26), vec2(0.0, 0.5));
  float d = min(rd, st * 1.3);
  return 0.16 * sqrt(max(1.0 - (d / TW) * (d / TW), 0.0));
}
vec3 look(vec2 p, vec2 cuv, vec2 q, float aa, out vec2 dh) {
  float row = floor(p.y);
  vec2 ps = vec2(p.x + 0.5 * mod(row, 2.0), p.y);       // staggered rows
  vec2 c = vec2(floor(ps.x), row), f = ps - c - 0.5;
  vec3 s = 0.28 * texture2D(uSrc, cuv).rgb + 0.18 * (texture2D(uSrc, cuv + vec2(q.x, q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, q.y)).rgb
         + texture2D(uSrc, cuv + vec2(q.x, -q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, -q.y)).rgb);
  float fd = 1.0 - smoothstep(0.2, 0.45, aa);
  vec3 yarn = saturate3(s, 1.2);
  yarn = mix(yarn, vec3(softQuant(yarn.r, 8.0, 0.2), softQuant(yarn.g, 8.0, 0.2), softQuant(yarn.b, 8.0, 0.2)), 0.5);
  yarn *= 0.93 + 0.14 * hash21(c + 9.3);
  vec2 u = f * vec2(1.0, 1.1);
  float r = length(u), rd = abs(r - 0.26);
  float st = sdSeg(f, vec2(0.0, 0.26), vec2(0.0, 0.5));
  float mRing = 1.0 - smoothstep(TW - aa, TW + aa, rd);
  float mStr = (1.0 - smoothstep(TW * 0.75 - aa, TW * 0.75 + aa, st)) * step(0.0, f.y);
  float ang = atan(f.y, f.x);
  float ply = 1.0 - fd * 0.10 + fd * 0.10 * sin(ang * 13.0 + r * 22.0);
  float cylR = sqrt(max(1.0 - (rd / TW) * (rd / TW), 0.0));
  float cylS = sqrt(max(1.0 - (st / (TW * 0.75)) * (st / (TW * 0.75)), 0.0));
  // opening = the centre of the loop and the gap beside it: deep yarn shade, soft edge, still the yarn's own hue
  float hole = (1.0 - smoothstep(0.10, 0.17, r)) * 0.55 + (1.0 - smoothstep(0.0, 0.30, min(rd, st))) * 0.0;
  vec3 col = yarn * 0.34 * (1.0 - 0.35 * (1.0 - smoothstep(0.0, 0.5, r)) * hole);
  col = mix(col, yarn * (0.55 + 0.62 * cylS) * ply * 0.95, mStr);
  col = mix(col, yarn * (0.50 + 0.70 * cylR) * ply * (1.0 + 0.12 * f.x * -1.0), mRing);
  float e = 0.03, h0 = yh(f);
  dh = fd * vec2(yh(f + vec2(e, 0.0)) - h0, yh(f + vec2(0.0, e)) - h0) / e;
  return col;
}
