// Original dimensional guide sculptures for the Genesis room. All geometry is local.

const GODS = {
  poseidon:  { skin: 0xae7d66, hair: 0x867879, robe: 0x302047, trim: 0x7858a4, glyph: 0x60d5dc, tool: 1,  build: 1.09 },
  daedalus:  { skin: 0xbf8f70, hair: 0x635143, robe: 0x392344, trim: 0x80558e, glyph: 0xf0ad65, tool: 1,  build: 1.00 },
  hermes:    { skin: 0xcc9a80, hair: 0x3d2d30, robe: 0x32214d, trim: 0x7959bd, glyph: 0xb79bff, tool: -1, build: 0.90 },
  hephaestus:{ skin: 0xad725a, hair: 0x482b27, robe: 0x382034, trim: 0x804958, glyph: 0xf18a64, tool: 1,  build: 1.17 },
  athena:    { skin: 0xd0a681, hair: 0x423036, robe: 0x2c254b, trim: 0x6877a3, glyph: 0x91bef6, tool: 1,  build: 0.89 },
  apollo:    { skin: 0xcc9a70, hair: 0x9e693e, robe: 0x392545, trim: 0x8459a3, glyph: 0xf9d387, tool: 1,  build: 0.94 },
};

// Coordinates target the wrist for the free palm. Angles and targets stay local to the bust.
// A positive head pitch bows the brow, and positive head roll leans toward the implement.
const AFFECT = [
  { pitch: 0, yaw: 0, roll: 0, tilt: 0, lift: 0, hand: [.88, 2.01, .20], mouth: .04, smile: .06, eye: 1, brow: 0, palm: .15 },
  { pitch: -.12, yaw: -.10, roll: -.10, tilt: -.06, lift: .025, hand: [1.08, 2.69, .53], mouth: .48, smile: .72, eye: .72, brow: -.12, palm: .9 },
  { pitch: .12, yaw: .04, roll: -.07, tilt: .06, lift: -.025, hand: [1.06, 2.32, .49], mouth: .24, smile: -.32, eye: .66, brow: .6, palm: -.75 },
  { pitch: .36, yaw: -.18, roll: .17, tilt: .09, lift: -.08, hand: [.54, 2.91, .48], mouth: .07, smile: -.5, eye: .50, brow: -.43, palm: -.22 },
  { pitch: -.10, yaw: -.23, roll: .12, tilt: -.09, lift: -.02, hand: [.72, 2.93, .53], mouth: .77, smile: -.12, eye: 1.36, brow: -.47, palm: .94 },
  { pitch: -.03, yaw: .10, roll: -.13, tilt: .02, lift: -.02, hand: [.20, 2.53, .54], mouth: .25, smile: .58, eye: .78, brow: -.29, palm: -.10 },
  { pitch: .09, yaw: -.27, roll: .25, tilt: -.03, lift: 0, hand: [1.09, 2.52, .42], mouth: .19, smile: -.22, eye: .90, brow: -.27, palm: 1.34 },
  { pitch: -.17, yaw: .11, roll: -.13, tilt: -.085, lift: .08, hand: [1.12, 3.30, .27], mouth: .78, smile: .82, eye: 1.10, brow: -.38, palm: .78 },
  { pitch: .06, yaw: .03, roll: -.03, tilt: .012, lift: -.04, hand: [.81, 2.01, .27], mouth: .03, smile: .15, eye: .57, brow: -.1, palm: .25 },
  { pitch: .25, yaw: .25, roll: .14, tilt: .055, lift: -.04, hand: [.32, 2.86, .56], mouth: .10, smile: .21, eye: .58, brow: -.30, palm: -.3 },
  { pitch: -.19, yaw: -.12, roll: -.055, tilt: -.075, lift: .025, hand: [.52, 2.15, .44], mouth: .13, smile: .38, eye: .91, brow: .12, palm: .31 },
];

const TAU = Math.PI * 2;
const Y = [0, 1, 0];

// Each immutable rig segment batches its meshes by material. Keeping the meshes indexed preserves
// smooth normals on the sculpted surfaces while keeping a whole figure to a few dozen draws.
function atelier(THREE, lean) {
  const source = new Set();
  const owned = new Set();
  const materials = new Set();
  const vector = ([x, y, z]) => new THREE.Vector3(x, y, z);
  const up = vector(Y);
  const round = lean ? 10 : 14;
  function standard(color, metalness = .15, roughness = .72, extra = {}) {
    const material = new THREE.MeshStandardMaterial({ color, metalness, roughness, ...extra });
    materials.add(material);
    return material;
  }
  function shape(geometry) {
    source.add(geometry);
    return geometry;
  }
  const ball = shape(new THREE.SphereGeometry(1, round, Math.floor(round * .7)));
  const pipe = shape(new THREE.CylinderGeometry(1, 1, 1, lean ? 8 : 10));
  const cube = shape(new THREE.BoxGeometry(1, 1, 1));
  const gem = shape(new THREE.OctahedronGeometry(1));
  function group(parent, name, position = [0, 0, 0]) {
    const joint = new THREE.Group();
    joint.name = name;
    joint.position.set(...position);
    parent.add(joint);
    return joint;
  }
  function mesh(parent, geometry, mat, position = [0, 0, 0], scale = [1, 1, 1], rotation = [0, 0, 0]) {
    const object = new THREE.Mesh(geometry, mat);
    object.position.set(...position);
    object.scale.set(...scale);
    object.rotation.set(...rotation);
    parent.add(object);
    return object;
  }
  const oval = (p, m, xyz, scale, r) => mesh(p, ball, m, xyz, scale, r);
  const box = (p, m, xyz, scale, r) => mesh(p, cube, m, xyz, scale, r);
  const crystal = (p, m, xyz, scale, r) => mesh(p, gem, m, xyz, scale, r);
  function rod(parent, mat, a, b, radius) {
    const origin = vector(a);
    const delta = vector(b).sub(origin);
    const object = mesh(parent, pipe, mat, origin.addScaledVector(delta, .5).toArray(), [radius, delta.length(), radius]);
    object.quaternion.setFromUnitVectors(up, delta.normalize());
    return object;
  }
  function ring(parent, mat, xyz, radius, thickness, rotation, scale) {
    const geometry = shape(new THREE.TorusGeometry(radius, thickness, 6, round * 2));
    return mesh(parent, geometry, mat, xyz, scale, rotation);
  }
  function surface(positions, indices, uvs) {
    const geometry = shape(new THREE.BufferGeometry());
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    geometry.setIndex(indices);
    geometry.computeVertexNormals();
    return geometry;
  }
  // The profile is sampled from the back (u=0) around to the front (u=.5).
  function mold(parent, mat, rings, deform, sides = round * 2) {
    const positions = [];
    const indices = [];
    const uvs = [];
    const last = rings.length - 1;
    for (let row = 0; row <= last; row++) {
      const [y, rx, rz, x = 0, z = 0] = rings[row];
      for (let col = 0; col <= sides; col++) {
        const angle = col / sides * TAU - Math.PI;
        const point = [x + Math.sin(angle) * rx, y, z + Math.cos(angle) * rz];
        positions.push(...(deform ? deform(point, angle, row) : point));
        uvs.push(col / sides, (y - rings[0][0]) / (rings[last][0] - rings[0][0]));
        if (col === sides || row === last) continue;
        const a = row * (sides + 1) + col;
        const b = a + sides + 1;
        indices.push(a, a + 1, b, a + 1, b + 1, b);
      }
    }
    const geometry = surface(positions, indices, uvs);
    const normals = geometry.getAttribute('normal');
    for (let row = 0; row <= last; row++) {
      const a = row * (sides + 1);
      const b = a + sides;
      const normal = new THREE.Vector3(normals.getX(a) + normals.getX(b), normals.getY(a) + normals.getY(b), normals.getZ(a) + normals.getZ(b)).normalize();
      normals.setXYZ(a, normal.x, normal.y, normal.z);
      normals.setXYZ(b, normal.x, normal.y, normal.z);
    }
    return mesh(parent, geometry, mat);
  }
  function curl(parent, mat, points, width, tip = .65) {
    const curve = new THREE.CatmullRomCurve3(points.map(vector));
    const segments = Math.max(5, (points.length - 1) * (lean ? 3 : 4));
    const sides = lean || width < .028 ? 5 : 7;
    const frames = curve.computeFrenetFrames(segments, false);
    const positions = [];
    const indices = [];
    const uvs = [];
    for (let row = 0; row <= segments; row++) {
      const t = row / segments;
      const center = curve.getPointAt(t);
      const radius = width * (1 - (1 - tip) * t) * (row === 0 ? .69 : 1);
      for (let side = 0; side < sides; side++) {
        const angle = side / sides * TAU;
        const point = center.clone().addScaledVector(frames.normals[row], Math.cos(angle) * radius)
          .addScaledVector(frames.binormals[row], Math.sin(angle) * radius);
        positions.push(...point.toArray());
        uvs.push(side / sides, t);
        if (row === segments) continue;
        const a = row * sides + side;
        const b = row * sides + (side + 1) % sides;
        indices.push(a, b, a + sides, b, b + sides, a + sides);
      }
    }
    return mesh(parent, surface(positions, indices, uvs), mat);
  }
  function batch(root) {
    const palettes = {
      organic: standard(0xffffff, .13, .72, { vertexColors: true }),
      textile: standard(0xffffff, .17, .85, { vertexColors: true }),
      alloy: standard(0xffffff, .50, .46, { vertexColors: true }),
    };
    root.traverse(node => {
      if (node.isMesh) return;
      const buckets = new Map();
      for (const child of node.children) {
        if (!child.isMesh) continue;
        if (child.name) {
          owned.add(child.geometry);
          continue;
        }
        const palette = palettes[child.material.userData.palette] ?? child.material;
        const bucket = buckets.get(palette) ?? [];
        bucket.push(child);
        buckets.set(palette, bucket);
      }
      for (const [material, bucket] of buckets) {
        if (bucket.length === 1) {
          owned.add(bucket[0].geometry);
          continue;
        }
        const positions = [];
        const normals = [];
        const indices = [];
        const uvs = [];
        const colors = [];
        const point = new THREE.Vector3();
        const normal = new THREE.Vector3();
        const normalMatrix = new THREE.Matrix3();
        for (const child of bucket) {
          child.updateMatrix();
          const pos = child.geometry.getAttribute('position');
          const dir = child.geometry.getAttribute('normal');
          const uv = child.geometry.getAttribute('uv');
          const ids = child.geometry.getIndex();
          const offset = positions.length / 3;
          const color = child.material.color;
          const patina = child.material.userData.patina ?? 0;
          normalMatrix.getNormalMatrix(child.matrix);
          for (let j = 0; j < pos.count; j++) {
            point.fromBufferAttribute(pos, j).applyMatrix4(child.matrix);
            normal.fromBufferAttribute(dir, j).applyNormalMatrix(normalMatrix);
            positions.push(point.x, point.y, point.z);
            normals.push(normal.x, normal.y, normal.z);
            uvs.push(uv.getX(j), uv.getY(j));
            if (material.vertexColors) {
              const { x, y, z } = point;
              const stains = Math.cos(x * 41 + y * 22 - z * 29) * Math.cos(x * 16 - y * 36 + z * 79);
              const grain = Math.cos(x * 153 + y * 144 + z * 251) * Math.sin(x * 71 + y * 81 - z * 191);
              const tint = 1 + patina * (stains + grain * .33);
              colors.push(Math.round(Math.min(1, color.r * tint) * 255), Math.round(Math.min(1, color.g * tint) * 255), Math.round(Math.min(1, color.b * tint) * 255));
            }
          }
          const count = ids ? ids.count : pos.count;
          for (let j = 0; j < count; j++) indices.push(offset + (ids ? ids.getX(j) : j));
          node.remove(child);
        }
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
        geometry.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
        geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
        if (material.vertexColors) geometry.setAttribute('color', new THREE.Uint8BufferAttribute(colors, 3, true));
        geometry.setIndex(indices);
        owned.add(geometry);
        mesh(node, geometry, material);
      }
    });
    for (const geometry of source) if (!owned.has(geometry)) geometry.dispose();
  }
  function dispose() {
    for (const geometry of owned) geometry.dispose();
    for (const material of materials) material.dispose();
    owned.clear();
    source.clear();
    materials.clear();
  }
  return { lean, vector, up, shape, standard, group, mesh, oval, box, crystal, rod, ring, surface, mold, curl, batch, dispose };
}

