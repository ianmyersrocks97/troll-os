import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { test } from 'node:test';
import { pathToFileURL } from 'node:url';
import { cityRoot } from './bake-guide.mjs';
import { EMOTIONS, GUIDES } from './boards.mjs';
import { RELIEF_LAYOUT, RELIEF_LIMIT, reliefRect, reliefTemplate } from './relief-pack.mjs';

const art = new URL('./relief-sprites/', import.meta.url);
const atlasModule = new URL('./relief-pack.mjs', import.meta.url);
const sha256 = data => createHash('sha256').update(data).digest('hex');

test('the relief atlas declares one unique tile per frozen emotion index', () => {
  const { width, height, columns, poses } = RELIEF_LAYOUT;
  assert.equal(poses, 11);
  for (const guide of GUIDES) {
    assert.equal(reliefTemplate(guide), 'pose-relief-' + guide.id);
    const origins = new Set();
    for (let index = 0; index < EMOTIONS.length; index++) {
      const rect = reliefRect(guide, index);
      assert.deepEqual(rect, [(index % columns) * width, Math.floor(index / columns) * height, width, height]);
      origins.add(rect.slice(0, 2).join(','));
    }
    assert.equal(origins.size, 11);
  }
  assert.throws(() => reliefRect('unknown', 0), RangeError);
  assert.throws(() => reliefRect('poseidon', 11), RangeError);
  assert.throws(() => reliefRect('hermes', '1'), RangeError);
});

test('the checked local atlases decode in offline Chrome with 11 unique unclipped poses per guide', { timeout: 60_000 }, async () => {
  const manifest = JSON.parse(await readFile(new URL('inventory.json', art), 'utf8'));
  for (const [key, value] of Object.entries(RELIEF_LAYOUT)) assert.equal(manifest[key], value);
  assert.deepEqual(Object.keys(manifest.files), GUIDES.map(guide => guide.id));
  const lock = JSON.parse(await readFile(new URL('./pack-lock.json', import.meta.url), 'utf8'));
  assert.equal(manifest.three, '0.187.0');
  const inputs = [];
  let total = 0;
  for (const { id } of GUIDES) {
    const bytes = await readFile(new URL(id + '.webp', art));
    assert.equal(bytes.length, manifest.files[id].bytes);
    assert.equal(sha256(bytes), manifest.files[id].sha256);
    assert.equal(manifest.files[id].pack, lock.packs[id + '.glb'].sha256, id + ' is photographed from the current 3D pack');
    assert.equal(bytes.toString('ascii', 0, 4), 'RIFF');
    assert.equal(bytes.toString('ascii', 8, 12), 'WEBP');
    total += bytes.length;
    inputs.push({ id, base64: bytes.toString('base64') });
  }
  assert.ok(total > 6_000 && total < RELIEF_LIMIT);
  const { chromium } = createRequire(resolve(cityRoot, 'package.json'))('playwright');
  const proof = resolve(process.env.HG_RELIEF_PROOF || 'D:/hive-work/hive-spatial-proof-1220/guide/relief');
  await mkdir(proof, { recursive: true });
  const harness = pathToFileURL(resolve(proof, 'pack-test.html'));
  await writeFile(harness, '<!doctype html><meta charset="utf-8"><title>Relief decode test</title>\n');
  const browser = await chromium.launch({ channel: 'chrome', args: [
    '--allow-file-access-from-files', '--disable-background-networking', '--disable-extensions',
  ] });
  try {
    const page = await browser.newPage({ offline: true, serviceWorkers: 'block' });
    const problems = [];
    page.on('request', request => {
      if (/^(https?|wss?):/i.test(request.url())) problems.push(new URL(request.url()).origin);
    });
    page.on('pageerror', error => problems.push(error.message));
    await page.route(/^(https?|wss?):/i, route => route.abort());
    await page.goto(harness.href);
    const proofs = await page.evaluate(async ({ module, inputs }) => {
      const { RELIEF_LAYOUT, loadRelief, reliefRect, reliefTemplate } = await import(module);
      const { width, height, poses } = RELIEF_LAYOUT;
      const surface = document.createElement('canvas');
      surface.width = width;
      surface.height = height;
      const ctx = surface.getContext('2d', { willReadFrequently: true });
      const drawings = [];
      for (const { id, base64 } of inputs) {
        const template = document.createElement('template');
        template.id = reliefTemplate(id);
        template.content.append(document.createTextNode(base64));
        document.body.append(template);
        const image = await loadRelief(id);
        for (let index = 0; index < poses; index++) {
          ctx.drawImage(image, ...reliefRect(id, index), 0, 0, width, height);
          const pixels = ctx.getImageData(0, 0, width, height).data;
          let ink = 0;
          let clipped = 0;
          let hash = 2166136261;
          for (let pixel = 0; pixel < width * height; pixel++) {
            const color = pixel * 4;
            const r = pixels[color], g = pixels[color + 1], b = pixels[color + 2];
            hash = Math.imul(hash ^ (r << 16 | g << 8 | b), 16777619) >>> 0;
            if (Math.max(r, g, b) < 24) continue;
            ink++;
            const x = pixel % width;
            const y = Math.floor(pixel / width);
            if (!x || !y || x === width - 1 || y === height - 1) clipped++;
          }
          drawings.push({ id, index, ink, clipped, hash });
        }
        template.remove();
      }
      try {
        await loadRelief('poseidon');
        throw new Error('Missing pose atlas decoded');
      } catch (error) {
        if (error.message !== 'Relief atlas unavailable') throw error;
      }
      return { drawings, online: navigator.onLine };
    }, { module: atlasModule.href, inputs });
    assert.equal(proofs.online, false);
    assert.equal(proofs.drawings.length, GUIDES.length * 11);
    assert.equal(new Set(proofs.drawings.map(pose => pose.hash)).size, GUIDES.length * 11);
    for (const { id, index, ink, clipped } of proofs.drawings) {
      assert.ok(ink >= 4_000, `${id} pose ${index} has a visible figure`);
      assert.equal(clipped, 0, `${id} pose ${index} fits its baked tile`);
    }
    assert.deepEqual(problems, []);
  } finally {
    await browser.close();
  }
});
