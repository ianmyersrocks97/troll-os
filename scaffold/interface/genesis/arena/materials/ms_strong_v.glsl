// Material Size prefilter (replaces strong_v): second vertical cross-bilateral, scales with uMatSize (1.0x = strong_v exactly).
uniform sampler2D uSrc;
uniform sampler2D uPass2;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() { float k = clamp(uMatSize, 0.35, 4.0); gl_FragColor = bilatAxis(uPass2, uSrc, vUv, vec2(0.0, 2.0 * k / uSize.y), 0.15); }