function pigments(a, god, model) {
  const p = {
    skin: a.standard(model.skin, .18, .63),
    blush: a.standard(god === 'hephaestus' ? 0x874c40 : 0x9d6158, .15, .76),
    lip: a.standard(0x704745, .06, .73),
    mouth: a.standard(0x20131c, .02, .91),
    eye: a.standard(0xf4ddb6, .05, .39),
    pupil: a.standard(0x251e2c, .20, .43),
    hair: a.standard(model.hair, .25, .58),
    hairLight: a.standard(god === 'poseidon' ? 0xbcaaa1 : model.hair, .12, .68),
    cloth: a.standard(model.robe, .05, .92),
    pleat: a.standard(model.trim, .09, .83),
    weft: a.standard(model.robe, .14, .86),
    ink: a.standard(0x221a30, .30, .75),
    slate: a.standard(0x403148, .33, .66),
    leather: a.standard(0x442934, .08, .86),
    edge: a.standard(0x7f5140, .16, .71),
    bronze: a.standard(0x8b6340, .54, .47),
    gold: a.standard(0xe3b970, .55, .38, { emissive: 0x3c2314, emissiveIntensity: .16 }),
    glyph: a.standard(model.glyph, .34, .66, { emissive: model.glyph, emissiveIntensity: .43 }),
  };
  for (const key of ['skin', 'blush', 'lip', 'hair', 'hairLight']) p[key].userData.palette = 'organic';
  for (const key of ['cloth', 'pleat', 'weft', 'ink', 'slate', 'leather', 'edge']) p[key].userData.palette = 'textile';
  for (const key of ['bronze', 'gold']) p[key].userData.palette = 'alloy';
  p.skin.userData.patina = .081;
  p.cloth.userData.patina = .33;
  p.pleat.userData.patina = .20;
  p.leather.userData.patina = .29;
  p.edge.userData.patina = .26;
  p.hair.userData.patina = .12;
  p.hairLight.userData.patina = .12;
  p.bronze.userData.patina = .15;
  p.gold.userData.patina = .071;
  p.weft.color.lerp(p.pleat.color, .46);
  return p;
}

const SEALS = {
  poseidon: [[[-.13, .09], [-.11, -.025], [0, -.063], [.11, -.025], [.13, .09]], [[0, .13], [0, -.13]]],
  daedalus: [[[-.13, -.11], [0, .04], [.13, -.11]], [[-.11, .046], [0, .13], [.11, .046]]],
  hermes: [[[-.13, .075], [0, .018], [.13, .075]], [[-.11, -.006], [0, -.054], [.11, -.006]], [[0, .13], [0, -.12]]],
  hephaestus: [[[-.13, .07], [.13, .07], [.1, .002], [-.075, .002], [-.13, .07]], [[-.05, -.10], [.12, -.10]], [[.035, .002], [.035, -.10]]],
  athena: [[[-.13, .06], [0, .01], [.13, .06], [.10, -.04], [0, -.105], [-.10, -.04], [-.13, .06]], [[-.055, -.038], [-.036, .005]], [[.055, -.038], [.036, .005]]],
  apollo: [[[0, .13], [.11, 0], [0, -.13], [-.11, 0], [0, .13]], [[0, .055], [0, -.055]]],
};

function seal(a, parent, mat, god, center, scale) {
  for (const path of SEALS[god]) {
    a.curl(parent, mat, path.map(([x, y]) => [center[0] + x * scale, center[1] + y * scale, center[2]]), .011 * scale, .87);
  }
}

function plinth(a, p, root, god) {
  const base = a.group(root, 'Plinth');
  a.mold(base, p.ink, [[0, .001, .001], [0, .90, .56], [.055, .98, .62], [.145, .98, .62], [.165, .88, .55], [.165, .001, .001]], null, 12);
  a.mold(base, p.bronze, [[.13, .88, .55], [.148, .96, .615], [.171, .95, .61], [.183, .875, .55]], null, 12);
  a.mold(base, p.slate, [[.17, .84, .525], [.24, .90, .56], [.274, .86, .54], [.281, .001, .001]], null, 12);
  a.box(base, p.bronze, [0, .106, .628], [.38, .14, .034]);
  a.box(base, p.ink, [0, .108, .649], [.338, .111, .016]);
  seal(a, base, p.glyph, god, [0, .106, .66], .36);
  for (const side of [-1, 1]) {
    for (let i = 0; i < 5; i++) {
      const angle = side * (.39 + i * .125);
      a.crystal(base, i % 2 ? p.bronze : p.glyph, [Math.sin(angle) * .983, .094, Math.cos(angle) * .602], [.021, .017, .012], [0, angle, 0]);
    }
  }
}

function footwear(a, p, parent, god, side) {
  const x = side * .25;
  const boot = a.group(parent, '', [x, .282, side === 1 ? -.065 : .065]);
  boot.rotation.y = side * .18;
  a.oval(boot, p.ink, [0, .031, .121], [.169, .044, .323]);
  a.oval(boot, p.skin, [0, .093, .131], [.149, .085, .281]);
  a.mold(boot, p.skin, [[.064, .079, .09], [.141, .116, .106], [.276, .10, .104], [.43, .137, .122, .016 * side, -.03], [.612, .165, .146, .024 * side, -.043], [.823, .149, .126], [.937, .159, .141], [1.12, .188, .161, -.02 * side], [1.37, .192, .155, -.022 * side], [1.42, .001, .001]]);
  const armor = god === 'athena' || god === 'hephaestus';
  if (armor) {
    a.mold(boot, p.leather, [[.14, .127, .12], [.31, .123, .13], [.58, .171, .159, .012 * side, -.021], [.745, .164, .152]], null, 16);
    a.oval(boot, p.bronze, [0, .48, .111], [.125, .29, .062]);
    a.crystal(boot, p.gold, [0, .526, .171], [.061, .177, .027]);
    a.oval(boot, p.leather, [0, .086, .158], [.151, .090, .247]);
    for (let i = 0; i < 3; i++) {
      a.curl(boot, p.bronze, [[-.112, .117, .26 + i * .056], [-.07, .164, .255 + i * .056], [.02, .171, .25 + i * .056], [.113, .128, .255 + i * .056]], .017);
    }
  } else {
    for (const offset of [-.02, .10, .22]) {
      a.curl(boot, p.leather, [[-.143, .064, .18 + offset], [-.09, .144, .19 + offset], [.02, .17, .19 + offset], [.13, .099, .18 + offset]], .022);
    }
    for (const s of [-1, 1]) {
      a.curl(boot, p.bronze, [[s * .105, .105, .137], [-s * .08, .232, .085], [s * .105, .379, .078], [-s * .091, .52, .085]], .016);
    }
  }
  if (god === 'hermes') {
    const anklet = a.group(boot, '', [side * .12, .27, .005]);
    for (let i = 0; i < 4; i++) {
      feather(a, p, anklet, [0, i * .021, 0], [side * (.19 - i * .021), .13 + .027 * i, -.02], .032, p.gold, p.bronze);
    }
  }
}

