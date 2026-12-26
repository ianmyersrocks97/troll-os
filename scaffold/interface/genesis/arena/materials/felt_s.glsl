#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Needle felt, surface variant (Phase 4). Same flattened base, tonal bands and edge fuzz as felt.glsl; the WOOL FIBRES and the fuzz displacement atlas are
// now sampled in the surface plane (triplanar, gravity-aligned), so the nap sits on the object instead of sliding with the screen. Tonal logic, colours,
// strength slider (uAmt) are unchanged. Screen-space fallback where depth is missing. Driver = surface_main.glsl.
uniform sampler2D uSrc;
uniform sampler2D uPass3;
uniform sampler2D uTex0;   // felt_fiber
uniform sampler2D uTex1;   // felt_wool
uniform vec2 uSize;
uniform float uRef;
uniform float uAmt;
uniform float uMatSize;   // Material Size: the driver scales SCELL (fibre repeat) by it; fuzz displacement scales here
#define LBF_MATSIZE
#define LBF_MS_LO 128.0
#define LBF_MS_HI 2048.0
varying vec2 vUv;
const vec2 SCELL = vec2(512.0, 512.0);   // one fibre-atlas repeat = 512 ref px at 1.0x
const float SREL = 0.0;
float fibre(vec2 p, float a, float scale, vec2 off) {
  float c = cos(a), s = sin(a);
  vec2 q = vec2(c * p.x + s * p.y, -s * p.x + c * p.y);
  return texture2D(uTex1, q / (512.0 * scale) + off, 0.5).r - 0.5;
}
vec3 look(vec2 pu, vec2 cuv, vec2 qq, float aa, out vec2 dh) {
  dh = vec2(0.0);
  float a = clamp(uAmt, 0.0, 2.0);
  float ns = 1.0 + 0.55 * (a - 1.0);
  vec2 ru = uRef / uSize;
  vec2 p = pu * 512.0;                 // ref-px-sized surface coordinate (legacy: vUv * uSize / uRef)
  vec2 fp = pu / 1.5;
  float e = smoothstep(0.10, 0.36, length(sobelLuma(uPass3, vUv, ru * 1.5)));
  float fine = smoothstep(0.35, 0.8, length(sobelLuma(uPass3, vUv, ru * 0.8)));
  vec2 n1 = vec2(texture2D(uTex0, fp).r, texture2D(uTex0, fp + vec2(0.37, 0.71)).r) - 0.5;
  vec2 n2 = vec2(texture2D(uTex0, fp * 1.7 + 0.2).r, texture2D(uTex0, fp * 1.7 + vec2(0.55, 0.13)).r) - 0.5;
  float amp = 5.0 * (0.6 + 0.4 * a) * (0.15 + e) * clamp(uMatSize, 0.35, 4.0);
  vec3 b = (texture2D(uPass3, vUv).rgb + texture2D(uPass3, vUv + n1 * ru * amp * 2.2).rgb + texture2D(uPass3, vUv + n2 * ru * amp * 2.2).rgb) / 3.0;
  float l = luma(b);
  float qd = (snoise(p * 0.006 + 5.3) * 0.5 + 0.5) * 3.0;
  float qi = floor(min(qd, 2.999)), qt = smoothstep(0.25, 0.75, qd - qi);
  float a0 = qi * 0.7853982 - 0.4, a1 = (qi + 1.0) * 0.7853982 - 0.4;
  float f1 = mix(fibre(p, a0, 4.0 * ns, vec2(0.0)), fibre(p, a1, 4.0 * ns, vec2(0.0)), qt);
  float f2 = mix(fibre(p, a0 + 0.9, 2.2 * ns, vec2(0.31, 0.62)), fibre(p, a1 + 0.9, 2.2 * ns, vec2(0.31, 0.62)), qt);
  float f = f1 * 0.75 + f2 * 0.45;
  float lq = mix(l, softQuant(l + f * 0.05, 6.0 - 1.5 * (a - 1.0), 0.35), clamp(0.5 + 0.25 * a, 0.0, 1.0));
  vec3 c = saturate3(relight(b, lq * 0.93 + 0.05), 0.95 + 0.05 * (a - 1.0));
  float bright = smoothstep(0.55, 0.9, l);
  float amt = 0.30 * (0.55 + 0.45 * a) * (1.0 - 0.7 * fine) * (1.0 - 0.7 * bright);
  c *= 1.0 + f * amt + min(f, 0.0) * 0.06 * (1.0 - bright);
  float w = a < 1.0 ? 0.4 + 0.6 * a : 1.0;
  return mix(texture2D(uSrc, vUv).rgb, clamp(c, 0.0, 1.0), w);
}
