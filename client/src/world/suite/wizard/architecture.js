const PALETTE = {
  oak: ['Carved oak planks', '#98715c', 13, 1],
  edge: ['Oiled timber frame', '#513746', 12, 1],
  stone: ['Dressed ashlar', '#706985', 9, 2],
  plaster: ['Pale lime plaster', '#e2d6c5', 11, 3],
  brass: ['Antique brass', '#ad8568', 0, 1],
}

export const PIECES = ['stairs', 'chair', 'table', 'wall']
export const FINISHES = ['truss', 'timber', 'plaster', 'stone']

const snap = (value, grid) => Math.round(value / grid) * grid
const field = `
  varying vec3 wizardPosition;
  float wizardHash(vec3 p) {return fract(sin(dot(p,vec3(38.31,81.77,31.13)))*43758.5453);}
  float wizardNoise(vec3 p) {
    vec3 i=floor(p),f=fract(p); f=f*f*(3.-2.*f);
    return mix(mix(mix(wizardHash(i),wizardHash(i+vec3(1,0,0)),f.x),mix(wizardHash(i+vec3(0,1,0)),wizardHash(i+vec3(1,1,0)),f.x),f.y),
      mix(mix(wizardHash(i+vec3(0,0,1)),wizardHash(i+vec3(1,0,1)),f.x),mix(wizardHash(i+vec3(0,1,1)),wizardHash(i+vec3(1,1,1)),f.x),f.y),f.z);
  }
`

