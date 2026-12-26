// Material Size prefilter (replaces base_v): vertical cross-bilateral guided by the sharp source, tap step scales with uMatSize (1.0x = base_v exactly).
uniform sampler2D uSrc;
uniform sampler2D uPass0;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() { float k = clamp(uMatSize, 0.35, 4.0); gl_FragColor = bilatAxis(uPass0, uSrc, vUv, vec2(0.0, 1.3 * k / uSize.y), 0.11); }
