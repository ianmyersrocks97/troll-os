// Surface input library (Phase 4, docs/MATERIALS_CONTRACT.md section 5). GLSL ES 1.00, no derivatives, no extensions.
// Assembled as: precision + `#define LBF_SURFACE n` + common.glsl + THIS + pass.glsl + surface_main.glsl.
// LBF_SURFACE 1 = depth inputs bound (uDepth alpha = DepthCodec code, uK, uDepthSize, uUp, uZf). 0 = the same look in screen space (no depth uniforms exist).
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;   // camera-space positions and cell coordinates need fp32
#endif
#ifndef LBF_SURFACE
#define LBF_SURFACE 0
#endif

// depth decode: identical to DepthCodec.GLSL (a unit test compares the text). Meters, or -1.0 when invalid.
float lbfDepth(float a) {
  float c = floor(a * 255.0 + 0.5);
  if (c < 0.5 || c > 254.5) return -1.0;
  float inv = 0.125 + (c - 1.0) / 253.0 * (4.0 - 0.125);
  return 1.0 / inv;
}

#if LBF_SURFACE
uniform sampler2D uDepth;   // held pose, alpha = depth code (unit 9, never shared with a pass or texture)
uniform vec4 uK;            // fx, fy, cx, cy in px of the held pose, GL bottom-left origin
uniform vec2 uDepthSize;    // held pose size in px
uniform vec3 uUp;           // world up in the camera frame (unit)
uniform float uZf;          // focus depth (m): the pattern scale equals the legacy screen scale at this depth

vec3 gP;                    // camera-space position of this pixel (OpenGL camera: x right, y up, -z forward)
vec3 gN;                    // unit surface normal, facing the camera
float gZ;                   // metres, 0 when invalid
float gConf;                // 0..1: depth valid, no edge, not grazing
vec3 gX0; vec3 gY0; vec3 gZ0;   // gravity-aligned frame: Y0 = up, X0 = horizontal right, Z0 = horizontal toward the camera
int gK1; int gK2; float gBlend; // dominant / second projection (0: X0,Y0  1: Z0,Y0  2: X0,Z0) and the weight of the second

float sDepth(vec2 uv) { return lbfDepth(texture2D(uDepth, uv).a); }
vec3 sPos(vec2 uv, float z) { return vec3((uv.x * uDepthSize.x - uK.z) / uK.x * z, (uv.y * uDepthSize.y - uK.w) / uK.y * z, -z); }

