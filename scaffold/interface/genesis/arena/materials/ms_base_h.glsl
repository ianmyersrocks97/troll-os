// Material Size prefilter (replaces base_h for looks whose regions follow Size): horizontal cross-bilateral flatten, 7 taps, tap step scales with uMatSize
// (1.0x = base_h exactly). Big size = wider footprint = bigger flat regions, small size = more source detail survives. Constant cost.
uniform sampler2D uSrc;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() { float k = clamp(uMatSize, 0.35, 4.0); gl_FragColor = bilatAxis(uSrc, uSrc, vUv, vec2(1.3 * k / uSize.x, 0.0), 0.11); }