function skirt(a, p, parent, god, model) {
  const hem = { poseidon: .54, daedalus: 1.37, hermes: 1.24, hephaestus: 1.27, athena: .63, apollo: .97 }[god];
  const gather = god === 'apollo' ? -.20 : .13;
  function point(angle, q, relief = 0) {
    const strength = .44 + .57 * (1 - q);
    const furrow = angle * 10 + q * 2.75 + Math.sin(angle * 2 + q * Math.PI) * .82;
    const ripple = (Math.sin(furrow) + .23 * Math.cos(furrow * 2)) * .119 + Math.cos(angle * 5 - q * 3.3) * .055;
    const path = Math.pow(q, .88);
    const rad = .707 - path * .26 + .036 * (1 - q) * Math.sin(Math.PI * q * 3);
    const rx = rad * model.build;
    const rz = rad * .659;
    const x0 = (1 - q) * .083 + Math.sin(Math.PI * q * 2) * .026;
    const wl = Math.sin(angle) * gather + .05 * Math.sin(angle * 3 + .35) + .023 * Math.sin(furrow);
    return [x0 + (rx * (1 + ripple * strength) + relief) * Math.sin(angle), hem + (2.101 - hem) * q + wl * (1 - q) ** 2, .008 + (rz * (1 + ripple * strength) + relief) * Math.cos(angle)];
  }
  const rows = a.lean ? 8 : 16;
  const rings = Array.from({ length: rows + 1 }, (_, row) => [hem + (2.101 - hem) * row / rows, 1, 1]);
  a.mold(parent, p.cloth, rings, (_, angle, row) => point(angle, row / rows), a.lean ? 42 : 86);
  const border = [];
  const tuck = [];
  for (let i = 0; i <= 64; i++) {
    const angle = i / 64 * TAU;
    border.push(point(angle, .013, .012));
    tuck.push(point(angle, .052, .009));
  }
  a.curl(parent, p.bronze, border, .018, .90);
  a.curl(parent, p.weft, tuck, .013, .90);
  for (let i = 0; i < 23; i++) {
    const angle = .13 - i * .266;
    const curve = Array.from({ length: 7 }, (_, row) => {
      const q = row / 6;
      return point(angle - q * .23 + Math.sin(Math.PI * q * 1.35) * .06, .028 + q * (.91 - (i % 4) * .09), .010);
    });
    a.curl(parent, i % 3 === 0 ? p.pleat : p.weft, curve, i % 3 === 0 ? .012 : .009, .28);
  }
  if (!a.lean) {
    for (let i = 0; i < 31; i++) {
      const angle = -1.87 + i * .125;
      const placket = point(angle, .112, .015);
      a.crystal(parent, i % 4 === 0 ? p.glyph : p.gold, placket, [.012, .019, .010], [0, angle, .3]);
      for (let row = 0; row < (i % 4 === 0 ? 5 : 3); row++) {
        const q = .176 + row * .044 + Math.sin(i * .72) * .049;
        const pip = point(angle + .012 * row, q, .009);
        a.crystal(parent, p.weft, pip, [.014, .014 + .006 * (row % 2), .007], [0, angle, (row % 2 ? 1 : -1) * .37]);
      }
    }
  }
  const cross = Array.from({ length: 9 }, (_, i) => point(.88 - i * .117 - .096 * Math.sin(i * .34), i / 8, .020));
  const lining = cross.map(([x, y, z]) => [x - .028, y, z + .009]);
  a.curl(parent, p.pleat, cross, .032, .51);
  a.curl(parent, p.bronze, lining, .012, .87);
  if (god === 'poseidon' || god === 'athena' || god === 'apollo') {
    const longFold = Array.from({ length: 11 }, (_, i) => {
      const q = i / 10;
      return point(-.98 + Math.sin(q * Math.PI * .9) * .49 - .37 * q, q, .022);
    });
    a.curl(parent, p.cloth, longFold, .050, .31);
    a.curl(parent, p.weft, longFold.map(([x, y, z]) => [x + .026, y, z + .014]), .012, .32);
  }
}

function waist(a, p, torso, god, model) {
  const w = model.build;
  a.mold(torso, p.leather, [[1.985, .469 * w, .335], [2, .485 * w, .352], [2.09, .489 * w, .354], [2.115, .466 * w, .335]], null, 24);
  for (const y of [2.008, 2.093]) a.ring(torso, p.bronze, [0, y, 0], .477, .014, [Math.PI / 2, 0, 0], [w, .746, 1]);
  a.oval(torso, p.bronze, [0, 2.051, .357], [.119, .096, .040]);
  a.oval(torso, p.ink, [0, 2.051, .390], [.086, .069, .019]);
  seal(a, torso, p.glyph, god, [0, 2.052, .412], .43);
  for (const side of [-1, 1]) {
    for (let i = 0; i < 4; i++) {
      const turn = .42 + i * .23;
      a.crystal(torso, p.gold, [side * Math.sin(turn) * .49 * w, 2.048, Math.cos(turn) * .353], [.025, .023, .023]);
    }
  }
}

function chestRings(w) {
  return [[1.984, .42 * w, .307], [2.12, .452 * w, .30], [2.31, .445 * w, .302], [2.53, .51 * w, .328], [2.68, .595 * w, .342], [2.82, .65 * w, .31], [2.93, .572 * w, .252], [3.014, .281, .196], [3.088, .181, .158], [3.181, .175, .156], [3.229, .151, .132]];
}

function sculptChest(x, y) {
  const pec = Math.exp(-((Math.abs(x) - .29) ** 2 / .037 + (y - 2.729) ** 2 / .013));
  const ribs = Math.exp(-((Math.abs(x) - .17) ** 2 / .021 + (y - 2.378) ** 2 / .092));
  const sternum = Math.exp(-(x ** 2 / .008 + (y - 2.83) ** 2 / .013));
  return .052 * pec + .026 * ribs - .022 * sternum;
}

function drapePoint(profile, x, y, relief = 0) {
  const row = Math.max(0, Math.min(profile.length - 2, profile.findIndex(ring => ring[0] >= y) - 1));
  const [a, b] = [profile[row], profile[row + 1]];
  const t = Math.max(0, Math.min(1, (y - a[0]) / (b[0] - a[0])));
  const rx = a[1] + t * (b[1] - a[1]);
  const rz = a[2] + t * (b[2] - a[2]);
  const angle = Math.asin(Math.min(.987, Math.max(-.987, x / rx)));
  return [Math.sin(angle) * (rx + relief * .6), y, Math.cos(angle) * (rz + sculptChest(x, y)) + relief];
}

function torsoCloth(a, p, torso, god, model) {
  const w = model.build;
  const profile = chestRings(w);
  const artisan = god === 'daedalus' || god === 'hephaestus';
  const armor = god === 'athena';
  const chest = artisan ? p.cloth : p.skin;
  // Exposed neck is a separate volume on the tunics and blends into the bare chests.
  a.mold(torso, chest, artisan ? profile.slice(0, 8) : profile, ([x, y, z], angle) => [x, y, z + Math.max(0, Math.cos(angle)) * sculptChest(x, y)]);
  if (artisan) {
    a.mold(torso, p.skin, profile.slice(7));
    artisanCloth(a, p, torso, god, w, profile);
  }
  else if (armor) cuirass(a, p, torso, w);
  else drape(a, p, torso, god, w, profile);
  waist(a, p, torso, god, model);
  if (god === 'hermes') satchel(a, p, torso, profile);
  if (god === 'poseidon') conch(a, p, torso);
}

function conch(a, p, torso) {
  const shell = a.group(torso, 'Conch charm', [.567, 1.849, .251]);
  shell.rotation.set(.16, .31, .43);
  a.curl(shell, p.bronze, [[-.046, .261, -.041], [-.121, .215, -.014], [-.091, .13, .052], [0, .136, .039]], .018);
  a.mold(shell, p.hairLight, [[-.210, .009, .026], [-.165, .081, .059], [-.090, .13, .088], [.012, .134, .104], [.072, .118, .086], [.133, .091, .074], [.176, .072, .047], [.221, .028, .025], [.237, .005, .008]], ([x, y, z], angle) => {
    const rib = 1 + Math.sin(angle * 9 + y * 42) * .10;
    return [x * rib + y * .23, y, z * rib];
  }, 27);
  a.oval(shell, p.blush, [.070, -.076, .057], [.089, .121, .055], [0, .30, -.38]);
  a.curl(shell, p.bronze, [[.10, .095, .068], [.142, .037, .094], [.149, -.027, .112], [.136, -.092, .103], [.081, -.157, .089]], .024, .52);
  a.crystal(shell, p.glyph, [.069, .172, .057], [.019, .029, .017]);
}

function drape(a, p, torso, god, w, profile) {
  // A single swept band wraps across the belly into the right clasp. Its longitudinal
  // corrugation is geometric so the folds read from room light at any viewing angle.
  const path = [[-.37 * w, 2.131, .36], [-.32 * w, 2.227, .49], [-.16 * w, 2.342, .53], [.014 * w, 2.485, .49], [.208 * w, 2.665, .415], [.386 * w, 2.803, .34], [.488 * w, 2.907, .26]];
  const points = [];
  for (let i = 0; i < (path.length - 1) * 3; i++) {
    const j = Math.floor(i / 3);
    const t = (i % 3) / 3;
    points.push(path[j].map((v, axis) => v * (1 - t) + path[j + 1][axis] * t));
  }
  points.push(path.at(-1));
  const positions = [];
  const indices = [];
  const uvs = [];
  const subdivisions = 14;
  const at = (row, t) => {
    const [x, y, width] = points[row];
    const offset = (t - .50) * width;
    const pleat = Math.sin(t * TAU * 4 + row * .075) * .012 + Math.sin(t * TAU * 2 - row * .105) * .006;
    return drapePoint(profile, x + offset * .61, y - offset * .77, .044 + pleat);
  };
  for (let row = 0; row < points.length; row++) {
    for (let i = 0; i <= subdivisions; i++) {
      const t = i / subdivisions;
      positions.push(...at(row, t));
      uvs.push(t, row / (points.length - 1));
      if (i === subdivisions || row === points.length - 1) continue;
      const a = row * (subdivisions + 1) + i;
      const b = a + subdivisions + 1;
      indices.push(a, a + 1, b, a + 1, b + 1, b);
    }
  }
  a.mesh(torso, a.surface(positions, indices, uvs), p.cloth);
  for (let i = 0; i <= 7; i++) {
    const t = i / 7;
    const seam = points.filter((_, i) => i % 2 === 0).map((_, i) => {
      const row = i * 2;
      const [x, y, z] = at(row, t);
      return [x, y, z + .002];
    });
    const edge = i === 0 || i === 7;
    a.curl(torso, edge ? p.bronze : p.pleat, seam, edge ? .011 : .006, .78);
  }
  for (let i = 3; i < points.length - 2; i += 2) {
    for (const t of [.07, .92]) {
      const [x, y, z] = at(i, t);
      a.crystal(torso, i % 3 === 0 ? p.glyph : p.gold, [x, y, z + .010], [.011, .017, .009], [0, 0, -.63]);
    }
  }
  for (let i = 0; i < 9; i++) {
    const t = i / 8;
    const x = (.27 + t * .48) * w;
    a.curl(torso, i % 3 ? p.cloth : p.pleat, [[(.38 + .12 * t) * w, 2.945, .204], [x, 2.969 - t * .13, -.069], [x + .09, 2.774 - t * .21, -.183], [x + .095, 2.43 - t * .2, -.29], [x - .065 - t * .09, 2.14 - t * .35, -.382]], .072, .30);
  }
  const crest = drapePoint(profile, .476 * w, 2.861, .108);
  a.oval(torso, p.bronze, crest, [.132, .135, .064]);
  a.ring(torso, p.gold, [crest[0], crest[1], crest[2] + .05], .093, .014);
  seal(a, torso, p.glyph, god, [crest[0], crest[1], crest[2] + .073], .50);
  if (god === 'poseidon' || god === 'apollo') {
    const chain = [[-.25, 2.988], [-.198, 2.823], [-.057, 2.695], [.14, 2.81], [.257, 2.968]].map(([x, y]) => drapePoint(profile, x, y, .047));
    a.curl(torso, p.gold, chain, .014);
    a.crystal(torso, p.glyph, [chain[2][0], chain[2][1] - .044, chain[2][2]], [.030, .049, .020]);
  }
}