// Fills the globals. [rf] = pass uRef (output short edge / 1080). Normals come from neighbouring unprojected depth only where it is valid
// and smooth (jump tolerance follows the tilt a real surface can have + one 8-bit code step), else gConf = 0 and the caller uses screen space.
void sInit(vec2 uv, float rf) {
  float z0 = sDepth(uv);
  gConf = 0.0; gBlend = 0.0; gK1 = 0; gK2 = 1; gN = vec3(0.0, 0.0, 1.0); gZ = max(z0, 0.0);
  gP = sPos(uv, max(z0, 0.05));
  vec3 Y0 = uUp; float yl = length(Y0);
  Y0 = yl < 0.5 ? vec3(0.0, 1.0, 0.0) : Y0 / yl;
  vec3 X0 = vec3(1.0, 0.0, 0.0) - Y0 * Y0.x;
  float xl = length(X0);
  X0 = xl < 0.1 ? vec3(1.0, 0.0, 0.0) : X0 / xl;   // phone pointing straight up / down: camera right
  gX0 = X0; gY0 = Y0; gZ0 = cross(X0, Y0);
  if (z0 < 0.0) return;
  float r = max(3.0, 7.0 * rf);                     // stencil radius, px
  vec2 ex = vec2(r / uDepthSize.x, 0.0), ey = vec2(0.0, r / uDepthSize.y);
  float zl = sDepth(uv - ex), zr = sDepth(uv + ex), zd = sDepth(uv - ey), zu = sDepth(uv + ey);
  float tol = 7.0 * r * z0 / uK.x + 0.03 * z0 * z0;   // 2r span at ~74 deg tilt + two code steps
  float ok = 1.0;
  vec3 dx = vec3(0.0); vec3 dy = vec3(0.0);
  if (zl > 0.0 && zr > 0.0 && abs(zr - zl) < tol) dx = sPos(uv + ex, zr) - sPos(uv - ex, zl);
  else if (zr > 0.0 && abs(zr - z0) < 0.5 * tol) dx = (sPos(uv + ex, zr) - gP) * 2.0;
  else if (zl > 0.0 && abs(zl - z0) < 0.5 * tol) dx = (gP - sPos(uv - ex, zl)) * 2.0;
  else ok = 0.0;
  if (zd > 0.0 && zu > 0.0 && abs(zu - zd) < tol) dy = sPos(uv + ey, zu) - sPos(uv - ey, zd);
  else if (zu > 0.0 && abs(zu - z0) < 0.5 * tol) dy = (sPos(uv + ey, zu) - gP) * 2.0;
  else if (zd > 0.0 && abs(zd - z0) < 0.5 * tol) dy = (gP - sPos(uv - ey, zd)) * 2.0;
  else ok = 0.0;
  if (ok < 0.5) return;
  vec3 n = cross(dx, dy);
  float nl = length(n);
  if (nl < 1e-8) return;
  n /= nl;
  if (n.z < 0.0) n = -n;
  float ndv = dot(n, normalize(-gP));
  gConf = smoothstep(0.12, 0.35, ndv);
  gN = n;
  // normalised triplanar weights pow(|N|, sharpness) + eps; projection k is the plane whose normal axis is Z0 (0), X0 (1), Y0 (2)
  vec3 wv = pow(abs(vec3(dot(n, gZ0), dot(n, X0), dot(n, Y0))) + 1e-3, vec3(4.0));
  float a = wv.x, b = wv.y, c = wv.z, w2 = 0.0, top = a;
  if (a >= b && a >= c) { gK1 = 0; gK2 = b >= c ? 1 : 2; w2 = max(b, c); top = a; }
  else if (b >= c) { gK1 = 1; gK2 = a >= c ? 0 : 2; w2 = max(a, c); top = b; }
  else { gK1 = 2; gK2 = a >= b ? 0 : 1; w2 = max(a, b); top = c; }
  gBlend = 0.5 * smoothstep(0.25, 0.5, w2 / (top + w2));
}

void sAxes(int k, out vec3 A, out vec3 B) {
  if (k == 0) { A = gX0; B = gY0; }
  else if (k == 1) { A = gZ0; B = gY0; }
  else { A = gX0; B = gZ0; }
}

// World size (m) of a pattern cell whose legacy size is [cellRefPx] ref px. Equals the legacy on-screen size at the focus depth uZf; beyond
// x0.5 / x2.5 of the legacy size it follows the screen (no moire far away, no giant cells close up) because the clamp is proportional to z.
float sCellWorld(float cellRefPx, float rf) {
  float px = cellRefPx * rf;
  float zf = clamp(uZf > 0.0 ? uZf : 1.5, 0.6, 3.5);
  return clamp(px * zf, 0.5 * px * gZ, 2.5 * px * gZ) / uK.x;
}

// Screen uv of the centre of the cell at [dcell] cells from this pixel's own position (moving inside projection plane A,B).
vec2 sCellUv(vec3 A, vec3 B, vec2 cs, vec2 dcell) {
  vec3 Pc = gP + A * (dcell.x * cs.x) + B * (dcell.y * cs.y);
  float z = max(-Pc.z, 0.05);
  return clamp(vec2(Pc.x / z * uK.x + uK.z, Pc.y / z * uK.y + uK.w) / uDepthSize, 0.0, 1.0);
}

// One pixel in cell units of the projection (antialiasing width): grows with foreshortening.
float sFoot(vec3 A, vec3 B, vec2 cs) {
  return (gZ / uK.x) / cs.x / max(abs(dot(gN, cross(A, B))), 0.35);
}
#endif
