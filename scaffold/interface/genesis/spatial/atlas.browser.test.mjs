import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { pathToFileURL } from 'node:url';
import { cityRequire } from '../../grid05a/build.mjs';
import { EMOTIONS, GUIDES } from './boards.mjs';

const html = process.env.HG_ATLAS_HTML
  ? pathToFileURL(process.env.HG_ATLAS_HTML)
  : new URL('../Pantheon.local.html', import.meta.url);
const { chromium } = cityRequire('playwright');
let browser;

before(async () => {
  browser = await chromium.launch({ channel: 'chrome', args: [
    '--disable-background-networking', '--disable-extensions', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
  ] });
});

after(() => browser?.close());

async function openAtlas(t) {
  const context = await browser.newContext({
    offline: true, serviceWorkers: 'block', reducedMotion: 'reduce', viewport: { width: 1360, height: 1020 },
  });
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const incidents = [];
  const outbound = /^https?:|^wss?:/i;
  page.on('request', request => {
    if (outbound.test(request.url())) incidents.push(`Outbound request to ${new URL(request.url()).origin}`);
  });
  page.on('websocket', socket => incidents.push(`WebSocket to ${new URL(socket.url()).origin}`));
  page.on('pageerror', error => incidents.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error') incidents.push(message.text().slice(0, 180));
  });
  await context.route(/^(https?|wss?):/i, route => route.abort());
  t.after(async () => {
    await context.close();
    assert.deepEqual(incidents, []);
  });
  await page.goto(html.href);
  await page.waitForSelector('body[data-ready="true"]');
  await page.evaluate(() => document.fonts.ready);
  assert.equal(await page.evaluate(() => navigator.onLine), false);
  const room = page.getByRole('region', { name: 'Pantheon' });
  await room.waitFor();
  return { page, room, expression: room.getByRole('combobox', { name: 'Expression' }) };
}

async function painted(page, { mode, guide, scene, pose, since = 0 }) {
  await page.waitForFunction(({ mode, guide, scene, pose, since }) => {
    const room = document.getElementById('homeRoom')?.dataset;
    return room?.art === 'ready' && room.mode === mode
      && (!guide || room.guide === guide) && (!scene || room.scene === String(scene))
      && (!pose || room.pose === pose) && Number(room.frames) > since && window.genieRoom?.idle;
  }, { mode, guide, scene, pose, since }, { timeout: 15_000 });
  return page.evaluate(() => window.genieRoom);
}

function glyphs(canvas, focus = false) {
  return canvas.evaluate((surface, focus) => {
    const { width, height } = surface;
    const crop = focus ? [.22, .15, .56, .74] : [0, 0, 1, 1];
    const rect = crop.map((n, i) => Math.floor(n * (i % 2 ? height : width)));
    const rgba = surface.getContext('2d').getImageData(...rect).data;
    let hash = 2166136261;
    let lit = 0;
    for (let i = 0; i < rgba.length; i += 12) {
      const [r, g, b] = [rgba[i], rgba[i + 1], rgba[i + 2]];
      hash = Math.imul(hash ^ (r << 16 | g << 8 | b), 16777619);
      if (Math.max(r, g, b) >= 60) lit++;
    }
    return { hash: hash >>> 0, lit, width, height };
  }, focus);
}

async function chooseView(room, mode) {
  await room.getByRole('group', { name: 'View', exact: true }).getByRole('button', { name: mode, exact: true }).click();
}

async function chooseGuide(page, room, guide) {
  await room.getByRole('button', { name: /^GUIDE(?:\s*\+)?$/ }).click();
  const choices = page.getByRole('dialog', { name: 'Choose a guide' });
  assert.equal(await choices.getByRole('button').count(), GUIDES.length + 1);
  await choices.getByRole('button', { name: new RegExp(`\\b${guide.name}\\b`, 'i') }).click();
  await choices.waitFor({ state: 'hidden' });
}

