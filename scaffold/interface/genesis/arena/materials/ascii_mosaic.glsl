#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#endif
// Digital Mosaic pass C (full size): composite = mix(bg, fg, glyph mask). Cell metadata is read at exact texel centres; the glyph mask comes
// from the atlas (uTex0 = textures/atlas_ascii.png, LINEAR, no mips). Blank cells draw background only. No glow, no overlay text.
uniform sampler2D uPass0;   // cell average RGB
uniform sampler2D uPass1;   // fg rgb + glyph id in alpha
uniform sampler2D uTex0;    // glyph atlas (R = ink), row 0 at the top of the PNG
uniform vec2 uCell;
uniform vec2 uGrid;
varying vec2 vUv;
const float BG_TINT = 0.05;
// atlas layout, must equal tools/materials/ascii_atlas.json (checked by tools/materials/ascii_ref.py)
const float ATLAS = 256.0;
const vec2 ATLAS_CELL = vec2(24.0, 36.0);
const float COLS = 10.0;
const float GUT = 1.0;
void main() {
  vec2 p = gl_FragCoord.xy / uCell;                 // y-up pixel position in cell units
  vec2 c = min(floor(p), uGrid - 1.0);
  vec2 f = clamp(p - c, 0.0, 1.0);
  vec2 uv = (c + 0.5) / uGrid;
  vec4 meta = texture2D(uPass1, uv);
  vec3 bg = texture2D(uPass0, uv).rgb * BG_TINT;
  float id = floor(meta.a * 255.0 + 0.5);
  float mask = 0.0;
  if (id > 0.5) {
    float row = floor((id + 0.5) / COLS);
    float col = id - row * COLS;
    // 2x2 taps over this pixel's footprint: the atlas glyph is 4x bigger than a 5x8 px cell and has no mips, a single tap would alias
    vec2 o = vec2(col, row) * ATLAS_CELL + GUT;
    vec2 q = 0.25 / uCell;
    vec2 a = clamp(f + vec2(-q.x, q.y), 0.0, 1.0), b = clamp(f + vec2(q.x, q.y), 0.0, 1.0);
    vec2 d = clamp(f + vec2(-q.x, -q.y), 0.0, 1.0), e = clamp(f + vec2(q.x, -q.y), 0.0, 1.0);
    vec2 k = vec2(1.0, -1.0) * (ATLAS_CELL - 2.0 * GUT);   // y flips: atlas rows run top-down, uv runs bottom-up
    vec2 base = o + vec2(0.0, ATLAS_CELL.y - 2.0 * GUT);
    mask = 0.25 * (texture2D(uTex0, (base + a * k) / ATLAS).r + texture2D(uTex0, (base + b * k) / ATLAS).r
                 + texture2D(uTex0, (base + d * k) / ATLAS).r + texture2D(uTex0, (base + e * k) / ATLAS).r);
  }
  gl_FragColor = vec4(mix(bg, meta.rgb, mask), 1.0);
}
