#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Ceramic mosaic, surface variant (Phase 4). Same glazed tesserae, palette, wobbly outlines, bevel and grout as mosaic_tiles.glsl, with the tile grid on the
// surface (triplanar, gravity-aligned) so tiles stay attached to the wall / floor they sit on, grout recessed and a mild bevel relief. Screen-space
// fallback where depth is missing. Driver = surface_main.glsl.
uniform sampler2D uSrc;
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;   // Material Size: the surface driver scales SCELL by it
#define LBF_MATSIZE
varying vec2 vUv;
const vec2 SCELL = vec2(26.0, 26.0);
const float SREL = 0.30;
float th(vec2 f, vec2 h) {   // tile height in cell widths: flat top, bevelled rim, recessed grout
  float d = sdRBox(f - (h - 0.5) * 0.05, vec2(0.5 - 1.5 / 26.0 - 0.03 * h.x), 0.13);
  return 0.06 * smoothstep(0.0, 0.14, -d) - 0.02;
}
vec3 look(vec2 p, vec2 cuv, vec2 q, float aa, out vec2 dh) {
  vec2 c = floor(p);
  vec2 f = p - c - 0.5;
  vec2 h = hash22(c + vec2(5.1, 2.3));
  vec3 s = 0.28 * texture2D(uSrc, cuv).rgb + 0.18 * (texture2D(uSrc, cuv + vec2(q.x, q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, q.y)).rgb
         + texture2D(uSrc, cuv + vec2(q.x, -q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, -q.y)).rgb);
  vec3 col = saturate3(s, 1.38);
  col = mix(col, vec3(softQuant(col.r, 8.0, 0.2), softQuant(col.g, 8.0, 0.2), softQuant(col.b, 8.0, 0.2)), 0.55);
  col *= 0.93 + 0.20 * h.y;
  col += (vec3(h.x, h.y, h.x) - 0.5) * 0.05;
  float fd = 1.0 - smoothstep(0.2, 0.45, aa);
  float half_ = 0.5 - 1.5 / 26.0 - 0.03 * h.x;
  float d = sdRBox(f - (h - 0.5) * 0.05, vec2(half_), 0.13);
  float inside = 1.0 - smoothstep(-aa, aa, d);
  float rim = 1.0 - smoothstep(0.0, 0.14, -d);
  float side = clamp((-f.x + f.y) * 1.6, -1.0, 1.0);
  col *= 1.0 + fd * rim * side * 0.22;
  float sp = 1.0 - smoothstep(0.0, 0.34, length((f - vec2(-0.14, 0.17)) * vec2(1.0, 1.5)));
  col += fd * sp * sp * (0.07 + 0.12 * h.x);
  col *= 1.0 + 0.04 * fd * snoise(p * 2.7 + c);
  vec3 grout = vec3(0.50, 0.48, 0.45) * (0.88 + 0.12 * fd * snoise(p * 7.0));
  grout *= 0.55 + 0.38 * smoothstep(0.0, 0.16, d);
  float e = 0.03, h0 = th(f, h);
  dh = fd * vec2(th(f + vec2(e, 0.0), h) - h0, th(f + vec2(0.0, e), h) - h0) / e;
  return mix(grout, col, inside);
}
