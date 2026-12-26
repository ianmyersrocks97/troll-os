#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;   // screen-space tile/grid coordinates need fp32 (mediump = fp16 on most phones)
#endif
// Claymation (round 3, "push"): stop-motion plasticine. Big flattened colour masses (strong bilateral base, then luma soft-quantised
// into a few tone plateaus, bolder chroma), a sculpted height field (broad lumps + thumb-print dents with a raised rim + tool-drag
// streaks, all procedural, static, frame anchored) lit from the upper left with a diffuse term and a small waxy specular on the
// raised bumps, pressed-in dark creases along contours, and clay micro grain. Detail masks (edges, fine detail) calm the relief so
// eyes, mouth and teeth stay readable. White stays pale cream clay.
// uAmt 0..2 (1 = default): relief, creases, plateau count/strength, chroma and the blend toward the photo all scale with it.
uniform sampler2D uSrc;
uniform sampler2D uPass3;
uniform sampler2D uTex0;   // clay_micro
uniform vec2 uSize;
uniform float uRef;
uniform float uAmt;
uniform float uMatSize;   // Material Size: clay patch (ms_base/ms_strong prefilter) + sculpt feature size
varying vec2 vUv;
// thumb-print dents on a jittered grid, 2x2 nearest cells only (marks are smaller than a cell). Returns height (dent < 0, rim > 0).
float dents(vec2 p, float S, float seed) {
  vec2 g = p / S, ci = floor(g), f = g - ci;
  vec2 o = vec2(f.x > 0.5 ? 1.0 : -1.0, f.y > 0.5 ? 1.0 : -1.0);
  float h = 0.0;
  for (int iy = 0; iy < 2; iy++) {
    for (int ix = 0; ix < 2; ix++) {
      vec2 cell = ci + vec2(float(ix) * o.x, float(iy) * o.y);
      vec2 h1 = hash22(cell + seed), h2 = hash22(cell + seed + 7.7);
      vec2 d = (g - (cell + 0.5 + (h1 - 0.5) * 0.3)) * S;
      float an = h2.x * 3.14159, ca = cos(an), sa = sin(an);
      vec2 q = vec2(ca * d.x + sa * d.y, -sa * d.x + ca * d.y) / (S * 0.3 * vec2(1.0, 1.0 / (1.4 + h2.y * 1.0)));
      float r2 = dot(q, q), r = sqrt(r2);
      float dn = 1.0 - smoothstep(0.0, 1.0, r);
      float rim = exp(-pow((r - 1.1) * 3.0, 2.0)) * 0.15;
      h += (-dn * dn + rim) * step(0.55, h1.y);
    }
  }
  return h;
}
// sculpted height in ref-px space
float sculpt(vec2 p) {
  float lm = snoise(p * 0.0075 + 3.1) * 1.3 + snoise(p * 0.019 + 11.7) * 0.4;
  float th = dents(p, 190.0, 1.0) * 1.0 + dents(p + 41.0, 90.0, 5.0) * 0.3;
  vec2 pr = vec2(0.8 * p.x + 0.6 * p.y, -0.6 * p.x + 0.8 * p.y);        // tool drags: long streaks along ~37 deg, in patches
  float st = snoise(vec2(pr.x * 0.0035, pr.y * 0.016) + 9.1) * smoothstep(-0.1, 0.5, snoise(p * 0.004 + 2.2));
  return lm + th + st * 0.35;
}
void main() {
  float a = clamp(uAmt, 0.0, 2.0);
  float k = clamp(uMatSize, 0.35, 4.0);
  vec2 ru = uRef / uSize;
  vec2 p = vUv * uSize / uRef / k;   // sculpt space: dents, lumps and tool drags grow with Size
  vec3 photo = texture2D(uSrc, vUv).rgb;
  vec3 b = (texture2D(uPass3, vUv).rgb * 2.0 + texture2D(uPass3, vUv + ru * vec2(4.0, 0.0) * k).rgb + texture2D(uPass3, vUv + ru * vec2(-4.0, 0.0) * k).rgb
    + texture2D(uPass3, vUv + ru * vec2(0.0, 4.0) * k).rgb + texture2D(uPass3, vUv + ru * vec2(0.0, -4.0) * k).rgb) / 6.0;   // wider flatten: kills fabric speckle
  float l = luma(b);
  float e = smoothstep(0.06, 0.28, length(sobelLuma(uPass3, vUv, ru * 1.5)));
  float fine = smoothstep(0.15, 0.55, length(sobelLuma(uPass3, vUv, ru * 0.8)));
  float calm = (1.0 - 0.75 * e) * (1.0 - 0.6 * fine);    // relief is quieter on contours and fine detail

  // flat colour masses: soft plateaus in tone (fewer, flatter at high strength), chroma kept and pushed
  float qn = 7.0 - 1.5 * a;
  float lq = mix(l, softQuant(l, qn, 0.24), clamp(0.45 + 0.40 * a, 0.0, 1.0));
  float kw = 0.74;                                          // keep whites light clay, not grey
  lq = lq < kw ? lq : kw + (1.0 - kw) * 0.95 * tanh1((lq - kw) / (1.0 - kw));
  vec3 c = saturate3(relight(b, lq * 0.98 + 0.02), 1.08 + 0.14 * a);
  c = clamp(c + (c - vec3(luma(c))) * 0.05 * a, 0.0, 1.0);

  // pressed-in creases: centre darker than a ring 9 ref px out => deeper, richer shade (plasticine shadow colour, not just black)
  float ring = 0.0;
  ring += luma(texture2D(uPass3, vUv + ru * vec2(9.0, 0.0) * k).rgb);
  ring += luma(texture2D(uPass3, vUv + ru * vec2(-9.0, 0.0) * k).rgb);
  ring += luma(texture2D(uPass3, vUv + ru * vec2(0.0, 9.0) * k).rgb);
  ring += luma(texture2D(uPass3, vUv + ru * vec2(0.0, -9.0) * k).rgb);
  ring += luma(texture2D(uPass3, vUv + ru * vec2(6.5, 6.5) * k).rgb);
  ring += luma(texture2D(uPass3, vUv + ru * vec2(-6.5, -6.5) * k).rgb);
  ring += luma(texture2D(uPass3, vUv + ru * vec2(6.5, -6.5) * k).rgb);
  ring += luma(texture2D(uPass3, vUv + ru * vec2(-6.5, 6.5) * k).rgb);
  float cav = clamp((ring / 8.0 - l) * 2.6, 0.0, 0.5);
  float crease = smoothstep(0.02, 0.26, cav) * (0.35 + 0.35 * a);
  c = mix(c, c * c * vec3(0.93, 0.9, 0.97), crease);
  // soft form light from the smoothed image, upper left
  float dirl = luma(texture2D(uPass3, vUv + ru * vec2(-6.0, 6.0) * k).rgb) - luma(texture2D(uPass3, vUv + ru * vec2(6.0, -6.0) * k).rgb);
  c *= 1.0 + clamp(dirl * 0.5, -0.1, 0.1) * (0.5 + 0.5 * a);

  // sculpted surface: normal from the height field, light from the upper left
  float R = 0.35 + 0.65 * a;
  float dd = 2.0;
  float h0 = sculpt(p);
  vec2 gr = vec2(sculpt(p + vec2(dd, 0.0)) - h0, sculpt(p + vec2(0.0, dd)) - h0) / dd;
  vec3 n = normalize(vec3(-gr * 4.5 * R * k, 1.0));
  vec3 L = normalize(vec3(-0.55, 0.6, 0.58));
  float dif = dot(n, L) - L.z;
  c *= 1.0 + dif * 0.65 * (0.3 + 0.7 * calm);
  float sp = pow(max(dot(n, normalize(L + vec3(0.0, 0.0, 1.0))), 0.0), 26.0);   // waxy sheen on raised bumps
  c += vec3(1.0, 0.96, 0.88) * sp * 0.20 * R * calm * smoothstep(-0.4, 0.8, h0);
  // grain: fine pores and a broader tool-skin texture
  float micro = texture2D(uTex0, vUv * uSize / (512.0 * uRef * 0.7)).r - 0.5;
  float tool = texture2D(uTex0, vUv * uSize / (512.0 * uRef * 2.5 * k) + vec2(0.29, 0.61)).r - 0.5;
  c *= 1.0 + (micro * 0.05 + tool * 0.07) * R * calm;
  // pale clay cast on the lights
  c = mix(c, c * vec3(1.0, 0.965, 0.90), smoothstep(0.65, 1.0, l) * 0.7);

  c = clamp(c, 0.0, 1.0);
  float w = a < 1.0 ? 0.35 + 0.65 * a : 1.0;               // light touch below 1: stays close to the photo
  gl_FragColor = vec4(mix(photo, c, w), 1.0);
}