test('the local atlas renders all ten scene frames and all eleven expression choices per guide', { timeout: 900_000 }, async t => {
  const { page, room, expression } = await openAtlas(t);
  const portrait = room.getByRole('button', { name: 'Inspect guide', exact: true }).locator('canvas');
  const browse = room.getByRole('button', { name: 'Browse scenes and objects', exact: true });
  const preview = browse.locator('canvas');
  const stage = room.locator('#roomCanvas');
  const sceneNext = room.getByRole('button', { name: 'Next scene', exact: true });
  await chooseView(room, '2D');
  await painted(page, { mode: '2D', guide: 'poseidon' });
  assert.deepEqual(await expression.locator('option').allTextContents(), EMOTIONS);
  const guideGlyphs = new Set();

  for (const guide of GUIDES) {
    await chooseGuide(page, room, guide);
    await expression.selectOption('0');
    const neutral = await painted(page, { mode: '2D', guide: guide.id, scene: guide.first, pose: EMOTIONS[0] });
    assert.equal(neutral.source, 'illustration');
    const portraitHashes = [];
    for (let index = 0; index < EMOTIONS.length; index++) {
      await expression.selectOption(String(index));
      assert.equal(await room.getAttribute('data-pose'), EMOTIONS[index]);
      assert.equal(await room.getAttribute('data-scene'), String(guide.first));
      const image = await glyphs(portrait);
      assert.ok(image.width > 100 && image.height > 100 && image.lit > 100, `${guide.name} ${EMOTIONS[index]} artwork`);
      portraitHashes.push(image.hash);
    }
    assert.equal(new Set(portraitHashes.slice(1)).size, 10, `${guide.name} renders ten different expression drawings`);
    assert.equal(portraitHashes[0], portraitHashes[8], 'the 2D Neutral projection uses the Calm drawing');
    guideGlyphs.add(portraitHashes[0]);

    const prior = await painted(page, { mode: '2D', guide: guide.id, pose: EMOTIONS.at(-1) });
    await browse.click();
    const gallery = page.getByRole('dialog', { name: `${guide.name} · Scenes & objects` });
    const tiles = gallery.locator('.roomGallery button');
    assert.equal(await tiles.count(), 10);
    assert.equal(await tiles.locator('canvas').count(), 10);
    await tiles.first().click();
    await gallery.waitFor({ state: 'hidden' });
    const first = await painted(page, { mode: '2D', guide: guide.id, scene: 1, since: prior.frames });
    const firstProjection = await glyphs(stage);
    const sceneHashes = new Set();
    for (const frame of guide.frames) {
      assert.equal(await room.getAttribute('data-scene'), String(frame.index));
      assert.equal(await room.getAttribute('data-pose'), EMOTIONS.at(-1));
      await room.getByRole('button', { name: `${frame.title} · Choose backdrop`, exact: true }).waitFor();
      const image = await glyphs(preview);
      assert.ok(image.width > 100 && image.height > 100 && image.lit > 100, `${guide.name} frame ${frame.index} artwork`);
      sceneHashes.add(image.hash);
      if (frame.index < 10) await sceneNext.click();
    }
    assert.equal(sceneHashes.size, 10, `${guide.name} renders ten different scene drawings`);
    await painted(page, { mode: '2D', guide: guide.id, scene: 10, since: first.frames });
    assert.notEqual((await glyphs(stage)).hash, firstProjection.hash, `${guide.name} changes the stage glyphs when the scene changes`);
  }
  assert.equal(guideGlyphs.size, GUIDES.length, 'all guides have different illustrations');

  await browse.click();
  await page.keyboard.press('Escape');
  await page.getByRole('dialog').waitFor({ state: 'hidden' });
  assert.equal(await browse.evaluate(el => el === document.activeElement), true);
  await room.waitFor();
  const beforeReload = await glyphs(preview);
  await page.reload();
  await painted(page, { mode: '2D', guide: GUIDES.at(-1).id, scene: 10, pose: EMOTIONS.at(-1) });
  assert.equal(await expression.inputValue(), '10');
  assert.equal((await glyphs(preview)).hash, beforeReload.hash);
  assert.equal(page.url(), html.href);
});

test('the 3D atlas paints a distinct acting pose for each admitted guide and selects a scene in 3D', { timeout: 900_000 }, async t => {
  const { page, room, expression } = await openAtlas(t);
  const stage = room.locator('#roomCanvas');
  const browse = room.getByRole('button', { name: 'Browse scenes and objects', exact: true });
  const preview = browse.locator('canvas');
  const inspect = room.getByRole('button', { name: 'Inspect guide', exact: true });
  for (const guide of GUIDES) {
    await chooseGuide(page, room, guide);
    await expression.selectOption('0');
    await chooseView(room, '3D');
    await inspect.click();
    let neutral = await painted(page, { mode: '3D', guide: guide.id, pose: EMOTIONS[0] });
    await page.waitForFunction(() => window.genieRoom?.source === 'glb-full' && window.genieRoom.idle);
    neutral = await page.evaluate(() => window.genieRoom);
    assert.equal(neutral.source, 'glb-full');
    assert.ok(neutral.triangles > 1000 && neutral.drawCalls > 4, JSON.stringify(neutral));
    const rest = await glyphs(stage, true);
    assert.ok(rest.lit > 100, `${guide.name} glyphs at rest`);
    await expression.selectOption('7');
    const active = await painted(page, { mode: '3D', guide: guide.id, pose: EMOTIONS[7], since: neutral.frames });
    assert.equal(active.source, neutral.source);
    const acting = await glyphs(stage, true);
    assert.ok(acting.lit > 100, `${guide.name} glyphs in the acting pose`);
    assert.notEqual(acting.hash, rest.hash, `${guide.name} visibly changes pose in 3D`);

    if (guide === GUIDES.at(-1)) {
      const panorama = await glyphs(preview);
      await browse.click();
      const gallery = page.getByRole('dialog', { name: `${guide.name} · Scenes & objects` });
      await gallery.getByRole('button', { name: `02 ${guide.frames[1].title}`, exact: false }).click();
      await gallery.waitFor({ state: 'hidden' });
      const scene = await painted(page, { mode: '3D', guide: guide.id, scene: 2, pose: EMOTIONS[7], since: active.frames });
      assert.equal(scene.source, 'glb-full');
      assert.notEqual((await glyphs(preview)).hash, panorama.hash, 'atlas selection changes the visible scene thumbnail in 3D');
    }
  }
  await page.reload();
  await page.waitForFunction(() => window.genieRoom?.source === 'glb-full' && window.genieRoom.idle);
  const restored = await painted(page, { mode: '3D', guide: GUIDES.at(-1).id, scene: 2, pose: EMOTIONS[7] });
  assert.equal(restored.source, 'glb-full');
  assert.equal(await expression.inputValue(), '7');
  assert.equal(page.url(), html.href);
});
