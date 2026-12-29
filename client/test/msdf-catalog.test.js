import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const assets = new URL('../../scaffold/interface/genesis/arena/ascii/', import.meta.url);
const read = name => readFileSync(new URL(name, assets), 'utf8');
const catalog = JSON.parse(read('semantic-catalog.json'));
const atlas = JSON.parse(read('msdf-atlas.json'));
const rgb = Buffer.from(atlas.rgb, 'base64');

test('all 300 profiles match the source names, order and authored values', () => {
  const materials = Array.from(read('materials.md').matchAll(/^(\d+)\. \*\*(.*?)\*\*:/gm));
  const rows = read('ascii_textures_300.md').split('\n').filter(line => /^\| \d+ \|/.test(line));
  assert.equal(catalog.materials.length, 300);
  assert.equal(materials.length, 300);
  assert.equal(rows.length, 300);
  const pitchClasses = {Fine: [.12, .14], Medium: [.16, .21], Broad: [.22, .264]};
  const profiles = new Set();
  const pitches = [], apparentPitches = [];
  for (const [i, entry] of catalog.materials.entries()) {
    const [, number, name, pitch, placement, scale, x, y, density, jitter] = rows[i].split('|').map(s => s.trim());
    assert.equal(+number, i + 1);
    assert.equal(name, materials[i][2]);
    assert.equal(entry.name, name);
    const values = [entry.glyphScale, ...entry.glyphAspect, entry.density, entry.cellJitter];
    assert.deepEqual(values, [scale, x, y, density, jitter].map(Number), name);
    assert.ok(Object.hasOwn(pitchClasses, pitch), `${name}: invalid pitch category`);
    const [low, high] = pitchClasses[pitch];
    assert.ok(entry.glyphScale >= low && entry.glyphScale <= high, `${name}: ${pitch} pitch`);
    assert.ok(entry.glyphScale <= .28, `${name}: hard cap`);
    assert.ok(entry.glyphAspect.every(value => value >= .84 && value <= 1.19), name);
    const area = entry.glyphAspect[0] * entry.glyphAspect[1];
    assert.ok(area >= .96 && area <= 1.04, `${name}: excessive area change`);
    assert.ok(['Aligned', 'Dense', 'Variable'].includes(placement), name);
    const minDensity = placement !== 'Variable' || entry.family === 4 ? .92 : 0;
    assert.ok(entry.density >= minDensity && entry.density <= 1, `${name}: insufficient ink density`);
    assert.ok(entry.cellJitter >= 0 && entry.cellJitter <= (placement === 'Aligned' ? 0 : .45), name);
    pitches.push(entry.glyphScale);
    apparentPitches.push(...entry.glyphAspect.map(axis => entry.glyphScale * axis));
    profiles.add(values.join('/'));
  }
  assert.ok(profiles.size >= 285, 'individual materials carry individual combinations');
  for (const values of [pitches, apparentPitches]) {
    assert.ok(Math.min(...values) >= .12 - 1e-9 && Math.max(...values) <= .264 + 1e-9);
    assert.ok(Math.max(...values) / Math.min(...values) <= 2.2 + 1e-9);
  }

  const material = number => catalog.materials[number - 1];
  const requiredPitch = {
    Fine: [24, 26, 27, 44, 45, 61, 62, 63, 64, 67, 69, 72, 76, 156],
    Medium: [6, 7, 8, 9, 10, 19, 22, 32, 33, 121, 122, 123, 141, 142, 149, 203, 206, 235],
    Broad: [1, 2, 3, 4, 5, 12, 13, 18, 20, 41, 42, 43, 57, 65, 66, 89, 204, 241, 244],
  };
  for (const [pitch, ids] of Object.entries(requiredPitch)) {
    const [low, high] = pitchClasses[pitch];
    for (const id of ids) assert.ok(material(id).glyphScale >= low && material(id).glyphScale <= high, material(id).name);
  }
  for (const number of [...Array.from({ length: 20 }, (_, i) => i + 1), 127, 167, 176, 194, 204, 206, 219, 241, 244, 260]) {
    assert.equal(material(number).cellJitter, 0, material(number).name);
    assert.ok(material(number).density >= .92, material(number).name);
  }
  for (const number of [121, 122, 123, 170, 238, 261, 262, 263, 266, 268, 274, 276, 279]) {
    assert.ok(material(number).density >= .92, material(number).name);
  }
  for (const number of [52, 81, 117]) assert.ok(material(number).density <= .5, material(number).name);
  for (const number of [61, 65, 83]) assert.ok(material(number).glyphAspect[0] < material(number).glyphAspect[1]);
  for (const number of [6, 12, 81]) assert.ok(material(number).glyphAspect[0] > material(number).glyphAspect[1]);
});

