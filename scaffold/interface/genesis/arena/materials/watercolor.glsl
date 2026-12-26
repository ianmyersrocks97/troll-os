#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;   // screen-space tile/grid coordinates need fp32 (mediump = fp16 on most phones)
#endif
// Watercolor (LB 0.16 material synthesis). The picture is rebuilt as pigment washes, not the photo plus paper squiggles:
//   passes 0-3 (weave_h1/v1/h2/v2, 0.5 scale): two rounds of edge-aware smoothing = broad regions that keep only the big edges;
//   this pass: wobbled wash sample -> soft level/hue quantisation into pigment regions -> region-keyed pigment density noise ->
//   edge-wash (pigment pools and darkens + a little bleed on the dark side of every boundary) -> blooms with back-run rims ->
//   unpainted paper where the scene is bright -> subtle tooth granulation (separate from film grain).
// The sharp source is only read at strength < 1 (uAmt lerp). uMatSize (1 = authored) scales wash footprint, wobble and pigment region size.
uniform sampler2D uSrc;
uniform sampler2D uPass3;
uniform sampler2D uTex0;   // paper_tooth
uniform vec2 uSize;
uniform float uRef;
uniform float uAmt;   // 0..2, 1 = default: wetter warp + blooms, edge pooling, granulation, pastel wash
uniform float uMatSize;
varying vec2 vUv;
void main() {
  float a = clamp(uAmt, 0.0, 2.0);
  float S = clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.25, 4.0);
  vec2 ru = uRef / uSize;
  vec2 p = vUv * uSize / uRef;                                   // ref-px space, resolution independent
  float e0 = length(sobelLuma(uPass3, vUv, ru * 2.0 * min(S, 2.0)));
  float keep = 1.0 - smoothstep(0.14, 0.42, e0) * 0.9;           // strong edges stay where the picture has them
  vec2 w = vec2(snoise(p * 0.016 / S), snoise(p * 0.016 / S + 17.3)) * (3.0 + 2.5 * a) * S * ru * keep;
  vec3 b = texture2D(uPass3, vUv + w).rgb;
  float l = luma(b);
  // pigment regions: soft tonal steps with the hue kept, then a coarse per-channel step so neighbouring washes differ in tint
  float lq = softQuant(l, 7.0, 0.32);
  vec3 c = relight(b, mix(l, lq, 0.7));
  c = mix(c, vec3(softQuant(c.r, 9.0, 0.3), softQuant(c.g, 9.0, 0.3), softQuant(c.b, 9.0, 0.3)), 0.4);
  c = saturate3(c, 0.9 + 0.1 * a);
  // pigment density wanders per region (noise offset keyed by the tonal level) + mid-scale granulation that is soft, never per pixel
  float key = floor(lq * 6.0 + 0.5);
  float dens = snoise(p * 0.017 / S + key * 3.7) * 0.6 + snoise(p * 0.035 / S + key * 1.3) * 0.25;
  c *= 1.0 + 0.13 * dens * (0.6 + 0.4 * a);
  // edge wash: pigment concentrates on the dark side of a boundary (centre darker than the ring around it), deeper and more saturated
  float rr = 5.0 * min(S, 2.5);
  float ring = 0.0;
  vec3 rc = vec3(0.0);
  vec3 t0 = texture2D(uPass3, vUv + w + ru * vec2(rr, 0.0)).rgb;
  vec3 t1 = texture2D(uPass3, vUv + w + ru * vec2(-rr, 0.0)).rgb;
  vec3 t2 = texture2D(uPass3, vUv + w + ru * vec2(0.0, rr)).rgb;
  vec3 t3 = texture2D(uPass3, vUv + w + ru * vec2(0.0, -rr)).rgb;
  rc = (t0 + t1 + t2 + t3) * 0.25;
  ring = luma(rc);
  float pool = smoothstep(0.015, 0.2, ring - l);
  float ed = smoothstep(0.04, 0.3, e0);
  c = mix(c, c * c * 1.15, clamp(pool * (0.55 + 0.35 * a), 0.0, 1.0));
  c *= 1.0 - 0.12 * ed * (0.5 + 0.5 * a);
  // bleed: on the light side of a boundary the neighbouring pigment diffuses in
  c = mix(c, mix(c, rc, 0.45), (1.0 - pool) * ed * 0.8);
  // wet blooms: broad blotches with a darker back-run rim (cauliflower edge), stronger when wetter
  float bn = snoise(p * 0.0045 / S + 9.9) + 0.5 * snoise(p * 0.011 / S + 3.3);
  float rimb = 1.0 - smoothstep(0.0, 0.10, abs(bn - 0.2));
  float bl = smoothstep(0.2, 0.9, bn);
  float wetk = (0.35 + max(a - 0.6, 0.0)) * keep;
  c *= 1.0 - 0.14 * wetk * rimb;
  c = mix(c, mix(c, vec3(1.0), 0.3), bl * 0.3 * wetk);
  // paper: bright scene areas stay unpainted paper, pigment never quite reaches full strength; tooth shows in pigment, not paper
  vec3 paper = vec3(0.985, 0.972, 0.945);
  float cover = 1.0 - smoothstep(0.80, 0.97, l);
  c = mix(c, vec3(1.0), 0.1 + 0.12 * max(a - 1.0, 0.0));
  float t = texture2D(uTex0, vUv * uSize / (512.0 * uRef * 1.7)).r - 0.5;
  c *= 1.0 + t * 0.16 * (0.5 + 0.5 * a) * (1.0 - 0.45 * l) * cover;
  c = mix(paper * (1.0 + t * 0.012), c, 0.12 + 0.88 * cover);
  float wgt = a < 1.0 ? 0.4 + 0.6 * a : 1.0;
  gl_FragColor = vec4(mix(texture2D(uSrc, vUv).rgb, clamp(c, 0.0, 1.0), wgt), 1.0);
}
