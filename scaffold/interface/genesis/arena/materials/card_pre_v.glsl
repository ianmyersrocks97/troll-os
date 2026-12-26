// Cardboard prefilter, pass 1 (0.25 scale): average of the flute-averaged colour over one paper patch (7 flute widths tall), so every patch has ONE colour.
uniform sampler2D uPass0;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() {
  float h = 7.0 * clamp(20.0 * clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.25, 4.0), 3.5, 90.0) * (min(uSize.x, uSize.y) / 1080.0) / uSize.y;
  vec3 s = vec3(0.0);
  for (int k = 0; k < 6; k++) s += texture2D(uPass0, vUv + vec2(0.0, ((float(k) + 0.5) / 6.0 - 0.5) * h)).rgb;
  gl_FragColor = vec4(s / 6.0, 1.0);
}
