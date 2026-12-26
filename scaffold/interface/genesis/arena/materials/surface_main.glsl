// Phase 4 driver, appended AFTER the pass. The pass declares uSize, uRef, vUv and provides
//   const vec2 SCELL;  // legacy cell size, ref px (x, y)
//   const float SREL;  // relief strength (0 = none)
//   vec3 look(vec2 p, vec2 cuv, vec2 q, float aa, out vec2 dh);
// p = pattern coordinate in cells, cuv = screen uv of this cell's centre (colour sampling), q = 0.3 cell in uv, aa = one pixel in cell units,
// dh = height gradient of the pattern (height in cell widths per cell) for the normal relief.
// Material Size (LB 0.16.0): a pass that declares `uniform float uMatSize;` and `#define LBF_MATSIZE` (optionally LBF_MS_LO / LBF_MS_HI = allowed cell
// range in ref px, default 3..140) gets its pattern cell scaled by it, in screen space AND on the surface. Passes that do not opt in are untouched.
#ifdef LBF_MATSIZE
#ifndef LBF_MS_LO
#define LBF_MS_LO 3.0
#endif
#ifndef LBF_MS_HI
#define LBF_MS_HI 140.0
#endif
float msScale() { return msz(uMatSize, SCELL.x, LBF_MS_LO, LBF_MS_HI); }
#else
float msScale() { return 1.0; }
#endif
const vec3 S_LIGHT = vec3(-0.5014, 0.6217, 0.6017);   // upper left, toward the camera (same side as the baked bevels)

float sRelief(vec3 N, vec3 A, vec3 B, vec2 dh) {
  dh.y *= SCELL.x / SCELL.y;
  vec3 Nd = normalize(N - (A * dh.x + B * dh.y));
  return 1.0 + SREL * (dot(Nd, S_LIGHT) - dot(N, S_LIGHT));
}

vec3 shadeScreen() {
  vec2 cellPx = SCELL * uRef * msScale();
  vec2 grid = uSize / cellPx;
  vec2 p = vUv * grid;
  vec2 cuv = clamp((floor(p) + 0.5) / grid, 0.0, 1.0);
  vec2 dh = vec2(0.0);
  vec3 c = look(p, cuv, 0.3 / grid, 0.8 / cellPx.x, dh);
  return c * sRelief(vec3(0.0, 0.0, 1.0), vec3(1.0, 0.0, 0.0), vec3(0.0, 1.0, 0.0), dh);
}

#if LBF_SURFACE
vec3 shadeSurf(int k) {
  vec3 A; vec3 B;
  sAxes(k, A, B);
  float s = sCellWorld(SCELL.x * msScale(), uRef);
  vec2 cs = s * vec2(1.0, SCELL.y / SCELL.x);
  vec2 p = vec2(dot(gP, A), dot(gP, B)) / cs;
  vec2 cuv = sCellUv(A, B, cs, floor(p) + 0.5 - p);
  vec2 q = 0.3 * cs * uK.xy / (max(gZ, 0.1) * uDepthSize);
  vec2 dh = vec2(0.0);
  vec3 c = look(p, cuv, q, clamp(0.8 * sFoot(A, B, cs), 0.003, 0.3), dh);
  return c * sRelief(gN, A, B, dh);
}
#endif

void main() {
  vec3 col;
#if LBF_SURFACE
  sInit(vUv, uRef);
  if (gConf < 0.02) col = shadeScreen();
  else {
    vec3 a = shadeSurf(gK1);
    if (gBlend > 0.002) a = mix(a, shadeSurf(gK2), gBlend);
    col = gConf > 0.98 ? a : mix(shadeScreen(), a, gConf);   // low confidence fades to the legacy screen-space mapping
  }
#else
  col = shadeScreen();
#endif
  gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}
