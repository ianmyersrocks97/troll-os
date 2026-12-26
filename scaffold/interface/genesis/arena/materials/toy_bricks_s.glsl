#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Toy Bricks, surface variant (Phase 4). Same bricks / palette / studs as toy_bricks.glsl, but the cell grid lives on the surface (triplanar,
// gravity-aligned, see surface.glsl), seams are recessed and a modest normal relief (stud dome, seam groove) is lit from the upper left.
// Falls back to the screen-space grid where depth is missing / unsure. Single pass; driver = surface_main.glsl.
uniform sampler2D uSrc;
uniform vec2 uSize;
uniform float uRef;
uniform float uMatSize;   // Material Size: the surface driver scales SCELL by it
#define LBF_MATSIZE
varying vec2 vUv;
const vec2 SCELL = vec2(19.0, 19.0);   // legacy ref px per brick
const float SREL = 0.30;
vec3 pal(vec3 c) {
  vec3 best = vec3(0.93, 0.93, 0.90); float bd = 9.0;
#define PC(r, g, b) { vec3 k = vec3(r, g, b); vec3 e = c - k; float d = dot(e, e); if (d < bd) { bd = d; best = k; } }
  PC(0.93, 0.93, 0.90) PC(0.62, 0.63, 0.64) PC(0.27, 0.28, 0.30) PC(0.08, 0.08, 0.09)
  PC(0.80, 0.10, 0.12) PC(0.96, 0.46, 0.08) PC(0.98, 0.80, 0.10) PC(0.64, 0.78, 0.12)
  PC(0.10, 0.55, 0.22) PC(0.05, 0.30, 0.18) PC(0.10, 0.30, 0.75) PC(0.35, 0.65, 0.90)
  PC(0.45, 0.22, 0.60) PC(0.93, 0.45, 0.62) PC(0.82, 0.66, 0.42) PC(0.38, 0.22, 0.12)
  PC(0.58, 0.34, 0.22) PC(0.27, 0.16, 0.11) PC(0.93, 0.76, 0.62) PC(0.70, 0.43, 0.29) PC(0.80, 0.50, 0.36)
  return best;
}
// height of one brick in cell widths: stud dome up, seam groove down
float bh(vec2 f) {
  float edge = 0.5 - max(abs(f.x), abs(f.y));
  float dd = length(f) / 0.285;
  return (1.0 - smoothstep(0.89, 1.0, dd)) * 0.14 * sqrt(max(1.0 - dd * dd, 0.0)) - 0.07 * (1.0 - smoothstep(0.0, 0.07, edge));
}
vec3 look(vec2 p, vec2 cuv, vec2 q, float aa, out vec2 dh) {
  vec2 c = floor(p);
  vec2 f = p - c - 0.5;
  vec3 s = 0.28 * texture2D(uSrc, cuv).rgb + 0.18 * (texture2D(uSrc, cuv + vec2(q.x, q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, q.y)).rgb
         + texture2D(uSrc, cuv + vec2(q.x, -q.y)).rgb + texture2D(uSrc, cuv + vec2(-q.x, -q.y)).rgb);
  vec3 base = pal(saturate3((s - 0.5) * 1.12 + 0.5, 1.2) + (hash22(c + vec2(2.0, 6.0)).x - 0.5) * 0.05);
  vec2 L = normalize(vec2(-1.0, 1.0));
  vec2 a = abs(f);
  float edge = 0.5 - max(a.x, a.y);
  float rimB = 1.0 - smoothstep(0.0, 0.08, edge);
  float sideB = clamp((-f.x + f.y) * 1.5, -1.0, 1.0);
  vec3 col = base * (1.0 + 0.20 * rimB * sideB);
  float fd = 1.0 - smoothstep(0.2, 0.45, aa);          // detail fade when a cell is only a few px (grazing / far): no hairline moire
  col *= mix(1.0, 0.56 + 0.44 * smoothstep(0.0, 0.065, edge), fd);   // recessed seam: a touch darker + wider than the screen-space look
  float dd = length(f);
  float shadow = 1.0 - smoothstep(0.29, 0.36, length(f - vec2(0.06, -0.06)));
  col *= 1.0 - 0.34 * shadow;
  float stud = 1.0 - smoothstep(0.285 - aa, 0.285 + aa, dd);
  float wall = dot(normalize(f + 1e-4), L) * smoothstep(0.17, 0.285, dd);
  vec3 studCol = base * (1.07 + 0.30 * wall);
  float sp = 1.0 - smoothstep(0.0, 0.075, length(f - vec2(-0.085, 0.085)));
  studCol += 0.30 * sp * sp;
  col = mix(col, mix(base * 1.04, studCol, fd), stud);
  float e = 0.03, h0 = bh(f);
  dh = fd * vec2(bh(f + vec2(e, 0.0)) - h0, bh(f + vec2(0.0, e)) - h0) / e;
  return col;
}