export function createArchitecture(THREE, resources, low) {
  const keep = item => (resources.add(item), item)
  const box = keep(new THREE.BoxGeometry(1, 1, 1))
  const cylinder = keep(new THREE.CylinderGeometry(1, 1, 1, low ? 8 : 12))
  const ghost = keep(new THREE.MeshBasicMaterial({name: 'Arcane construction glass', color: '#78dfff', transparent: true,
    opacity: .23, blending: THREE.AdditiveBlending, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -1, toneMapped: false}))
  const outline = keep(new THREE.LineBasicMaterial({color: '#a7eaff', transparent: true, opacity: .75, depthWrite: false, toneMapped: false}))
  const gridMat = keep(new THREE.LineBasicMaterial({color: '#69cde8', transparent: true, opacity: .46, depthWrite: false, toneMapped: false}))
  const materials = Object.fromEntries(Object.entries(PALETTE).map(([key, [name, color, semanticId, texture]]) => {
    const m = keep(new THREE.MeshStandardMaterial({name, color, roughness: key === 'brass' ? .44 : .86, metalness: key === 'brass' ? .59 : .0}))
    if (!low) {
      const pattern = texture === 1
        ? 'vec3 p=wizardPosition; float grain=wizardNoise(p*vec3(44.,6.,39.)); float lines=sin(p.x*89.+p.z*55.+grain*3.); diffuseColor.rgb*=.76+.28*grain+.09*lines;'
        : texture === 2
          ? 'vec3 p=wizardPosition; float grains=wizardNoise(p*27.); float strata=wizardNoise(p*vec3(9.,34.,8.)); diffuseColor.rgb*=.68+.26*strata+.24*grains;'
          : 'float clouds=wizardNoise(wizardPosition*5.); float lime=wizardNoise(wizardPosition*48.); diffuseColor.rgb*=.85+.14*clouds+.11*lime;'
      m.customProgramCacheKey = () => 'wizard-finish-' + texture
      m.onBeforeCompile = shader => {
        shader.vertexShader = shader.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 wizardPosition;')
          .replace('#include <begin_vertex>', '#include <begin_vertex>\nwizardPosition=(modelMatrix*vec4(position,1.)).xyz;')
        shader.fragmentShader = shader.fragmentShader.replace('#include <common>', '#include <common>\n' + field)
          .replace('#include <color_fragment>', '#include <color_fragment>\n' + pattern)
      }
    }
    if (semanticId) m.userData.semanticId = semanticId
    return [key, m]
  }))
  const stoneVariants = ['#7e7891', '#60576c', '#898096', '#746e80'].map(color => {
    const m = keep(materials.stone.clone())
    m.color.set(color)
    m.onBeforeCompile = materials.stone.onBeforeCompile
    m.customProgramCacheKey = materials.stone.customProgramCacheKey
    return m
  })
  const edges = new Map()
  const Y = new THREE.Vector3(0, 1, 0)
  const delta = new THREE.Vector3()

  function part(group, shape, material, x, y, z, sx, sy, sz) {
    const isGhost = Boolean(group.userData.ghost)
    const mesh = new THREE.Mesh(shape, isGhost ? ghost : material)
    mesh.name = material.name
    mesh.position.set(x, y, z)
    mesh.scale.set(sx, sy, sz)
    const semanticId = material.userData.semanticId
    if (semanticId && !isGhost) mesh.userData.semanticId = semanticId
    mesh.castShadow = !low && !isGhost
    mesh.receiveShadow = !isGhost
    mesh.renderOrder = isGhost ? 2 : 0
    if (isGhost) {
      if (!edges.has(shape)) edges.set(shape, keep(new THREE.EdgesGeometry(shape, 18)))
      const wire = new THREE.LineSegments(edges.get(shape), outline)
      wire.renderOrder = 3
      mesh.add(wire)
    }
    group.add(mesh)
    return mesh
  }

  const block = (g, mat, x, y, z, w, h, d) => part(g, box, materials[mat], x, y, z, w, h, d)

  function join(g, mat, start, end, width, depth = width, rod = false) {
    delta.subVectors(end, start)
    const height = delta.length(), midpoint = start.clone().lerp(end, .5)
    const shape = part(g, rod ? cylinder : box, materials[mat], midpoint.x, midpoint.y, midpoint.z, width, height, depth)
    if (height > 1e-6) shape.quaternion.setFromUnitVectors(Y, delta.divideScalar(height))
    return shape
  }

  const stairParts = new Map()
  function stairs(g) {
    const steps = 13, span = 2.03, rise = .183, stepAngle = .125
    const inner = .48, outer = 1.76
    const points = radius => Array.from({length: steps + 1}, (_, i) =>
      new THREE.Vector3(-Math.cos(i * stepAngle) * radius + span, i * rise + .89, -Math.sin(i * stepAngle) * radius))
    if (!stairParts.size) {
      const tread = new THREE.Shape()
      tread.moveTo(-outer, 0)
      tread.absarc(0, 0, outer, Math.PI, Math.PI - stepAngle - .013, true)
      tread.lineTo(-Math.cos(stepAngle + .013) * inner, Math.sin(stepAngle + .013) * inner)
      tread.absarc(0, 0, inner, Math.PI - stepAngle - .013, Math.PI, false)
      tread.closePath()
      const shape = new THREE.ExtrudeGeometry(tread, {depth: .116, bevelEnabled: !low, bevelThickness: .013, bevelSize: .014, bevelSegments: 1, curveSegments: 2})
      shape.rotateX(-Math.PI / 2)
      stairParts.set('step', keep(shape))
      for (const [side, radius] of [['inner', inner + .04], ['outer', outer - .07]]) {
        const path = new THREE.CatmullRomCurve3(points(radius))
        stairParts.set(side, keep(new THREE.TubeGeometry(path, low ? 14 : 32, .039, low ? 5 : 9, false)))
      }
    }
    block(g, 'stone', span, .05, 0, .57, .10, .57)
    part(g, cylinder, materials.edge, span, 1.64, 0, .18, 3.16, .18)
    part(g, cylinder, materials.brass, span, 3.24, 0, .22, .08, .22)
    for (let i = 0; i < steps; i++) {
      const step = part(g, stairParts.get('step'), materials.oak, span, i * rise + .018, 0, 1, 1, 1)
      step.rotation.y = -i * stepAngle
      const a = i * stepAngle + stepAngle / 2, y = i * rise + .01
      join(g, 'edge', new THREE.Vector3(span - .12, y, 0),
        new THREE.Vector3(span - Math.cos(a) * 1.54, y, -Math.sin(a) * 1.54), .11, .10)
      if (i % (low ? 3 : 2) === 0) {
        for (const r of [inner + .04, outer - .07]) {
          const x = span - Math.cos(a) * r, z = -Math.sin(a) * r
          part(g, cylinder, materials.edge, x, y + .50, z, .025, .86, .025)
          if (!low) part(g, cylinder, materials.brass, x, y + .18, z, .039, .048, .039)
        }
      }
    }
    for (const side of ['inner', 'outer']) part(g, stairParts.get(side), materials.brass, 0, 0, 0, 1, 1, 1)
  }

  function chair(g) {
    for (const sign of [-1, 1]) {
      for (const z of [-.25, .25]) join(g, 'edge', new THREE.Vector3(sign * .30, .02, z * 1.18),
        new THREE.Vector3(sign * .25, z < 0 ? 1.10 : .46, z), .071)
      block(g, 'edge', sign * .256, .34, 0, .053, .06, .55)
      block(g, 'edge', sign * .327, .675, -.005, .075, .076, .51)
    }
    block(g, 'edge', 0, .42, 0, .65, .15, .62)
    block(g, 'oak', 0, .50, 0, .65, .042, .62)
    block(g, 'brass', 0, 1.09, -.254, .61, .057, .081)
    for (let i = -2; i <= 2; i++) block(g, 'oak', i * .104, .83, -.254, .075, .47, .045)
  }

  function table(g) {
    for (const x of [-.55, .55]) {
      for (const z of [-.28, .28]) {
        join(g, 'edge', new THREE.Vector3(x * 1.12, .01, z * 1.3), new THREE.Vector3(x, .70, z), .105)
        part(g, cylinder, materials.brass, x * 1.11, .066, z * 1.28, .071, .045, .071)
      }
      block(g, 'edge', x, .34, 0, .084, .074, .65)
    }
    block(g, 'edge', 0, .34, 0, 1.20, .075, .07)
    block(g, 'edge', 0, .68, 0, 1.34, .19, .71)
    for (let i = -2; i <= 2; i++) block(g, 'oak', 0, .79, i * .172, 1.55, .088, .164)
    block(g, 'brass', 0, .763, .435, 1.57, .014, .019)
    block(g, 'brass', 0, .763, -.435, 1.57, .014, .019)
  }

  function wall(g) {
    block(g, 'plaster', 0, 1.16, 0, 1.50, 2.32, .224)
    block(g, 'stone', 0, .14, 0, 1.52, .28, .30)
    for (const x of [-.70, 0, .70]) block(g, 'edge', x, 1.28, 0, .105, 2.08, .29)
    for (const y of [.31, 1.18, 2.28]) block(g, 'edge', 0, y, 0, 1.56, .090, .30)
    for (const sign of [-1, 1]) join(g, 'oak', new THREE.Vector3(sign * .65, 1.22, 0), new THREE.Vector3(sign * .035, 2.21, 0), .085, .277)
  }

  function build(kind, isGhost) {
    const group = new THREE.Group()
    group.name = (isGhost ? 'Wizard placement ghost · ' : 'Wizard construction · ') + kind
    group.userData.ghost = isGhost
    ;({stairs, chair, table, wall})[kind](group)
    return group
  }

  const gridPositions = []
  for (let i = -3; i <= 3; i++) {
    const q = i * .25
    gridPositions.push(-.75, .012, q, .75, .012, q, q, .012, -.75, q, .012, .75)
  }
  const gridGeometry = keep(new THREE.BufferGeometry())
  gridGeometry.setAttribute('position', new THREE.Float32BufferAttribute(gridPositions, 3))
  const grid = new THREE.LineSegments(gridGeometry, gridMat)
  grid.name = 'Wizard construction grid'
  grid.renderOrder = 4
  grid.userData.wizardIgnore = true

  function finish(kind, surface) {
    const group = new THREE.Group()
    group.name = 'Wizard surface finish · ' + kind
    const {width: w, height: h, center, normal, horizontal, vertical} = surface
    const key = normal.toArray().map(n => n.toFixed(3)).join(',')
    group.userData.finishNormal = key
    group.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(horizontal, vertical, normal))
    group.position.copy(center).addScaledVector(normal, .007)
    const slab = (mat, x, y, d, width, height, depth) => block(group, mat, x, y, d, width, height, depth)
    const timber = (a, b, depth = .105) => join(group, 'edge', new THREE.Vector3(a[0] * w, a[1] * h, depth),
      new THREE.Vector3(b[0] * w, b[1] * h, depth), Math.max(.046, Math.min(w, h) * .071), depth * 1.3)
    if (kind === 'plaster') {
      slab('plaster', 0, 0, .014, w, h, .028)
      for (const y of [-.48, .48]) slab('brass', 0, y * h, .024, w, .021, .031)
    } else if (kind === 'stone') {
      slab('edge', 0, 0, .021, w, h, .042)
      const rows = Math.max(2, Math.round(h / .30))
      const cols = Math.max(2, Math.round(w / .40))
      for (let row = 0; row < rows; row++) {
        const offset = row % 2 ? .5 : 0
        for (let col = -1; col < cols; col++) {
          const left = Math.max(0, col + offset), right = Math.min(cols, col + offset + 1)
          if (right - left < .2) continue
          const mortar = Math.min(.016, w / cols * .09, h / rows * .1)
          const m = stoneVariants[((row * 9 + col * 7) % 4 + 4) % 4]
          const stone = part(group, box, m, ((left + right) / 2 / cols - .5) * w,
            ((row + .5) / rows - .5) * h, .045 + ((row + col + 2) % 3) * .005,
            (right - left) * w / cols - mortar, h / rows - mortar, .065)
          stone.rotation.z = Math.sin(row * 3 + col * 11) * .006
        }
      }
    } else if (kind === 'timber') {
      slab('plaster', 0, 0, .015, w, h, .030)
      for (const y of [-.44, 0, .44]) timber([-.48, y], [.48, y])
      for (const x of [-.44, .44]) timber([x, -.44], [x, .44])
      timber([-.44, -.44], [.44, .44], .083)
    } else {
      const a = [-.45, -.32], b = [.45, -.32], crown = [0, .45], tie = [0, -.32]
      timber(a, b)
      timber(a, crown)
      timber(crown, b)
      timber(tie, crown, .114)
      timber(tie, [-.23, .055], .088)
      timber(tie, [.23, .055], .088)
      for (const [x, y] of [a, b, crown, tie]) slab('brass', x * w, y * h, .18, .039, .039, .029)
    }
    return group
  }

  return {build, finish, grid}
}

