// Weave lane (LB 0.16) wash prefilter, pass 0 (0.5 scale): horizontal cross-bilateral flatten. Tap spacing follows uMatSize (1 = authored; 0 = unset = 1).
uniform sampler2D uSrc;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() { float m = clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.5, 2.5); gl_FragColor = bilatAxis(uSrc, uSrc, vUv, vec2(1.6 * m / uSize.x, 0.0), 0.12); }