function artisanCloth(a, p, torso, god, w, profile) {
  const heavy = god === 'hephaestus';
  a.curl(torso, p.weft, [[-.235, 3.003, -.113], [-.256, 3.005, .023], [-.190, 2.968, .160], [0, 2.952, .235], [.190, 2.968, .160], [.256, 3.005, .023], [.235, 3.003, -.113]], .024);
  for (const side of [-1, 1]) {
    for (let i = 0; i < 5; i++) {
      const x = side * (.11 + i * .090) * w;
      const rib = [[x, 2.93 - i * .01], [x, 2.82 - i * .01], [x, 2.70], [x * .93, 2.55], [x * .86, 2.39], [x * .94, 2.14]].map(([x, y]) => drapePoint(profile, x, y, .012));
      a.curl(torso, p.pleat, rib, .011, .67);
    }
    const strap = side * (heavy ? .31 : .274) * w;
    const harness = [[strap, 2.178], [strap * .87, 2.40], [strap * .83, 2.515], [strap * .86, 2.657], [strap, 2.795], [strap * 1.09, 2.949]].map(([x, y]) => drapePoint(profile, x, y, .044));
    a.curl(torso, p.edge, [...harness, [strap * 1.12, 2.899, -.18]], .047, .80);
    a.oval(torso, p.gold, [harness[3][0], harness[3][1], harness[3][2] + .043], [.038, .042, .013]);
    a.box(torso, p.leather, [side * .35 * w, 1.953, .355], [.195, .283, .114], [0, side * .31, side * -.13]);
    for (let i = 0; i < 3; i++) {
      const x = side * (.298 + .05 * i) * w;
      a.rod(torso, i % 2 ? p.slate : p.bronze, [x, 1.975, .411], [x - side * .047, 2.158 + .031 * i, .414], .016);
      a.crystal(torso, p.gold, [x - side * .045, 2.163 + .031 * i, .417], [.021, .031, .016]);
    }
  }
  a.mold(torso, p.leather, [[heavy ? 1.23 : 1.44, .315 * w, .100, .026, .308], [1.75, .328 * w, .105, .006, .322], [2.08, .347 * w, .091, 0, .329], [2.42, .302 * w, .090, 0, .327], [2.555, .238 * w, .060, 0, .335], [2.56, .001, .001, 0, .335]], null, 24);
  a.box(torso, p.edge, [0, 2.367, .427], [.356 * w, .224, .028], [-.06, 0, 0]);
  a.box(torso, p.leather, [0, 2.372, .448], [.313 * w, .180, .021], [-.06, 0, 0]);
  seal(a, torso, p.glyph, god, [0, 2.37, .467], .47);
  for (const side of [-1, 1]) {
    a.curl(torso, p.bronze, [[side * .236 * w, 2.54, .348], [side * .277 * w, 2.39, .393], [side * .303 * w, 2.07, .394], [side * .29 * w, 1.75, .382], [side * .281 * w, heavy ? 1.28 : 1.46, .357]], .014, .85);
  }
  if (!heavy) {
    const scroll = a.group(torso, 'Rolled plan', [-.394, 1.924, .374]);
    scroll.rotation.set(-.11, .20, -.72);
    a.rod(scroll, p.gold, [0, -.248, 0], [0, .234, 0], .077);
    a.rod(scroll, p.ink, [0, -.253, 0], [0, .238, 0], .042);
    a.rod(scroll, p.edge, [0, -.062, 0], [0, .022, 0], .085);
    for (const y of [-.249, .237]) a.ring(scroll, p.bronze, [0, y, 0], .064, .012, [Math.PI * .5, 0, 0]);
  }
}

function cuirass(a, p, torso, w) {
  a.mold(torso, p.slate, [[2.107, .474 * w, .361], [2.264, .484 * w, .359], [2.56, .577 * w, .428], [2.71, .675 * w, .420], [2.829, .686 * w, .377], [2.937, .643 * w, .300]], ([x, y, z], angle, row) => {
    // Scooped collar drops across the sternum and rises toward the shoulder guards.
    const scoop = row === 5 ? .169 : row === 4 ? .071 : 0;
    return [x, y - scoop * Math.max(0, Math.cos(angle)) ** 2, z];
  }, 36);
  a.curl(torso, p.gold, [[-.623 * w, 2.902, .130], [-.539 * w, 2.846, .201], [-.398 * w, 2.824, .265], [-.198 * w, 2.789, .318], [0, 2.776, .384], [.198 * w, 2.789, .318], [.398 * w, 2.824, .265], [.539 * w, 2.846, .201], [.623 * w, 2.902, .130]], .022);
  a.curl(torso, p.bronze, [[-.562 * w, 2.782, .227], [-.403 * w, 2.636, .355], [0, 2.56, .444], [.403 * w, 2.636, .355], [.562 * w, 2.782, .227]], .016);
  a.oval(torso, p.bronze, [0, 2.694, .390], [.182, .167, .054]);
  a.oval(torso, p.ink, [0, 2.694, .436], [.153, .139, .023]);
  seal(a, torso, p.glyph, 'athena', [0, 2.691, .46], .85);
  for (let i = -3; i <= 3; i++) {
    const x = i * .105 * w;
    const z = .329 - Math.abs(i) * .016;
    a.crystal(torso, p.bronze, [x, 2.175 - Math.abs(i) * .021, z], [.079, .228, .045], [.12, i * .14, i * .045]);
    a.crystal(torso, p.gold, [x, 2.237 - Math.abs(i) * .018, z + .042], [.023, .033, .013]);
  }
}

function satchel(a, p, torso, profile) {
  const strap = [[-.38, 2.891, .053], [-.29, 2.81, .061], [-.23, 2.72, .074], [-.128, 2.606, .114], [-.025, 2.52, .119], [.115, 2.383, .111], [.246, 2.260, .092], [.348, 2.176, .098], [.442, 2.054, .127]];
  const path = strap.map(([x, y, z]) => drapePoint(profile, x, y, z));
  path.push([.481, 1.954, .363]);
  a.curl(torso, p.leather, path, .040);
  a.curl(torso, p.bronze, path.map(([x, y, z]) => [x + .020, y + .007, z + .026]), .008);
  const bag = a.group(torso, '', [.45, 1.892, .279]);
  bag.rotation.z = -.22;
  bag.rotation.y = .25;
  a.oval(bag, p.leather, [0, -.022, 0], [.224, .219, .129]);
  a.oval(bag, p.edge, [0, .061, .09], [.205, .132, .075]);
  a.curl(bag, p.bronze, [[-.174, .067, .134], [-.091, -.031, .161], [0, -.048, .167], [.094, -.028, .161], [.175, .067, .136]], .013);
  a.oval(bag, p.gold, [0, .027, .17], [.039, .047, .014]);
}

