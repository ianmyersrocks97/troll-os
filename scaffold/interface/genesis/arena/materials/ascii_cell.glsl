#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;   // pixel coordinates up to ~2000 need fp32
#endif
// Digital Mosaic pass A (grid pass, one texel per character cell): area-average RGB of the held pose over the cell, saturation x1.1.
// 4x4 constant-bounded bilinear taps spread over the cell (each tap already averages 2x2 texels). Cell rows count from the bottom (uv y-up).
uniform sampler2D uSrc;
uniform vec2 uTexel;   // 1/held pose size
uniform vec2 uCell;    // cell size in held-pose px
uniform vec2 uGrid;    // cell counts
varying vec2 vUv;
void main() {
  vec2 c = floor(vUv * uGrid);
  vec2 o = c * uCell;
  vec3 acc = vec3(0.0);
  for (int j = 0; j < 4; j++) {
    for (int i = 0; i < 4; i++) {
      vec2 p = o + (vec2(float(i), float(j)) + 0.5) * 0.25 * uCell;
      acc += texture2D(uSrc, p * uTexel).rgb;
    }
  }
  vec3 rgb = acc * (1.0 / 16.0);
  gl_FragColor = vec4(clamp(saturate3(rgb, 1.1), 0.0, 1.0), 1.0);
}
