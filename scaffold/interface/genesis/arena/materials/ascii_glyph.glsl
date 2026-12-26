// Digital Mosaic pass B (grid pass): glyph id + foreground colour per cell. Reference behaviour from docs/ASCII_MOSAIC_PLAN.md:
// Y = luma(rgb) < 0.06 -> blank; else coverage-ranked ramp index. Sobel 3x3 on the cell luma (m = |g|/4); m > 0.8 - 0.6*0.65 and Y > 0.12
// -> directional edge glyph (nearest of - | / \ to the edge tangent = gradient + 90 deg, mod 180).
// Output: rgb = foreground, a = glyph id / 255 (decode floor(a*255+0.5)). Ids 0..RAMP-1 = ramp (0 = space), RAMP..RAMP+3 = - | / \ .
uniform sampler2D uPass0;   // cell average RGB (ascii_cell)
uniform vec2 uGrid;
varying vec2 vUv;
const float RAMP = 14.0;          // ramp length incl. space; must equal ascii_atlas.json (tools/materials/ascii_ref.py checks)
const float DARK = 0.06;
const float EDGE_MIN_M = 0.41;    // 0.8 - 0.6 * edgeStrength(0.65)
const float EDGE_MIN_Y = 0.12;
void main() {
  vec3 rgb = texture2D(uPass0, vUv).rgb;
  float y = luma(rgb);
  float id = 0.0;
  if (y >= DARK) id = min(1.0 + floor((y - DARK) / (1.0 - DARK) * (RAMP - 1.0)), RAMP - 1.0);
  // sobelLuma is y-up (+y neighbour = uv up), so g is the true gradient in the picture as seen: no flip needed for the diagonals.
  vec2 g = sobelLuma(uPass0, vUv, 1.0 / uGrid);
  if (length(g) * 0.25 > EDGE_MIN_M && y > EDGE_MIN_Y) {
    vec2 t = vec2(-g.y, g.x);                        // tangent = gradient rotated +90 deg (sign irrelevant mod 180)
    float ax = abs(t.x), ay = abs(t.y);
    const float K = 0.41421356;                      // tan(22.5 deg): nearest-of-4 sector bounds
    if (ay < K * ax) id = RAMP;                      // '-'
    else if (ax < K * ay) id = RAMP + 1.0;           // '|'
    else id = (t.x * t.y > 0.0) ? RAMP + 2.0 : RAMP + 3.0;   // '/' rises to the right, '\'
  }
  vec3 fg = 0.4 * rgb + 0.6 * rgb / max(max(rgb.r, max(rgb.g, rgb.b)), 1.0 / 255.0);
  gl_FragColor = vec4(clamp(fg, 0.0, 1.0), id / 255.0);
}
