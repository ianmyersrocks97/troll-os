// Knitted prefilter, pass 0 (0.25 scale): box average of the source across one stitch width, so one colour per stitch is a true area average.
// Stitch width = 28 ref px * uMatSize (clamped like knit.glsl). One ref px in uv = min(uSize)/1080/uSize (uRef is pass-relative in the app but output-relative in the harness, so it is not used in scaled passes).
uniform sampler2D uSrc;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() {
  float w = clamp(28.0 * clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.25, 4.0), 3.5, 100.0) * (min(uSize.x, uSize.y) / 1080.0) / uSize.x;
  vec3 s = vec3(0.0);
  for (int k = 0; k < 6; k++) s += texture2D(uSrc, vUv + vec2(((float(k) + 0.5) / 6.0 - 0.5) * w, 0.0)).rgb;
  gl_FragColor = vec4(s / 6.0, 1.0);
}
