// Weave lane wash prefilter, pass 1 (0.5 scale): vertical cross-bilateral, guided by the sharp source.
uniform sampler2D uSrc;
uniform sampler2D uPass0;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() { float m = clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.5, 2.5); gl_FragColor = bilatAxis(uPass0, uSrc, vUv, vec2(0.0, 1.6 * m / uSize.y), 0.12); }
