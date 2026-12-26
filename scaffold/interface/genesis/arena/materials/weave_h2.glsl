// Weave lane wash prefilter, pass 2 (0.5 scale): wider horizontal cross-bilateral over the previous result (broad pigment regions).
uniform sampler2D uSrc;
uniform sampler2D uPass1;
uniform vec2 uSize;
uniform float uMatSize;
varying vec2 vUv;
void main() { float m = clamp(uMatSize <= 0.0 ? 1.0 : uMatSize, 0.5, 2.5); gl_FragColor = bilatAxis(uPass1, uSrc, vUv, vec2(2.8 * m / uSize.x, 0.0), 0.17); }
