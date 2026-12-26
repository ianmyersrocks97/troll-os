// Knitted prefilter, pass 1 (0.25 scale): box average down one stitch height (32/28 of the width) of the horizontally averaged pass 0.
uniform sampler2D uPass0;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() {
  float h = clamp(28.0 * clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.25, 4.0), 3.5, 100.0) * (32.0 / 28.0) * (min(uSize.x, uSize.y) / 1080.0) / uSize.y;
  vec3 s = vec3(0.0);
  for (int k = 0; k < 6; k++) s += texture2D(uPass0, vUv + vec2(0.0, ((float(k) + 0.5) / 6.0 - 0.5) * h)).rgb;
  gl_FragColor = vec4(s / 6.0, 1.0);
}
