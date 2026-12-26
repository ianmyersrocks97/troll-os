#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Crosshatch Ink, surface variant (Phase 4). Same pen-on-paper recipe as crosshatch_ink.glsl (line mask + tone from the flattened pass chain,
// same density / contrast / colours), but the hatch layers are laid out in the SURFACE plane (triplanar, gravity-aligned): strokes keep their
// angle on the surface, converge with perspective on a floor and wrap a wall instead of sliding with the screen. Line mask and tone stay screen-space
// (they come from the photo). The paper tooth stays screen-space (it is the sheet, not the scene). Driver = surface_main.glsl.
uniform sampler2D uPass2;
uniform sampler2D uTex0;   // hatch_a
uniform sampler2D uTex1;   // hatch_b
uniform sampler2D uTex2;   // paper_tooth
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;   // Material Size: the driver scales SCELL (hatch tile) by it, so spacing and line width scale together
#define LBF_MATSIZE
#define LBF_MS_LO 307.2
#define LBF_MS_HI 3072.0
varying vec2 vUv;
const vec2 SCELL = vec2(768.0, 768.0);   // one hatch tile = 256 * 3 ref px at 1.0x
const float SREL = 0.0;
vec2 rot(vec2 p, float a) { float c = cos(a), s = sin(a); return vec2(c * p.x - s * p.y, s * p.x + c * p.y); }
float lv(vec3 h, float s) { return s < 0.3333 ? mix(1.0, h.r, s * 3.0) : s < 0.6667 ? mix(h.r, h.g, s * 3.0 - 1.0) : mix(h.g, h.b, s * 3.0 - 2.0); }
vec3 look(vec2 px, vec2 cuv, vec2 q, float aa, out vec2 dh) {
  dh = vec2(0.0);
  vec4 p = texture2D(uPass2, vUv);
  float line = xdogRel(p.r, p.g, 16.0, 0.92, 2.5);
  line = 1.0 - (1.0 - line) * smoothstep(0.036, 0.08, p.g - p.r);
  float fine = smoothstep(0.026, 0.06, p.a * 0.125);
  float tone = pow(max(p.g, 0.0), 0.62);
  float d = 1.0 - smoothstep(0.08, 0.92, tone);
  float a = lv(texture2D(uTex0, rot(px, 0.61)).rgb, smoothstep(0.02, 0.75, d));
  float b = lv(texture2D(uTex0, rot(px, -0.61) + 0.37).rgb, smoothstep(0.34, 1.0, d));
  float c = mix(1.0, texture2D(uTex1, px + 0.53).g, smoothstep(0.82, 1.0, d));
  float hatch = a * b * c;
  float ink = min(min(line, 1.0 - 0.9 * fine), mix(1.0, hatch, 0.9));
  float tooth = texture2D(uTex2, vUv * uSize / (512.0 * 1.2 * uRef)).r - 0.5;
  vec3 paper = vec3(0.965, 0.935, 0.85) * (1.0 + tooth * 0.07);
  vec3 inkc = vec3(0.10, 0.11, 0.20);
  return mix(inkc, paper, ink);
}
