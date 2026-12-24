/**
 * Offline atlas rebuild on the pinned City checkout.
 * node scaffold/interface/genesis/spatial/bake-relief.mjs [--check]
 * HG_RELIEF_PROOF selects the directory for the local Chrome harness and contact sheet.
 */
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { cityRoot, pinnedThree } from './bake-guide.mjs';
import { EMOTIONS } from './boards.mjs';
import { CARVED, RELIEF_LAYOUT, RELIEF_LIMIT } from './relief-pack.mjs';

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const folder = new URL('./relief-sprites/', import.meta.url);
const guideModule = new URL('./guide.mjs', import.meta.url);

async function renderAtlas({ threeUrl, guideUrl, layout, guides, emotionNames }) {
  const THREE = await import(threeUrl);
  const { createGuide } = await import(guideUrl);
  if (THREE.REVISION !== '187') throw new Error('Wrong Three renderer');
  const { width, height, columns, rows, poses } = layout;
  const renderer = new THREE.WebGLRenderer({
    alpha: false, antialias: true, powerPreference: 'low-power', preserveDrawingBuffer: true,
  });
  renderer.setSize(width, height, false);
  renderer.setPixelRatio(1);
  renderer.setClearColor(0x000000, 1);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;

  const camera = new THREE.PerspectiveCamera(28, width / height, .1, 40);
  camera.position.set(.27, 2.62, 9.10);
  camera.lookAt(0, 2.01, .03);
  const scene = new THREE.Scene();
  const ambient = new THREE.HemisphereLight(0xf5dbff, 0x433361, 1.0);
  const key = new THREE.DirectionalLight(0xffdfbd, 2.65);
  key.position.set(-3.4, 5.1, 5.6);
  const fill = new THREE.DirectionalLight(0xccdbff, .65);
  fill.position.set(3.1, 2.5, 5.1);
  const rim = new THREE.DirectionalLight(0xaa8dff, 2.7);
  rim.position.set(2.0, 4.7, -3.2);
  scene.add(ambient, key, fill, rim);

  const proof = document.createElement('canvas');
  const proofWidth = 148;
  const proofHeight = 166;
  const gutter = 80;
  proof.width = gutter + proofWidth * poses;
  proof.height = 28 + proofHeight * guides.length;
  const note = proof.getContext('2d', { alpha: false });
  note.fillStyle = '#121019';
  note.fillRect(0, 0, proof.width, proof.height);
  note.fillStyle = '#f4ddf4';
  note.font = '13px monospace';
  emotionNames.forEach((name, i) => note.fillText(name, gutter + i * proofWidth + 8, 20));
  const atlases = [];

  try {
    for (let row = 0; row < guides.length; row++) {
      const god = guides[row];
      const canvas = document.createElement('canvas');
      canvas.width = width * columns;
      canvas.height = height * rows;
      const ctx = canvas.getContext('2d', { alpha: false, willReadFrequently: true });
      const guide = createGuide(THREE, { god });
      note.fillText(god, 6, 28 + row * proofHeight + 22);
      scene.add(guide.root);
      const samples = [];
      try {
        for (let i = 0; i < poses; i++) {
          guide.pose(i, 0);
          renderer.render(scene, camera);
          const x = (i % columns) * width;
          const y = Math.floor(i / columns) * height;
          ctx.drawImage(renderer.domElement, x, y);
          note.drawImage(renderer.domElement, gutter + i * proofWidth, 28 + row * proofHeight, proofWidth, proofHeight);
          const pixels = ctx.getImageData(x, y, width, height).data;
          let ink = 0;
          let clipped = 0;
          let hash = 2166136261;
          for (let pixel = 0; pixel < width * height; pixel++) {
            const color = pixel * 4;
            const [r, g, b] = [pixels[color], pixels[color + 1], pixels[color + 2]];
            hash = Math.imul(hash ^ (r << 16 | g << 8 | b), 16777619) >>> 0;
            if (Math.max(r, g, b) < 24) continue;
            const px = pixel % width;
            const py = Math.floor(pixel / width);
            ink++;
            if (px === 0 || py === 0 || px === width - 1 || py === height - 1) clipped++;
          }
          if (ink < 4000 || ink > width * height * .63 || clipped > 0 || renderer.info.render.triangles < 1000) {
            throw new Error(`Invalid sculpt framing for ${god} ${emotionNames[i]}: ${ink} visible pixels, ${clipped} on the edge`);
          }
          samples.push({ emotion: emotionNames[i], ink, hash });
        }
      } finally {
        scene.remove(guide.root);
        guide.dispose();
      }
      if (new Set(samples.map(sample => sample.hash)).size !== poses) throw new Error(`Duplicate sculpt pose for ${god}`);
      const webp = canvas.toDataURL('image/webp', .93);
      if (!webp.startsWith('data:image/webp;base64,')) throw new Error('Chrome WebP encoder unavailable');
      atlases.push({ god, base64: webp.split(',')[1], samples });
    }
  } finally {
    renderer.dispose();
  }
  return { atlases, contact: proof.toDataURL('image/png').split(',')[1] };
}