function face(a, p, head, god, model) {
  const { jaw, temple, gaze, eyeWidth } = {
    poseidon: { jaw: 1.07, temple: 1.03, gaze: -.004, eyeWidth: .84 },
    daedalus: { jaw: .97, temple: .99, gaze: .005, eyeWidth: .88 },
    hermes: { jaw: .92, temple: 1.01, gaze: .009, eyeWidth: .91 },
    hephaestus: { jaw: 1.14, temple: 1.07, gaze: -.008, eyeWidth: .81 },
    athena: { jaw: .88, temple: .96, gaze: .004, eyeWidth: .99 },
    apollo: { jaw: 1.045, temple: .97, gaze: 0, eyeWidth: .86 },
  }[god];
  const wide = temple;
  const profile = [[.018, .035, .053, 0, .012], [.044, .116, .101, 0, .031], [.083, .165, .140, 0, .017], [.143, .202, .165, 0, .026], [.191, .218, .179, 0, .019], [.237, .231, .185, 0, .017], [.281, .249, .195, 0, .009], [.329, .249, .199], [.376, .251, .206], [.430, .251, .206], [.483, .239, .208], [.532, .211, .189], [.581, .142, .149], [.612, .003, .003]]
    .map(([y, x, ...rest]) => [y, x * (y < .23 ? jaw : wide), ...rest]);
  const skin = a.standard(model.skin, .18, .63);
  const surface = a.mold(head, skin, profile, (point, angle) => {
    const [x, y, z] = point;
    const front = Math.max(0, Math.cos(angle));
    const eyeSocket = Math.exp(-((Math.abs(x) - .112) ** 2 / .0024 + (y - .345) ** 2 / .0019));
    const cheekbone = Math.exp(-((Math.abs(x) - .156) ** 2 / .005 + (y - .269) ** 2 / .0015));
    const muzzle = Math.exp(-(x ** 2 / .011 + (y - .171) ** 2 / .002));
    return [x, y, z + front * (.033 * cheekbone - .028 * eyeSocket + .026 * muzzle)];
  }, a.lean ? 28 : 44);
  surface.name = 'guide-face-uv';
  surface.userData.frontUV = [.305, .07, .695, .86];
  for (const side of [-1, 1]) {
    const ear = [side * .243 * wide, .282, .018];
    a.oval(head, p.skin, ear, [.058, .088, .044], [-.14, side * .34, side * -.19]);
    a.oval(head, p.blush, [ear[0] + side * .012, .294, .056], [.027, .048, .013], [0, side * .30, -side * .2]);
    a.oval(head, p.skin, [ear[0] + side * .007, .253, .053], [.033, .033, .020]);
  }
  a.mold(head, p.skin, [[.208, .034, .018, 0, .218], [.232, .052, .032, 0, .239], [.257, .052, .058, 0, .252], [.287, .037, .051, 0, .237], [.332, .028, .040, 0, .214], [.383, .034, .032, 0, .201], [.433, .017, .012, 0, .2]], null, 20);
  for (const side of [-1, 1]) {
    a.oval(head, p.skin, [side * .044, .238, .232], [.033, .025, .040]);
    a.oval(head, p.lip, [side * .036, .230, .265], [.014, .006, .013], [0, side * .24, -side * .16]);
  }
  const eyes = [];
  for (const side of [-1, 1]) {
    const eye = a.group(head, `Eye ${side === 1 ? 'right' : 'left'}`, [side * .105 * wide, .340, .164]);
    eye.rotation.y = side * .21;
    eye.rotation.z = side * gaze * 11;
    eye.scale.x = eyeWidth;
    a.oval(eye, p.blush, [0, .001, .013], [.069, .037, .038]);
    a.oval(eye, p.eye, [0, -.001, .035], [.058, .025, .019]);
    const iris = a.group(eye, '', [side * -.005, -.001, .050]);
    a.oval(iris, p.pupil, [0, 0, 0], [.023, .024, .009]);
    a.oval(iris, p.eye, [-.005, .007, .008], [.004, .0045, .002]);
    a.curl(eye, p.lip, [[-.060, -.003, .041], [-.035, .016, .054], [0, .022, .053], [.040, .015, .052], [.063, -.004, .037]], god === 'athena' ? .009 : .006, .76);
    a.curl(eye, p.skin, [[-.058, -.007, .037], [-.034, -.019, .053], [0, -.023, .052], [.040, -.018, .048], [.062, -.007, .034]], .008, .64);
    const brow = a.group(head, `Brow ${side === 1 ? 'right' : 'left'}`, [side * .105 * wide, .379, .174]);
    a.curl(brow, p.hair, [[side * -.065, -.005, .027], [side * -.033, .010, .033], [side * .013, .013, .032], [side * .071, -.004, .017]], god === 'poseidon' ? .020 : .013, .33);
    if (god === 'poseidon' || god === 'daedalus') {
      a.curl(head, p.blush, [[side * .164, .307, .170], [side * .193, .300, .151], [side * .209, .292, .136]], .006, .44);
      a.curl(head, p.blush, [[side * .163, .289, .173], [side * .199, .273, .150], [side * .208, .256, .126]], .005, .48);
    }
    eyes.push({ eye, iris, brow, side });
  }
  const mouth = sculptMouth(a, p, head);
  function perform(pose, time) {
    const blink = 1 - .91 * Math.exp(-(((time % 4.6) - 3.63) ** 2) / .0045);
    for (const { eye, iris, brow, side } of eyes) {
      eye.scale.y = .85 * pose.eye * blink;
      iris.position.x = pose.yaw * .039 + side * -.005;
      brow.position.y = .377 - pose.brow * .035 + side * .075 * pose.roll;
      brow.rotation.z = pose.brow * side * .43;
    }
    mouth(pose.mouth, pose.smile);
  }
  return { perform, mouth };
}

function sculptMouth(a, p, head) {
  const segments = 14;
  const positions = new Float32Array((segments + 1) * 5 * 3);
  const uvs = new Float32Array((segments + 1) * 5 * 2);
  const indices = [[], [], []];
  for (let i = 0; i <= segments; i++) {
    for (let row = 0; row < 5; row++) {
      const index = row * (segments + 1) + i;
      uvs[index * 2] = i / segments;
      uvs[index * 2 + 1] = row / 4;
      if (i === segments || row === 4) continue;
      const nextRow = index + segments + 1;
      const band = row === 0 || row === 3 ? 0 : row;
      indices[band].push(index, index + 1, nextRow, index + 1, nextRow + 1, nextRow);
    }
  }
  const geometry = a.surface(positions, indices.flat(), uvs);
  let base = 0;
  for (let m = 0; m < indices.length; m++) {
    geometry.addGroup(base, indices[m].length, m);
    base += indices[m].length;
  }
  const object = a.mesh(head, geometry, [p.lip, p.mouth, p.eye]);
  object.name = 'Expression mouth';
  object.frustumCulled = false;
  const vertices = geometry.getAttribute('position');
  return (amount, expression) => {
    const open = Math.max(0, Math.min(1, amount));
    const smile = Math.max(-1, Math.min(1, expression));
    const width = .086 + smile * .029 - open * .015;
    for (let i = 0; i <= segments; i++) {
      const s = i / segments * 2 - 1;
      const t = Math.sqrt(1 - s * s);
      const z = .226 - .022 * s * s;
      const lip = .149 + smile * .051 * s * s;
      const top = lip + (.007 + open * .023) * t;
      const bottom = lip - (.003 + open * .081) * t;
      const rows = [bottom - .015 * t, bottom, top - Math.min((top - bottom) * .14, .012) * t, top, top + (.014 + .004 * Math.cos(s * Math.PI * 3)) * t];
      for (let row = 0; row < rows.length; row++) {
        vertices.setXYZ(row * (segments + 1) + i, s * width, rows[row], z + (row === 0 || row === 4 ? -.010 : 0));
      }
    }
    vertices.needsUpdate = true;
    geometry.computeVertexNormals();
  };
}

function coiffure(a, p, head, god) {
  const long = god === 'poseidon' || god === 'athena' || god === 'apollo';
  a.mold(head, p.hair, [[.10, .226, .186, 0, -.042], [.395, .265, .220, 0, -.014], [.505, .267, .224, 0, -.013], [.558, .226, .207, 0, -.015], [.614, .17, .145, 0, -.011], [.642, .002, .002, 0, -.01]], ([x, y, z], angle, row) => {
    const front = Math.max(0, Math.cos(angle));
    const buckling = Math.sin(angle * 13 + 1.28 * row) * .024;
    return [x * (1 + buckling), y + (row === 0 ? .371 * front ** .68 : row === 1 ? .074 * front : 0), z - (row === 0 ? front * .023 : 0)];
  }, a.lean ? 30 : 45);
  for (const side of [-1, 1]) {
    for (let i = 0; i < 7; i++) {
      const angle = side * (.20 + i * .318);
      const x = Math.sin(angle);
      const z = Math.cos(angle);
      const strand = [[x * .115 + side * .03, .601, z * .105], [x * .213, .567, z * .174], [x * .251 + side * .015, .478, z * .196], [x * .258 - side * .024, .36 - i * .031, z * .201]];
      if (i < 3) strand[3][1] += long ? .104 : .127;
      if (long && i > 1) {
        const length = god === 'poseidon' ? .58 : .44;
        strand.push([side * (.272 + .019 * i), .184 - .03 * i, z * .193 - .054]);
        strand.push([side * (.24 + .031 * i), .011 - .025 * i, z * .172 - .030]);
        strand.push([side * (.22 + .034 * i) + .052 * Math.sin(i), .35 - length - .052 * i, z * .135 - .061]);
      }
      a.curl(head, p.hair, strand, long ? .038 : .044, .19);
      if (!a.lean || i % 2 === 0) a.curl(head, p.hairLight, strand.map(([x, y, z]) => [x + side * .017, y + .005, z + .029]), .012, .25);
    }
    if (god === 'poseidon') {
      // Broad temple locks break into narrower S-shaped ringlets behind the shoulder.
      for (let i = 0; i < (a.lean ? 4 : 7); i++) {
        const y = i * .022;
        const x = i * .019;
        const z = i * -.036;
        const curl = [[side * (.237 + x * .34), .546 - y, .089 + z], [side * (.287 + x * .39), .406 - y, .102 + z], [side * (.245 + x * .81), .268 - y, .110 + z], [side * (.340 + x * .85), .138 - y, .155 + z], [side * (.297 + x * .96), .022 - y, .134 + z], [side * (.403 + x), -.114 - y, .173 + z], [side * (.444 + x * .86), -.228 - y * 1.65, .132 + z], [side * (.391 + x * .85), -.302 - y * 1.7, .147 + z], [side * (.433 + x * .81), -.369 - y * 1.65, .131 + z]];
        a.curl(head, p.hair, curl, .051 - i * .0025, .16);
        a.curl(head, p.hairLight, curl.map(([x, y, z]) => [x + side * .014, y, z + .041]), .011 - i * .0008, .20);
      }
    }
  }
}

function beard(a, p, head, god) {
  if (god !== 'poseidon' && god !== 'hephaestus' && god !== 'daedalus') return;
  const long = god === 'poseidon';
  const end = long ? -.59 : god === 'hephaestus' ? -.168 : -.072;
  a.oval(head, p.hair, [0, end * .30 + .043, .126], [long ? .223 : .186, long ? .303 : .133, .121]);
  for (const side of [-1, 1]) {
    a.curl(head, p.hair, [[side * .011, .212, .272], [side * .052, .203, .271], [side * .103, .163, .239], [side * .131, .124, .204], [side * .167, .130, .177]], long ? .035 : .028, .58);
    a.curl(head, p.hairLight, [[side * .016, .225, .278], [side * .063, .210, .278], [side * .104, .173, .253], [side * .134, .150, .227]], .011, .40);
    for (let i = 0; i < (a.lean ? 5 : 8); i++) {
      const x = .027 + i * .026;
      const y = .078 + i * .022;
      const z = .247 - i * .012;
      const waves = [[side * x, y, z], [side * (x + .019), y * .42, z + .021], [side * (x - .008 - .021 * Math.cos(i)), end * .29, z + .034], [side * (x + .025 + .014 * Math.sin(i)), end * .52, z + .047 - i * .003], [side * (x - .012 + .023 * Math.sin(i * .87)), end * (.81 - i * .033), z + .027 - i * .006], [side * (x + .031 * Math.cos(i * .62)), end * (1 - i * .072), z - .061 - i * .008]];
      a.curl(head, p.hair, waves, long ? .052 : .037, .075);
      a.curl(head, p.hairLight, waves.map(([x, y, z], j) => [x + side * (.006 + .009 * Math.sin(j * 1.15)), y + .009, z + (long ? .038 : .022)]), long ? .013 : .009, .10);
      if (long && i % 2 === 0 && !a.lean) {
        const tendril = waves.slice(2).map(([x, y, z], j) => [x + side * (.028 - j * .007), y + j * .018, z + .018 + .006 * Math.sin(j)]);
        a.curl(head, p.hairLight, tendril, .009, .065);
      }
    }
    a.curl(head, p.hair, [[side * .236, .333, .073], [side * .229, .254, .105], [side * .201, .161, .160], [side * .168, .067, .205]], .043, .87);
  }
}

