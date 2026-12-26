// Material Size prefilter (replaces strong_h): second horizontal cross-bilateral, wider step, scales with uMatSize (1.0x = strong_h exactly).
uniform sampler2D uSrc;
uniform sampler2D uPass1;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() { float k = clamp(uMatSize, 0.35, 4.0); gl_FragColor = bilatAxis(uPass1, uSrc, vUv, vec2(2.0 * k / uSize.x, 0.0), 0.15); }
