// Weave lane wash prefilter, pass 3 (0.5 scale): wider vertical cross-bilateral.
uniform sampler2D uSrc;
uniform sampler2D uPass2;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() { float m = clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.5, 2.5); gl_FragColor = bilatAxis(uPass2, uSrc, vUv, vec2(0.0, 2.8 * m / uSize.y), 0.17); }
