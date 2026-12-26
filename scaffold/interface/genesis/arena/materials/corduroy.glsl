#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Corduroy (LB 0.16 material synthesis). Raised parallel wales (rounded cylindrical crests) separated by narrow dark recessed grooves, running along the
// surface's vertical axis (gravity-aligned: upright on walls, away from the camera on a floor). Each wale is cut into rib segments (staggered per wale);
// a segment takes ONE colour, the area average over wale width x segment length (prefilter passes cord_pre_h / cord_pre_v), so no photograph survives under
// the ribs. Shading: side-lit cylinder, sheen on the crest, deep groove occlusion, pile nap that lies a little differently per segment, streaks along the wale.
// DUAL shader: surface (triplanar) when depth is live, screen space otherwise. uMatSize scales wale spacing and segment length (22 ref px authored, 3.5..90).
uniform sampler2D uPass1;
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;
varying vec2 vUv;
#define CWALE clamp(22.0 * clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.25, 4.0), 3.5, 90.0)
const vec2 SCELL_BASE = vec2(1.0);   // unit lives in the define below (uMatSize scaled)
#define SCELL vec2(CWALE, CWALE)   // one wale; segment = 3 cells along it
const float SREL = 0.25;
float ch(float x) { return 0.20 * pow(max(sin(3.14159 * fract(x)), 0.0), 0.7); }   // crest height in wale widths (relief gradient for the driver)
vec3 cordSeg(vec2 cuv, vec2 cstep, float yc, float k) {
  vec3 s = texture2D(uPass1, clamp(cuv + vec2(0.0, (yc - 0.5) * cstep.y), 0.0, 1.0)).rgb;
  s = saturate3(s, 1.18);
  s = mix(s, vec3(softQuant(s.r, 10.0, 0.2), softQuant(s.g, 10.0, 0.2), softQuant(s.b, 10.0, 0.2)), 0.4);
  return s * 0.95 + 0.03;
}
vec3 look(vec2 p, vec2 cuv, vec2 q, float aa, out vec2 dh) {
  float fd = 1.0 - smoothstep(0.2, 0.45, aa);
  float wi = floor(p.x), fx = p.x - wi;
  vec2 cstep = q / 0.3;                                   // uv of one cell
  float yy = p.y / 3.0 + hash21(vec2(wi, 3.7));           // segments staggered per wale
  float sj = floor(yy), fy = yy - sj;
  float yc0 = (sj + 0.5) * 3.0 - hash21(vec2(wi, 3.7)) * 3.0;   // segment centre, in cells
  float rel = yc0 - (floor(p.y) + 0.5);
  vec3 c0 = cordSeg(cuv, cstep, rel + 0.5, 0.0);
  vec3 c1 = cordSeg(cuv, cstep, rel + 0.5 + (fy > 0.5 ? 3.0 : -3.0), 0.0);
  vec3 s = mix(c0, c1, 0.5 * smoothstep(0.12, 0.5, abs(fy - 0.5)));   // colour glides segment to segment; equal halves at the break
  float nap = hash21(vec2(wi, sj + 11.0));                // pile lies a little differently per segment
  s *= 0.92 + 0.16 * nap;
  float t = clamp((2.0 * fx - 1.0) / 0.93, -1.0, 1.0);    // -1..1 across the wale; |t|=1 is the groove
  float z = sqrt(1.0 - t * t);
  float light = 0.52 + 0.46 * z - 0.26 * t + 0.26 * fd * pow(z, 6.0) * (0.6 + 0.8 * nap);
  float occ = 1.0 - 0.78 * smoothstep(0.78, 1.0, abs(t));
  vec3 col = s * light * mix(1.0, occ, fd);
  col = mix(s * 0.6, col, fd);                            // far / aliased: average tone, no moire
  col *= 1.0 + fd * (0.07 * snoise(vec2(p.x * 9.0, p.y * 0.8)) + 0.04 * (hash21(vec2(wi, floor(p.y * 6.0))) - 0.5));
  float e = 0.02;
  dh = fd * vec2((ch(p.x + e) - ch(p.x)) / e, 0.0);
  return col;
}
