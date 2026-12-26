#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Corrugated cardboard (LB 0.16 material synthesis). Same identity as before (exposed flutes, kraft paper, gravity-aligned ribs) but built from the
// medium: the picture is cut into paper PATCHES (flute width x 7 flutes tall, staggered per flute); each patch takes ONE tone (area average from
// card_pre_h / card_pre_v, luma stepped into a few board tones, a fraction of the hue kept as tinted kraft), so no photograph survives. Each flute is a sine
// wave: lit slope, shadowed slope, gently darker valley; patch breaks are layered paper edges (bright lip over a contact shadow). Fibrous paper: streaks
// along the flute plus specks. DUAL shader: surface (triplanar) when depth is live, screen space otherwise. uMatSize scales flute width and patch size (20 ref px authored, 3.5..90).
uniform sampler2D uPass1;
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;
varying vec2 vUv;
#define CFLUTE clamp(20.0 * clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.25, 4.0), 3.5, 90.0)
const vec2 SCELL_BASE = vec2(1.0);   // unit lives in the define below (uMatSize scaled)
#define SCELL vec2(CFLUTE, CFLUTE)   // one flute; patch = 7 cells tall
const float SREL = 0.35;
vec3 patchTone(vec2 cuv, vec2 cstep, float dy, float id) {
  vec3 s = texture2D(uPass1, clamp(cuv + vec2(0.0, dy * cstep.y), 0.0, 1.0)).rgb;
  float l = clamp(luma(s), 0.0, 1.0);
  float lq = mix(l, softQuant(l, 7.0, 0.25), 0.7);                       // a few board tones
  vec3 kraft = mix(vec3(0.76, 0.58, 0.37), saturate3(s, 1.1), 0.42);     // tinted kraft: source hue partly kept
  return relight(kraft, 0.16 + 0.80 * pow(lq, 0.8)) * (0.93 + 0.14 * hash21(vec2(id, 5.1)));
}
vec3 look(vec2 p, vec2 cuv, vec2 q, float aa, out vec2 dh) {
  float fd = 1.0 - smoothstep(0.2, 0.45, aa);
  float fi = floor(p.x), fx = p.x - fi;
  float off = hash21(vec2(fi, 9.3));
  vec2 cstep = q / 0.3;
  float yy = p.y / 7.0 + off;
  float pj = floor(yy), fy = yy - pj;                                    // patch row and position in it (0..1)
  float pid = fi * 31.0 + pj;
  float yc = (pj + 0.5 - off) * 7.0 - (floor(p.y) + 0.5);               // patch centre relative to this cell, cells
  vec3 s = patchTone(cuv, cstep, yc, pid);
  float w = 6.28318 * fx;
  float slope = -sin(w);                                                 // d(height)/dx sign, height = (1 - cos) / 2
  float rib = 0.5 - 0.5 * cos(w);
  float light = 0.80 + 0.46 * slope * fd + 0.10 * (rib - 0.5);          // lit left slope, shadowed right slope
  light *= mix(1.0, 0.86 + 0.14 * smoothstep(0.0, 0.25, rib), fd);      // valley a touch darker, no black gap (not corduroy)
  vec3 col = s * light;
  // layered paper edge: shadow just under the patch break, bright lip on it
  float fyPx = fy * 7.0;                                                  // cells
  float lip = (1.0 - smoothstep(0.0, 0.10 + 0.2 * (1.0 - fd), fyPx)) * fd;
  float shd = (1.0 - smoothstep(0.0, 0.55, 7.0 - fyPx)) * fd;           // under the top edge of the next patch (patches stack upward)
  col *= 1.0 - 0.28 * shd;
  col = mix(col, col * 1.22 + 0.04, lip * 0.55);
  float fib = snoise(vec2(p.x * 13.0, p.y * 1.1)) * 0.05 + snoise(vec2(p.x * 31.0, p.y * 2.7)) * 0.03;
  float speck = step(0.93, hash21(floor(p * vec2(22.0, 17.0)) + pj)) * 0.09;
  col *= 1.0 + fd * (fib - speck);
  dh = fd * vec2(0.5 * sin(w), 0.0);
  return col;
}