function feather(a, p, parent, root, tip, width, vane = p.pleat, quill = p.bronze) {
  const length = Math.hypot(tip[0] - root[0], tip[1] - root[1]);
  const ux = -(tip[1] - root[1]) / length;
  const uy = (tip[0] - root[0]) / length;
  const steps = a.lean ? 5 : 9;
  const positions = [];
  const indices = [];
  const uvs = [];
  const center = t => [root[0] * (1 - t) + tip[0] * t, root[1] * (1 - t) + tip[1] * t, root[2] * (1 - t) + tip[2] * t + width * .25 * Math.sin(Math.PI * t)];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const [x, y, z] = center(t);
    const w = width * (Math.sin(Math.PI * t) ** .65 * (1.17 - .51 * t) + .008);
    for (let j = 0; j < 4; j++) {
      const across = j % 2 ? 0 : (j === 0 ? -w : w * .79);
      const relief = (j === 1 ? .23 : j === 3 ? -.16 : -.036) * w;
      positions.push(x + ux * across, y + uy * across, z + relief);
      uvs.push(j / 4, t);
      if (i === steps) continue;
      const k = i * 4 + j;
      const neighbor = i * 4 + (j + 1) % 4;
      indices.push(k, k + 4, neighbor, neighbor, k + 4, neighbor + 4);
    }
  }
  a.mesh(parent, a.surface(positions, indices, uvs), vane);
  const ridge = [.04, .34, .59, .81, .96].map(t => {
    const [x, y, z] = center(t);
    return [x, y, z + width * .26 * Math.sin(Math.PI * t) + .002];
  });
  a.curl(parent, quill, ridge, width * .10, .14);
  if (!a.lean && width > .095) {
    for (let i = 1; i <= 5; i++) {
      const t = i * .122;
      const [x, y, z] = center(t);
      const end = center(t + .137);
      const w = width * .60 * Math.sin(Math.PI * t);
      for (const side of [-1, 1]) {
        a.rod(parent, quill, [x, y, z + w * .39], [end[0] + ux * w * side, end[1] + uy * w * side, end[2] + w * .10], .0043);
      }
    }
  }
}

function inventorWings(a, p, torso) {
  const wings = [];
  for (const side of [-1, 1]) {
    const wing = a.group(torso, `Wing ${side === 1 ? 'right' : 'left'}`, [side * .466, 2.72, -.289]);
    a.curl(wing, p.bronze, [[0, -.11, 0], [side * .16, .235, -.047], [side * .39, .423, -.118], [side * .618, .393, -.126], [side * .822, .112, -.071], [side * .922, -.17, -.034]], .047, .59);
    const featherCount = a.lean ? 8 : 13;
    for (let i = featherCount - 1; i >= 0; i--) {
      const t = i / (featherCount - 1);
      const x = .14 + t * .66;
      const y = .12 + .33 * Math.sin(t * Math.PI * .97);
      const z = -.09 - t * .074;
      feather(a, p, wing, [side * x, y, z], [side * (x + .22 + .22 * Math.sin(t * Math.PI)), -.90 + .14 * t + .25 * Math.cos(t * Math.PI), z + .099], .107 + t * .018, i % 3 ? p.cloth : p.pleat, i % 3 ? p.pleat : p.bronze);
    }
    for (let i = 0; i < (a.lean ? 6 : 9); i++) {
      const t = i / (a.lean ? 5 : 8);
      const x = .14 + t * .67;
      const y = .14 + .316 * Math.sin(t * Math.PI * .94);
      feather(a, p, wing, [side * x, y, -.04], [side * (x + .202), y - .43 - t * .18, .055], .081, i % 2 ? p.slate : p.pleat, p.bronze);
    }
    for (let i = 0; i < 5; i++) {
      const x = .13 + i * .15;
      const y = .15 + .29 * Math.sin(i / 5 * Math.PI);
      feather(a, p, wing, [side * x, y, .035], [side * (x + .095), y - .239, .088], .069, p.pleat, p.gold);
    }
    a.oval(wing, p.bronze, [side * .136, .132, .06], [.12, .147, .075]);
    a.ring(wing, p.gold, [side * .136, .132, .125], .075, .012);
    a.crystal(wing, p.glyph, [side * .135, .133, .143], [.031, .049, .032]);
    wings.push({ wing, side });
  }
  return wings;
}

function headgear(a, p, head, god) {
  if (god === 'poseidon') {
    for (const side of [-1, 1]) {
      a.curl(head, p.bronze, [[0, .557, .226], [side * .106, .553, .222], [side * .216, .535, .156], [side * .251, .508, .034], [side * .227, .507, -.134]], .034, .92);
      for (let i = 0; i < 5; i++) {
        const angle = side * (.22 + i * .29);
        const x = .249 * Math.sin(angle);
        const z = .216 * Math.cos(angle);
        const y = .549 - i * .008;
        a.oval(head, p.slate, [x, y, z + .015], [.040, .034, .032], [0, angle, 0]);
        a.crystal(head, i % 2 ? p.gold : p.bronze, [x * 1.145, y + .094, z + .016], [.043, .111 - i * .008, .045], [angle * .17, angle, -angle * .43]);
        a.crystal(head, p.glyph, [x, y, z + .043], [.014, .016, .012], [0, angle, 0]);
      }
    }
    a.crystal(head, p.gold, [0, .659, .238], [.069, .151, .059]);
    a.crystal(head, p.glyph, [0, .581, .294], [.041, .058, .024]);
    return;
  }
  if (god === 'apollo') {
    for (const side of [-1, 1]) {
      a.curl(head, p.gold, [[0, .526, .232], [side * .122, .532, .218], [side * .218, .532, .133], [side * .26, .530, .014], [side * .204, .553, -.155]], .018, .85);
      for (let i = 0; i < 9; i++) {
        const angle = .128 + i * .191;
        const x = side * .251 * Math.sin(angle);
        const z = .224 * Math.cos(angle);
        const arch = .589 + Math.sin(i / 8 * Math.PI) * .079;
        feather(a, p, head, [x, .53, z + .017], [x + side * (.067 - i * .002), arch, z + .043], .039, i % 3 ? p.gold : p.bronze, p.gold);
        if (i % 3 === 0) a.oval(head, p.bronze, [x, .521, z + .027], [.025, .021, .026]);
      }
    }
    a.crystal(head, p.glyph, [0, .554, .259], [.057, .080, .027]);
    return;
  }
  if (god === 'daedalus') {
    a.curl(head, p.leather, [[-.248, .436, .090], [-.177, .477, .183], [0, .484, .216], [.184, .474, .178], [.254, .426, .055]], .032, .93);
    for (const side of [-1, 1]) {
      a.oval(head, p.ink, [side * .111, .479, .229], [.081, .063, .034], [0, side * .22, 0]);
      a.ring(head, p.bronze, [side * .111, .479, .254], .063, .014, [0, side * .22, 0], [1.11, .87, 1]);
      a.crystal(head, p.glyph, [side * .111, .483, .269], [.024, .017, .010]);
    }
    return;
  }
  const warrior = god === 'athena';
  const smith = god === 'hephaestus';
  const dome = warrior ? p.bronze : p.slate;
  a.mold(head, dome, [[.421, .264, .218], [.461, .279, .235], [.538, .265, .23], [.610, .224, .201], [.660, .170, .149], [.695, .090, .083], [.710, .006, .005]], ([x, y, z], angle, row) => [x, y + (row < 2 ? Math.cos(angle) * .077 : 0), z]);
  for (const side of [-1, 1]) {
    a.curl(head, p.gold, [[0, .497, .235], [side * .132, .478, .215], [side * .237, .447, .142], [side * .269, .426, .014], [side * .214, .379, -.129]], .026, .70);
    if (warrior) {
      a.crystal(head, p.bronze, [side * .219, .364, .129], [.092, .213, .081], [0, side * .52, side * -.23]);
      a.curl(head, p.gold, [[side * .247, .435, .12], [side * .275, .351, .131], [side * .217, .211, .157]], .020, .22);
      a.crystal(head, p.glyph, [side * .246, .310, .200], [.019, .043, .010]);
    } else if (smith) {
      a.oval(head, p.leather, [side * .245, .351, .063], [.073, .115, .071]);
      a.oval(head, p.gold, [side * .280, .373, .121], [.023, .028, .023]);
    } else {
      const mount = a.group(head, '', [side * .238, .453, .025]);
      a.oval(mount, p.bronze, [side * .014, .034, .020], [.075, .076, .045]);
      for (let i = 0; i < 6; i++) {
        feather(a, p, mount, [side * .018, i * .015 + .013, i * -.010], [side * (.269 - i * .020), .116 + i * .045, -.068 - .007 * i], .047, i % 2 ? p.gold : p.hairLight, p.bronze);
      }
      a.crystal(mount, p.glyph, [side * .039, .036, .069], [.031, .036, .017]);
    }
  }
  if (!warrior) a.crystal(head, p.gold, [0, .508, .244], [.060, .071, .044]);
  if (warrior) {
    const visor = a.group(head, 'Corinthian brow');
    a.curl(visor, p.gold, [[-.223, .354, .168], [-.180, .406, .191], [-.112, .431, .210], [0, .440, .237], [.112, .431, .210], [.180, .406, .191], [.223, .354, .168]], .029);
    a.mold(visor, p.bronze, [[.250, .014, .011, 0, .296], [.276, .029, .017, 0, .294], [.336, .027, .019, 0, .269], [.409, .040, .034, 0, .237], [.470, .058, .042, 0, .217], [.499, .010, .013, 0, .217]], null, 16);
    a.curl(visor, p.gold, [[0, .271, .310], [0, .326, .296], [0, .385, .282], [0, .45, .265], [0, .492, .231]], .013, .71);
    const crest = a.group(head, 'Horsehair crest');
    crest.rotation.y = .19;
    for (const side of [-1, 1]) {
      const x = side * .052;
      a.curl(crest, p.bronze, [[x, .606, .199], [x, .699, .132], [x, .737, 0], [x, .681, -.169], [x, .598, -.235]], .044, .78);
      a.curl(crest, p.gold, [[x, .634, .201], [x, .726, .129], [x, .763, 0], [x, .706, -.169], [x, .613, -.235]], .019, .70);
      for (let i = 0; i < (a.lean ? 11 : 18); i++) {
        const t = i / (a.lean ? 10 : 17);
        const z = .178 - t * .430;
        const arch = Math.sin(Math.PI * (t * .89 + .06));
        const trail = .049 + t * .109;
        a.curl(crest, i % 3 ? p.cloth : p.pleat, [[x, .630 + .095 * arch, z], [x * 1.08, .736 + .121 * arch, z - trail * .48], [x * 1.16, .725 + .125 * arch, z - trail]], .028, .57);
      }
    }
  } else if (smith) {
    a.box(head, p.ink, [0, .546, .236], [.312, .108, .043], [-.11, 0, 0]);
    a.box(head, p.bronze, [0, .556, .259], [.279, .061, .018]);
    a.box(head, p.glyph, [0, .555, .270], [.178, .017, .007]);
  }
}