async function main() {
  await pinnedThree();
  const requireCity = createRequire(resolve(cityRoot, 'package.json'));
  const packageLock = JSON.parse(await readFile(resolve(cityRoot, 'package-lock.json'), 'utf8'));
  const installed = requireCity('playwright/package.json').version;
  if (installed !== packageLock.packages['node_modules/playwright']?.version) throw new Error('Playwright differs from City lock');
  const { chromium } = requireCity('playwright');
  const proof = resolve(process.env.HG_RELIEF_PROOF || 'D:/hive-work/hive-spatial-proof-1220/guide/relief');
  await mkdir(proof, { recursive: true });
  const harness = pathToFileURL(resolve(proof, 'bake.html'));
  await writeFile(harness, '<!doctype html><meta charset="utf-8"><title>Offline relief bake</title>\n');

  const browser = await chromium.launch({ channel: 'chrome', args: [
    '--allow-file-access-from-files', '--disable-background-networking', '--disable-extensions',
    '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
  ] });
  let result;
  const browserVersion = browser.version();
  try {
    const page = await browser.newPage({ offline: true, serviceWorkers: 'block' });
    const problems = [];
    await page.route(/^(https?|wss?):/i, route => route.abort());
    page.on('request', request => {
      if (/^(https?|wss?):/i.test(request.url())) problems.push('Outbound request: ' + new URL(request.url()).origin);
    });
    page.on('pageerror', error => problems.push(error.message));
    page.on('console', message => {
      if (message.type() === 'error') problems.push(message.text().slice(0, 180));
    });
    await page.goto(harness.href);
    const source = await readFile(guideModule, 'utf8');
    result = await page.evaluate(renderAtlas, {
      threeUrl: pathToFileURL(resolve(cityRoot, 'node_modules/three/build/three.module.js')).href,
      guideUrl: guideModule.href, layout: RELIEF_LAYOUT, guides: CARVED, emotionNames: EMOTIONS,
    });
    if (problems.length) throw new Error(problems.join('\n'));
    if (await readFile(guideModule, 'utf8') !== source) throw new Error('Guide changed during the bake');
    result.sourceSha256 = sha256(source.replaceAll('\r\n', '\n'));
  } finally {
    await browser.close();
  }

  const { atlases, contact, sourceSha256 } = result;
  const files = Object.fromEntries(atlases.map(({ god, base64 }) => [god, Buffer.from(base64, 'base64')]));
  const total = Object.values(files).reduce((sum, bytes) => sum + bytes.length, 0);
  if (total > RELIEF_LIMIT) throw new Error(`Relief atlas exceeds budget: ${total}`);
  const inventory = { ...RELIEF_LAYOUT, three: '0.187.0', chrome: browserVersion, sourceSha256, files: {} };
  for (const [god, bytes] of Object.entries(files)) inventory.files[god] = { bytes: bytes.length, sha256: sha256(bytes) };
  const check = process.argv.includes('--check');
  const saved = JSON.parse(await readFile(new URL('inventory.json', folder), 'utf8'));
  for (const [god, row] of Object.entries(saved.files)) inventory.files[god] ??= row;
  if (check) inventory.chrome = saved.chrome; // records who baked it; a Chrome update alone is not stale art
  const outputs = { ...Object.fromEntries(Object.entries(files).map(([god, bytes]) => [god + '.webp', bytes])), 'inventory.json': Buffer.from(JSON.stringify(inventory, null, 2) + '\n') };
  if (!check) await mkdir(folder, { recursive: true });
  for (const [name, bytes] of Object.entries(outputs)) {
    const output = new URL(name, folder);
    if (check) {
      if (!(await readFile(output)).equals(bytes)) throw new Error(`Rebake ${name}`);
    } else await writeFile(output, bytes);
  }
  await writeFile(resolve(proof, 'baked-guide-contact.png'), Buffer.from(contact, 'base64'));
  await writeFile(resolve(proof, 'baked-guide-samples.json'), JSON.stringify(atlases.map(({ god, samples }) => ({ god, samples })), null, 2) + '\n');
  console.log(`${atlases.length * RELIEF_LAYOUT.poses} offline relief poses, ${total} bytes`);
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) await main();
