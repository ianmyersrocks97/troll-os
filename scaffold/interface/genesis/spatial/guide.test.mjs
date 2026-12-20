import { test } from 'node:test';
import assert from 'node:assert/strict';
import { dirname, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { cityRequire } from '../../grid05a/build.mjs';
import { createGuide } from './guide.mjs';

const THREE = await import(pathToFileURL(join(dirname(cityRequire.resolve('three')), 'three.module.js')));
const gods = ['poseidon', 'daedalus', 'hermes', 'hephaestus', 'athena', 'apollo'];

function poseSignature(root) {
  root.updateMatrixWorld(true);
  const numbers = [];
  for (const name of ['Head', 'Upper arm left', 'Upper arm right', 'Hand left', 'Hand right', 'Eye left', 'Implement']) {
    numbers.push(...root.getObjectByName(name).matrixWorld.elements);
  }
  return numbers;
}

function renderCost(root) {
  let calls = 0;
  let triangles = 0;
  root.traverse(object => {
    if (!object.isMesh) return;
    const { geometry, material } = object;
    const positions = geometry.getAttribute('position');
    assert.ok(positions.array.every(Number.isFinite));
    assert.ok(geometry.getAttribute('normal').array.every(Number.isFinite));
    calls += Array.isArray(material) ? geometry.groups.length : 1;
    triangles += (geometry.getIndex()?.count ?? positions.count) / 3;
  });
  return { calls, triangles };
}

test('all six guide sculptures use the pinned Three revision and fit the room', () => {
  assert.equal(THREE.REVISION, '187');
  const silhouettes = new Set();
  for (const god of gods) {
    const guide = createGuide(THREE, { god });
    assert.equal(guide.root.userData.god, god);
    const face = guide.root.getObjectByName('guide-face-uv');
    assert.ok(face?.isMesh);
    assert.equal(face.geometry.getAttribute('uv').count, face.geometry.getAttribute('position').count);
    const slots = guide.root.getObjectByName('Implement');
    assert.ok(slots.children.length > 0);
    const instrument = new THREE.Box3().setFromObject(slots, true);
    silhouettes.add(instrument.getSize(new THREE.Vector3()).toArray().map(n => n.toFixed(3)).join(' '));
    const frame = new THREE.Box3().setFromObject(guide.root, true);
    assert.equal(frame.min.y, 0);
    assert.ok(frame.max.y >= 3.7 && frame.max.y <= 4.12);
    assert.ok(frame.max.x - frame.min.x <= 3.13);
    assert.equal(!!guide.root.getObjectByName('Wing left'), god === 'daedalus');
    assert.equal(!!guide.root.getObjectByName('Shield'), god === 'athena');
    const cost = renderCost(guide.root);
    assert.ok(cost.calls <= 75);
    const lean = createGuide(THREE, { god, lean: true });
    assert.ok(renderCost(lean.root).triangles < cost.triangles * .70);
    guide.dispose();
    lean.dispose();
  }
  assert.equal(silhouettes.size, gods.length);
  assert.throws(() => createGuide(THREE, { god: 'unknown' }), RangeError);
});

test('the eleven board poses set distinct finite transforms and reliably restore a pose', () => {
  for (const god of gods) {
    const guide = createGuide(THREE, { god });
    const neutral = poseSignature(guide.root);
    const signatures = new Set();
    for (let index = 0; index < 11; index++) {
      guide.pose(index, 1.5);
      const signature = poseSignature(guide.root);
      assert.ok(signature.every(Number.isFinite));
      signatures.add(JSON.stringify(signature));
      guide.pose(10 - index, 3.65);
      guide.pose(index, 1.5);
      assert.deepEqual(poseSignature(guide.root), signature);
    }
    assert.equal(signatures.size, 11);
    guide.pose(-1, NaN);
    assert.deepEqual(poseSignature(guide.root), neutral);
    guide.dispose();
  }
});

test('a bake can shape the visible mouth and pose restores the authored rest position', () => {
  const guide = createGuide(THREE);
  const mouth = guide.root.getObjectByName('Expression mouth');
  const position = mouth.geometry.getAttribute('position');
  const neutral = position.array.slice();
  guide.shapeMouth(.70, -.28);
  assert.ok(position.array.every(Number.isFinite));
  assert.notDeepEqual(position.array, neutral);
  guide.pose(0);
  assert.deepEqual(position.array, neutral);
  guide.dispose();
});

test('disposal releases every guide geometry and material exactly once', () => {
  const guide = createGuide(THREE, { god: 'daedalus', lean: true });
  const resources = new Set();
  guide.root.traverse(object => {
    if (!object.isMesh) return;
    resources.add(object.geometry);
    for (const material of [object.material].flat()) resources.add(material);
  });
  const disposed = new Map();
  for (const resource of resources) {
    resource.addEventListener('dispose', () => disposed.set(resource, 1 + (disposed.get(resource) ?? 0)));
  }
  guide.dispose();
  guide.dispose();
  assert.equal(disposed.size, resources.size);
  assert.ok(Array.from(disposed.values()).every(count => count === 1));
});