function implement(a, p, weapon, god) {
  if (god === 'poseidon') {
    a.rod(weapon, p.slate, [0, -1.64, 0], [0, .74, 0], .035);
    a.rod(weapon, p.bronze, [0, .72, 0], [0, 1.24, 0], .052);
    a.crystal(weapon, p.gold, [0, 1.274, 0], [.080, .174, .071]);
    a.crystal(weapon, p.glyph, [0, 1.24, .06], [.022, .061, .012]);
    a.crystal(weapon, p.bronze, [0, -1.658, 0], [.047, .104, .047]);
    for (const side of [-1, 1]) {
      const fork = [[0, .616, 0], [side * .115, .681, 0], [side * .193, .797, 0], [side * .239, .966, 0], [side * .243, 1.161, .005]];
      a.curl(weapon, p.bronze, fork, .055, .78);
      a.curl(weapon, p.gold, fork.map(([x, y, z]) => [x, y, z + .041]), .020, .72);
      a.crystal(weapon, p.gold, [side * .244, 1.195, .007], [.061, .137, .064], [0, 0, side * -.04]);
      a.crystal(weapon, p.glyph, [side * .205, .838, .058], [.018, .040, .013]);
    }
    for (const y of [-1.21, -.66, -.58, .37, .58, .64]) a.ring(weapon, p.gold, [0, y, 0], .041, .013, [Math.PI * .5, 0, 0]);
  } else if (god === 'daedalus') {
    a.ring(weapon, p.bronze, [0, .459, 0], .078, .023);
    a.oval(weapon, p.ink, [0, .319, 0], [.088, .093, .041]);
    a.oval(weapon, p.gold, [0, .319, .042], [.038, .040, .015]);
    for (const side of [-1, 1]) {
      a.curl(weapon, p.bronze, [[side * .042, .348, 0], [side * .107, .18, 0], [side * .165, -.126, 0], [side * .241, -.52, 0]], .035, .29);
      a.curl(weapon, p.gold, [[side * .049, .337, .024], [side * .111, .17, .035], [side * .174, -.130, .023], [side * .241, -.506, .01]], .011, .15);
      a.crystal(weapon, p.glyph, [side * .123, .053, .031], [.016, .041, .013], [0, 0, side * .20]);
    }
    a.rod(weapon, p.bronze, [-.153, -.102, 0], [.153, -.102, 0], .018);
    a.oval(weapon, p.gold, [0, -.102, .003], [.043, .033, .030]);
  } else if (god === 'hermes') {
    a.rod(weapon, p.bronze, [0, -1.15, 0], [0, .966, 0], .036);
    a.oval(weapon, p.gold, [0, .966, 0], [.078, .088, .067]);
    a.crystal(weapon, p.glyph, [0, .966, .060], [.034, .053, .023]);
    for (const side of [-1, 1]) {
      const snake = [];
      for (let i = 0; i <= 22; i++) {
        const t = i / 22;
        const angle = t * TAU * 1.78;
        snake.push([side * Math.sin(angle) * (.031 + t * .112), -.22 + t * 1.04, side * Math.cos(angle) * (.027 + t * .050)]);
      }
      a.curl(weapon, side > 0 ? p.gold : p.bronze, snake, .036, .64);
      const [x, y, z] = snake.at(-1);
      a.oval(weapon, p.gold, [x, y + .009, z], [.057, .036, .030], [0, 0, side * -.24]);
      a.crystal(weapon, p.glyph, [x, y + .016, z + .026], [.014, .012, .007]);
      for (let i = 0; i < 6; i++) {
        feather(a, p, weapon, [side * .038, .837 + i * .015, -.016], [side * (.186 + i * .031), .699 + i * .042, -.023], .037, p.gold, p.bronze);
      }
    }
    a.crystal(weapon, p.gold, [0, -1.163, 0], [.043, .095, .045]);
  } else if (god === 'hephaestus') {
    a.rod(weapon, p.leather, [0, -.89, 0], [0, .637, 0], .059);
    for (let i = 0; i < 10; i++) {
      a.ring(weapon, i % 3 ? p.edge : p.gold, [0, -.342 + i * .052, 0], .057, .010, [Math.PI * .5, 0, .14]);
    }
    a.box(weapon, p.slate, [-.012, .652, 0], [.677, .301, .246]);
    for (const side of [-1, 1]) {
      a.box(weapon, p.bronze, [side * .343 - .012, .672, 0], [.139, .355, .301]);
      a.box(weapon, p.gold, [side * .359 - .012, .671, .148], [.091, .272, .016]);
    }
    a.crystal(weapon, p.ink, [-.012, .651, .126], [.185, .125, .027]);
    seal(a, weapon, p.glyph, god, [-.012, .657, .157], .73);
    a.crystal(weapon, p.bronze, [0, -.887, 0], [.082, .091, .081]);
  } else if (god === 'athena') {
    a.rod(weapon, p.leather, [0, -1.91, 0], [0, .997, 0], .041);
    a.rod(weapon, p.bronze, [0, .687, 0], [0, 1.061, 0], .058);
    a.crystal(weapon, p.gold, [0, 1.197, 0], [.119, .261, .052]);
    a.crystal(weapon, p.glyph, [0, 1.195, .045], [.029, .134, .018]);
    for (const y of [-1.47, -.417, -.303, .28, .829, .885]) a.ring(weapon, p.gold, [0, y, 0], .048, .011, [Math.PI * .5, 0, 0]);
  } else if (god === 'apollo') {
    a.oval(weapon, p.leather, [0, -.372, .020], [.312, .188, .107]);
    a.oval(weapon, p.bronze, [0, -.345, .099], [.284, .145, .047]);
    a.oval(weapon, p.ink, [0, -.336, .141], [.206, .108, .013]);
    a.crystal(weapon, p.glyph, [0, -.329, .158], [.057, .067, .010]);
    for (const side of [-1, 1]) {
      const horn = [[side * .107, -.387, .006], [side * .261, -.261, .027], [side * .331, -.079, .034], [side * .324, .205, .033], [side * .364, .373, .023], [side * .323, .485, .013], [side * .230, .44, .019]];
      a.curl(weapon, p.bronze, horn, .064, .42);
      a.curl(weapon, p.gold, horn.map(([x, y, z]) => [x, y, z + .043]), .025, .48);
      a.oval(weapon, p.gold, [side * .237, .436, .061], [.052, .042, .039]);
    }
    a.rod(weapon, p.gold, [-.332, .276, .055], [.332, .276, .055], .042);
    for (let i = -3; i <= 3; i++) {
      const x = i * .062;
      a.rod(weapon, i % 2 ? p.gold : p.glyph, [x, .276, .105], [x * .57, -.292, .126], .006);
      a.crystal(weapon, p.gold, [x, .286, .107], [.014, .028, .012]);
    }
  }
}

function shield(a, p, parent) {
  a.oval(parent, p.slate, [0, -.12, .12], [.417, .486, .112]);
  a.oval(parent, p.bronze, [0, -.12, .195], [.396, .462, .071]);
  a.oval(parent, p.ink, [0, -.12, .242], [.352, .414, .041]);
  a.ring(parent, p.gold, [0, -.12, .232], .392, .023, [0, 0, 0], [1, 1.155, .7]);
  a.ring(parent, p.bronze, [0, -.12, .267], .312, .021, [0, 0, 0], [1, 1.142, .7]);
  seal(a, parent, p.glyph, 'athena', [0, -.124, .29], 1.56);
  for (const side of [-1, 1]) a.oval(parent, p.gold, [side * .091, -.151, .283], [.036, .031, .013]);
  a.crystal(parent, p.bronze, [0, -.197, .29], [.025, .052, .016]);
  for (let i = 0; i < 11; i++) {
    const angle = i / 11 * TAU;
    a.crystal(parent, p.gold, [.329 * Math.sin(angle), -.12 + .38 * Math.cos(angle), .270], [.020, .026, .016], [0, 0, -angle]);
  }
}