export function snapshotSurface(THREE, hit) {
  if (!hit?.object?.geometry || !hit.face) return null
  const {object, face, instanceId} = hit
  const matrix = object.matrixWorld.clone()
  if (object.isInstancedMesh && Number.isInteger(instanceId)) {
    const instance = new THREE.Matrix4()
    object.getMatrixAt(instanceId, instance)
    matrix.multiply(instance)
  }
  const normal = face.normal.clone().applyMatrix3(new THREE.Matrix3().getNormalMatrix(matrix)).normalize()
  const horizontal = new THREE.Vector3(0, 1, 0).cross(normal).normalize()
  if (horizontal.lengthSq() < .01) horizontal.set(1, 0, 0).addScaledVector(normal, -normal.x).normalize()
  const vertical = normal.clone().cross(horizontal).normalize()
  const box = object.geometry.boundingBox ?? new THREE.Box3().setFromBufferAttribute(object.geometry.getAttribute('position'))
  const corners = []
  for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) {
    corners.push(new THREE.Vector3(x, y, z).applyMatrix4(matrix))
  }
  const center = hit.point.clone()
  function fit(axis, maxSize) {
    const projections = corners.map(corner => corner.clone().sub(hit.point).dot(axis))
    const lo = Math.min(...projections), hi = Math.max(...projections)
    const width = Math.min(maxSize, (hi - lo) * .96)
    const offset = width < maxSize ? (lo + hi) / 2 : snap(hit.point.dot(axis), .25) - hit.point.dot(axis)
    center.addScaledVector(axis, Math.max(lo + width / 2, Math.min(hi - width / 2, offset)))
    return width
  }
  const width = fit(horizontal, 3.6), height = fit(vertical, 2.8)
  if (width < .15 || height < .15 || !Number.isFinite(width + height)) return null
  return {object, instanceId, center, normal, horizontal, vertical, width, height}
}

export function snapPlacement(THREE, hit, kind, cameraAt) {
  if (!hit) return null
  const yUp = Math.abs(hit.normal.y)
  if (kind !== 'wall' && hit.normal.y < .55) return null
  if (hit.normal.y < -.55) return null
  const position = hit.point.clone()
  let yaw = Math.atan2(cameraAt.x - position.x, cameraAt.z - position.z)
  if (kind === 'wall' && yUp < .55) {
    const normal = hit.normal.clone()
    normal.y = 0
    normal.normalize()
    yaw = Math.atan2(normal.x, normal.z)
    position.addScaledVector(normal, .157)
    const side = new THREE.Vector3(normal.z, 0, -normal.x)
    const axis = position.dot(side)
    position.addScaledVector(side, snap(axis, .25) - axis)
    position.y = snap(hit.point.y - 1.16, .25)
  } else {
    position.x = snap(position.x, .25)
    position.z = snap(position.z, .25)
    yaw = snap(yaw, kind === 'wall' ? Math.PI / 2 : Math.PI / 4)
  }
  return {position, yaw,
    key: [kind, ...position.toArray().map(value => value.toFixed(2)), yaw.toFixed(3)].join(':')}
}