test('the original 300 structural patterns, six alphabets and bitmap remain intact', () => {
  const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
  const structure = catalog.materials.map(({ name, glyphs, aliases, pattern, x, y, family }) =>
    ({ name, glyphs, aliases, pattern, x, y, family }));
  assert.equal(digest(structure), '0ead6a6ec32b393d11224f6e81c5a16c459a8a289fa10ccfa5928eb381befae1');
  const families = JSON.parse(read('families.json')).map(({ entries, ...family }) => family);
  assert.deepEqual(catalog.families, families);
  assert.equal(digest(catalog.atlas), 'bd6eda0bec6d898e3e0d0cfaae7271579febc10f4cc791145db4fff6a75d9101');
});

function texel(code, x, y, channel) {
  const { width, tile, columns } = atlas;
  const column = code % columns * tile + x;
  const row = Math.floor(code / columns) * tile + y;
  return rgb[(row * width + column) * 3 + channel];
}

function median([a, b, c]) {
  return a + b + c - Math.min(a, b, c) - Math.max(a, b, c);
}

function sample(code, u, v) {
  const [u0, v0, u1, v1] = atlas.bounds;
  const x = (u0 + (u1 - u0) * u) * atlas.tile - .5;
  const y = (v0 + (v1 - v0) * v) * atlas.tile - .5;
  const xi = Math.floor(x), yi = Math.floor(y);
  const xf = x - xi, yf = y - yi;
  return median([0, 1, 2].map(channel => {
    const low = texel(code, xi, yi, channel) * (1 - xf) + texel(code, xi + 1, yi, channel) * xf;
    const high = texel(code, xi, yi + 1, channel) * (1 - xf) + texel(code, xi + 1, yi + 1, channel) * xf;
    return low * (1 - yf) + high * yf;
  }));
}

test('every printable ASCII glyph has contained ink, with blank control tiles and space', () => {
  assert.deepEqual([atlas.width, atlas.height, atlas.columns, atlas.tile, atlas.range], [768, 384, 16, 48, 4]);
  assert.equal(rgb.length, atlas.width * atlas.height * 3);
  for (let code = 0; code < 128; code++) {
    let inside = 0;
    for (let y = 0; y < atlas.tile; y++) {
      for (let x = 0; x < atlas.tile; x++) {
        const pixel = [0, 1, 2].map(channel => texel(code, x, y, channel));
        if (median(pixel) > 127) {
          inside++;
          assert.ok(x >= 4 && y >= 4 && x < atlas.tile - 4 && y < atlas.tile - 4,
            `tile ${code} ink at ${x},${y} encroaches on the four-texel gutter`);
        }
        if (x < 3 || y < 3 || x >= atlas.tile - 3 || y >= atlas.tile - 3) {
          assert.equal(Math.max(...pixel), 0, `tile ${code} gutter at ${x},${y}`);
        }
      }
    }
    assert.equal(inside > 0, code >= 33 && code <= 126, `glyph ${code}`);
  }
});

test('angled glyphs preserve independently colored edges and read at 8×12 pixels', () => {
  for (const glyph of ['A', 'K', 'V', 'W', '%']) {
    const code = glyph.charCodeAt(0);
    let separated = 0;
    const pairwise = [0, 0, 0];
    for (let y = 0; y < atlas.tile; y++) {
      for (let x = 0; x < atlas.tile; x++) {
        const pixel = [0, 1, 2].map(channel => texel(code, x, y, channel));
        // Only count samples close enough to a visible contour.
        if (Math.abs(median(pixel) - 127.5) > 75) continue;
        if (Math.max(...pixel) - Math.min(...pixel) > 32) separated++;
        for (let channel = 0; channel < 3; channel++) {
          if (Math.abs(pixel[channel] - pixel[(channel + 1) % 3]) > 32) pairwise[channel]++;
        }
      }
    }
    assert.ok(separated > 30, `colored vector edges for ${glyph}`);
    assert.ok(pairwise.every(count => count > 5), `all three channels independent for ${glyph}`);
    const centers = Array.from({ length: 8 * 12 }, (_, i) =>
      sample(code, (i % 8 + .5) / 8, (Math.floor(i / 8) + .5) / 12));
    assert.ok(centers.filter(value => value > 127.5).length >= 12, `legible ink for ${glyph}`);
    assert.ok(centers.filter(value => value < 127.5).length >= 35, `legible outline for ${glyph}`);
  }

  const letterO = 'O'.charCodeAt(0), period = '.'.charCodeAt(0);
  assert.ok(sample(letterO, .5, .5) < 40, 'O has an empty counter');
  assert.ok(sample(letterO, .33, .5) > 200, 'O has an inked outer stroke');
  assert.ok(sample(period, .5, .28) > 200, 'period is on the baseline of the bottom-up tile');
  assert.ok(sample(period, .5, .75) < 40, 'period does not appear above the baseline');
});
