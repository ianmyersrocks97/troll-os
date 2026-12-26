#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Cross-Stitch, surface variant (Phase 4; the quilted / stitched textile). Same Aida cloth, X stitches, thread palette and skip-in-highlights as
// cross_stitch.glsl, with the stitch grid on the surface (triplanar, gravity-aligned), PADDED cells (each cell domes slightly), stitch grooves
// at the cell borders and a restrained normal shading from that height. Fades to the screen-space grid where depth is missing. Driver = surface_main.glsl.
uniform sampler2D uSrc;
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;   // Material Size: the surface driver scales SCELL by it
#define LBF_MATSIZE
varying vec2 vUv;
const vec2 SCELL = vec2(26.0, 26.0);
const float SREL = 0.34;
const float R = 0.20;
// height in cell widths: padded dome, groove along the cell border, round thread on top
float sh(vec2 f, float skip) {
  vec2 ed = min(f, 1.0 - f);
  float dome = 0.07 * clamp(1.0 - 3.2 * dot(f - 0.5, f - 0.5), 0.0, 1.0);
  float groove = -0.05 * (1.0 - smoothstep(0.0, 0.09, min(ed.x, ed.y)));
  float d1 = sdSeg(f, vec2(0.16, 0.16), vec2(0.84, 0.84)), d2 = sdSeg(f, vec2(0.16, 0.84), vec2(0.84, 0.16));
  float t = max(sqrt(clamp(1.0 - (d1 / R) * (d1 / R), 0.0, 1.0)), 0.8 * sqrt(clamp(1.0 - (d2 / R) * (d2 / R), 0.0, 1.0)));
  return dome + groove + 0.13 * t * (1.0 - skip);
}
vec3 look(vec2 p, vec2 cuv, vec2 q, float aa, out vec2 dh) {
  vec2 c = floor(p);
  vec2 f = p - c;
  vec3 s = 0.28 * texture2D(uSrc, cuv).rgb + 0.18 * (texture2D(uSrc, cuv + vec2(q.x, q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, q.y)).rgb
         + texture2D(uSrc, cuv + vec2(q.x, -q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, -q.y)).rgb);
  vec3 th = saturate3(s, 1.3);
  th = vec3(softQuant(th.r, 5.0, 0.2), softQuant(th.g, 5.0, 0.2), softQuant(th.b, 5.0, 0.2));
  th = clamp(th * 0.96 + 0.03, 0.0, 1.0);
  float fd = 1.0 - smoothstep(0.2, 0.45, aa);          // fine weave / ply detail fades when a cell is only a few px
  vec3 cloth = vec3(0.94, 0.91, 0.83);
  cloth *= 1.0 - fd * 0.07 + fd * 0.07 * sin(f.x * 12.566) * sin(f.y * 12.566);
  vec2 ed = min(f, 1.0 - f);
  cloth *= 0.90 + 0.10 * smoothstep(0.0, 0.10, min(ed.x, ed.y));
  cloth *= 1.0 - 0.5 * (1.0 - smoothstep(0.05, 0.17, length(ed)));
  float d1 = sdSeg(f, vec2(0.16, 0.16), vec2(0.84, 0.84));
  float d2 = sdSeg(f, vec2(0.16, 0.84), vec2(0.84, 0.16));
  float skip = smoothstep(0.84, 0.91, luma(s));
  float m1 = (1.0 - smoothstep(R - aa, R + aa, d1)) * (1.0 - skip);
  float m2 = (1.0 - smoothstep(R - aa, R + aa, d2)) * (1.0 - skip);
  float t1 = (f.x + f.y) * 0.7071, t2 = (f.x - f.y) * 0.7071;
  float sh1 = 0.55 + 0.55 * sqrt(clamp(1.0 - (d1 / R) * (d1 / R), 0.0, 1.0)) + fd * 0.07 * sin(t1 * 46.0 - d1 * 22.0);
  float sh2 = 0.55 + 0.55 * sqrt(clamp(1.0 - (d2 / R) * (d2 / R), 0.0, 1.0)) + fd * 0.07 * sin(t2 * 46.0 + d2 * 22.0);
  vec3 col = cloth * (1.0 - 0.22 * (1.0 - skip) * (1.0 - smoothstep(0.0, 0.30, min(d1, d2))));
  col = mix(col, th * sh2 * (1.0 - 0.38 * (1.0 - smoothstep(R, R + 0.11, d1))), m2);
  col = mix(col, th * sh1 * 1.04, m1);
  float e = 0.03, h0 = sh(f, skip);
  dh = fd * vec2(sh(f + vec2(e, 0.0), skip) - h0, sh(f + vec2(0.0, e), skip) - h0) / e;
  return col;
}