function arm(a, p, parent, god, model, side) {
  const held = side === model.tool;
  const sigilShield = !held && god === 'athena';
  const gauntlet = !held && god === 'hephaestus';
  const scale = model.build;
  const upperLength = .56 + .025 * (scale - 1);
  const lowerLength = .52;
  const shoulder = a.vector([side * .585 * scale, 2.844, .005]);
  const upper = a.group(parent, `Upper arm ${side === 1 ? 'right' : 'left'}`);
  const lower = a.group(parent, `Forearm ${side === 1 ? 'right' : 'left'}`);
  const hand = a.group(parent, `Hand ${side === 1 ? 'right' : 'left'}`);
  const tool = held || sigilShield ? a.group(parent, held ? 'Implement' : 'Shield') : null;
  const sleeve = god === 'daedalus' || god === 'hephaestus';
  a.mold(upper, p.skin, [[-.094, .012, .012], [-.071, .119 * scale, .113 * scale], [.044, .177 * scale, .159 * scale], [.169, .165 * scale, .144 * scale], [.284, .142 * scale, .127 * scale, side * .018], [.382, .124 * scale, .116 * scale, side * .014], [.490, .107 * scale, .099 * scale], [upperLength + .059, .085, .078]], null, 24);
  a.mold(lower, p.skin, [[-.057, .081, .078], [.042, .103, .095], [.170, .115 * scale, .093 * scale], [.276, .092, .079], [.421, .068, .063], [lowerLength + .016, .065, .063]], null, 22);
  const shoulderArmor = god === 'athena' || (side === 1 && !sleeve);
  if (sleeve || shoulderArmor) {
    const end = sleeve ? .370 : .208;
    const base = sleeve ? p.cloth : god === 'athena' ? p.slate : p.cloth;
    a.mold(upper, base, [[-.105, .013, .013], [-.070, .128 * scale, .122 * scale], [.039, .188 * scale, .171 * scale], [.154, .172 * scale, .156 * scale], [end, (sleeve ? .147 : .166) * scale, .149 * scale]], ([x, y, z], angle) => [x * (1 + .042 * Math.sin(angle * 9 + y * 8)), y, z * (1 + .042 * Math.sin(angle * 9 + y * 8))], 26);
    a.ring(upper, p.bronze, [0, end, 0], (sleeve ? .148 : .166) * scale, .019, [Math.PI * .5, 0, 0], [1, .96, 1]);
    for (let i = -2; i <= 2; i++) {
      a.curl(upper, shoulderArmor && god === 'athena' ? p.gold : p.pleat, [[i * .058, -.042, .116 * scale], [i * .066, .081, .170 * scale], [i * .062, end - .008, .141 * scale]], .016, .62);
    }
  }
  const gloves = gauntlet ? p.leather : p.skin;
  if (gauntlet) {
    a.oval(upper, p.bronze, [0, .086, .133], [.157, .187, .096]);
    a.oval(upper, p.slate, [0, .082, .204], [.139, .147, .047]);
    a.ring(upper, p.gold, [0, .081, .232], .118, .022, [0, 0, 0], [1, 1.13, .61]);
    seal(a, upper, p.glyph, god, [0, .081, .261], .52);
    a.mold(lower, p.slate, [[.132, .112, .103], [.173, .129, .114], [.247, .124, .115], [.338, .109, .096], [.449, .091, .083], [.491, .076, .077]], null, 18);
    for (const angle of [-.72, 0, .72, 2.1, 3.14, -2.1]) {
      const z = Math.cos(angle);
      const x = Math.sin(angle);
      a.curl(lower, p.bronze, [[x * .108, .154, z * .105], [x * .128, .214, z * .119], [x * .109, .347, z * .104], [x * .086, .485, z * .079]], .023, .71);
      a.crystal(lower, p.gold, [x * .116, .261, z * .119], [.022, .040, .016], [0, angle, 0]);
    }
    a.ring(lower, p.gold, [0, .167, 0], .118, .021, [Math.PI * .5, 0, 0], [1, .93, 1]);
    a.ring(lower, p.gold, [0, .474, 0], .085, .018, [Math.PI * .5, 0, 0], [1, .92, 1]);
    a.crystal(lower, p.glyph, [0, .340, .119], [.044, .096, .022]);
    a.oval(hand, p.bronze, [0, .099, .036], [.086, .094, .046]);
    a.crystal(hand, p.slate, [0, .094, .072], [.067, .083, .025]);
    a.crystal(hand, p.glyph, [0, .094, .093], [.021, .032, .010]);
  } else {
    a.mold(lower, p.leather, [[.277, .095, .083], [.292, .099, .085], [.430, .075, .070], [.449, .073, .068]], null, 22);
    for (const y of [.285, .338, .435]) a.ring(lower, p.bronze, [0, y, 0], .089 - (y - .3) * .122, .014, [Math.PI * .5, 0, 0], [1, .9, 1]);
    a.crystal(lower, p.glyph, [0, .358, .095], [.033, .062, .016]);
  }
  a.oval(hand, gloves, [0, .09, 0], [.083, .112, .055]);
  a.oval(hand, gloves, [side * -.027, .102, .026], [.061, .067, .040]);
  const fingers = [];
  for (let i = 0; i < 4; i++) {
    const x = side * (-.055 + .037 * i);
    const finger = a.group(hand, `Finger ${i + 1}`, [x, .151 + .010 * Math.sin(i), .002]);
    const length = .106 - .018 * Math.abs(i - 1);
    a.oval(finger, gauntlet ? p.bronze : gloves, [0, length * .32, .001], [.024 - i * .001, length * .64, .022 - i * .001]);
    a.oval(finger, gauntlet ? p.gold : gloves, [0, length * .80, -.012], [.020 - i * .001, length * .426, .020 - i * .001], [-.22, 0, 0]);
    fingers.push(finger);
  }
  a.curl(hand, gauntlet ? p.bronze : gloves, [[side * -.057, .049, .006], [side * -.095, .082, .019], [side * -.111, .130, .023], [side * -.104, .162, .001]], .028, .67);
  if (held) implement(a, p, tool, god);
  else if (sigilShield) shield(a, p, tool);
  const up = a.up;
  const wrist = a.vector([0, 0, 0]);
  const axis = wrist.clone();
  const bend = wrist.clone();
  const elbow = wrist.clone();
  const armDir = wrist.clone();

  return (pose, time) => {
    if (held) {
      const guard = .60 * pose.lift - pose.tilt * .28;
      const smithHandler = god === 'hephaestus' ? .10 : 0;
      wrist.set(side * (.945 + guard), 2.37 + guard + smithHandler, .30 + .13 * pose.palm);
    } else {
      wrist.set(side * pose.hand[0] * scale, pose.hand[1], pose.hand[2]);
    }
    axis.subVectors(wrist, shoulder);
    const distance = Math.min(axis.length(), upperLength + lowerLength - .018);
    axis.normalize();
    wrist.copy(shoulder).addScaledVector(axis, distance);
    bend.set(side * (held ? .79 : .64), -.71, -.56).addScaledVector(axis, -bend.dot(axis)).normalize();
    const along = (distance * distance + upperLength * upperLength - lowerLength * lowerLength) / (2 * distance);
    elbow.copy(shoulder).addScaledVector(axis, along).addScaledVector(bend, Math.sqrt(Math.max(0, upperLength * upperLength - along * along)));
    upper.position.copy(shoulder);
    upper.quaternion.setFromUnitVectors(up, armDir.subVectors(elbow, shoulder).normalize());
    lower.position.copy(elbow);
    lower.quaternion.setFromUnitVectors(up, armDir.subVectors(wrist, elbow).normalize());
    hand.position.copy(wrist);
    if (held) hand.rotation.set(.40, side * -.68, side * -.50);
    else {
      // Roll around the palm axis so offering and sheltering the face read differently.
      const lift = Math.max(0, (wrist.y - 2.02) / 1.20);
      armDir.y = armDir.y * (1 - .29 * lift) + .38 * lift;
      hand.quaternion.setFromUnitVectors(up, armDir.normalize());
      hand.rotateY(side * pose.palm * 1.18);
    }
    for (let i = 0; i < fingers.length; i++) {
      const curl = held ? 1.12 : .33 - pose.palm * .25 + .12 * Math.sin(i * 1.05);
      fingers[i].rotation.set(curl, 0, held ? 0 : side * (i - 1.5) * Math.max(.02, .11 * pose.palm));
    }
    if (tool) {
      const twitch = Math.sin(time * 1.4) * .014;
      tool.position.copy(wrist);
      tool.position.y += held ? .094 : -.03;
      tool.position.z += held ? -.017 : .045;
      tool.rotation.set(held ? .015 + pose.tilt * .3 : -.16, side * (held ? .072 : -.30), side * (-.062 - pose.palm * .077 + twitch));
    }
  };
}

export function createGuide(THREE, { god = 'poseidon', lean = false } = {}) {
  if (!Object.hasOwn(GODS, god)) throw new RangeError(`Unknown guide: ${god}`);
  const name = god;
  const model = GODS[name];
  const a = atelier(THREE, lean);
  const p = pigments(a, name, model);
  const root = new THREE.Group();
  root.name = `Guide · ${name}`;
  root.userData.god = name;
  plinth(a, p, root, name);
  const figure = a.group(root, 'Figure');
  for (const side of [-1, 1]) footwear(a, p, figure, name, side);
  skirt(a, p, figure, name, model);
  const spine = a.group(figure, 'Spine', [0, 2.04, 0]);
  const torso = a.group(spine, 'Chest', [0, -2.04, 0]);
  torsoCloth(a, p, torso, name, model);
  const wings = name === 'daedalus' ? inventorWings(a, p, torso) : [];
  const head = a.group(torso, 'Head', [0, 3.148, .037]);
  const expression = face(a, p, head, name, model);
  coiffure(a, p, head, name);
  beard(a, p, head, name);
  headgear(a, p, head, name);
  const arms = [-1, 1].map(side => arm(a, p, torso, name, model, side));
  a.batch(root);
  function pose(emotionIndex, timeSeconds = 0) {
    const beat = Number.isInteger(emotionIndex) ? AFFECT[emotionIndex] ?? AFFECT[0] : AFFECT[0];
    const time = Number.isFinite(timeSeconds) ? Math.max(0, timeSeconds) % 46 : 0;
    const breath = Math.sin(time * 1.8) * .012;
    spine.position.y = 2.04 + beat.lift * .70 + breath;
    spine.rotation.set(beat.tilt * .71, beat.yaw * .16, beat.roll * .10);
    head.rotation.set(beat.pitch, beat.yaw * model.tool, beat.roll * model.tool + breath);
    expression.perform(beat, time);
    for (const perform of arms) perform(beat, time);
    for (const { wing, side } of wings) {
      wing.rotation.set(beat.tilt, side * (.035 + beat.lift * 1.9), side * (.014 + beat.lift * 1.1 + breath));
    }
  }
  pose(0);
  return { root, pose, dispose: a.dispose, shapeMouth: expression.mouth };
}
