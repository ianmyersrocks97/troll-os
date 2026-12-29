import {keepOverlay} from '../../../../../scaffold/interface/genesis/arena/ascii/layers.mjs'
const bezier = (out, a, b, c, d, t) => {
  const s = 1 - t
  return out.copy(a).multiplyScalar(s * s * s).addScaledVector(b, 3 * s * s * t)
    .addScaledVector(c, 3 * s * t * t).addScaledVector(d, t * t * t)
}

export function createMagic(THREE, root, resources, low) {
  const track = item => (resources.add(item), item)
  const fx = new THREE.Group()
  fx.name = 'Wizard visual effects'
  fx.userData.wizardIgnore = true
  root.add(fx)
  const time = {value: 0}
  const stripes = ['#44caff', '#986bff', '#f3fdff', '#5566ff', '#9aedff'].slice(0, low ? 3 : 5)
  const segments = low ? 15 : 30
  const streams = stripes.map((color, i) => {
    const geometry = track(new THREE.BufferGeometry())
    const positions = new THREE.Float32BufferAttribute(new Float32Array((segments + 1) * 6), 3)
    const normals = new THREE.Float32BufferAttribute(new Float32Array((segments + 1) * 6), 3)
    const uv = [], index = []
    for (let step = 0; step <= segments; step++) {
      uv.push(step / segments, 0, step / segments, 1)
      if (step < segments) {
        const n = step * 2
        index.push(n, n + 1, n + 2, n + 2, n + 1, n + 3)
      }
    }
    geometry.setAttribute('position', positions.setUsage(THREE.DynamicDrawUsage))
    geometry.setAttribute('ribbonOffset', normals.setUsage(THREE.DynamicDrawUsage))
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2))
    geometry.setIndex(index)
    const material = track(new THREE.ShaderMaterial({
      name: 'Wizard additive flowing ribbon',
      uniforms: {clock: time, stripe: {value: i}, color: {value: new THREE.Color(color)}},
      transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, toneMapped: false,
      vertexShader: `uniform float clock,stripe; attribute vec3 ribbonOffset; varying vec2 vUV;
        void main() {
          vUV=uv;
          float wave = sin(uv.x*28.-clock*10.+stripe*4.5)*.27 + sin(uv.x*52.+clock*7.)*.07;
          float across = uv.y*2.-1.+wave*sin(uv.x*3.14159);
          gl_Position=projectionMatrix*modelViewMatrix*vec4(position+ribbonOffset*across,1.);
        }`,
      fragmentShader: `uniform float clock,stripe; uniform vec3 color; varying vec2 vUV;
        float hash(float n){return fract(sin(n*91.7)*4375.585);}
        void main() {
          float f = vUV.x*(19.0+stripe*4.)-clock*(12.+stripe);
          float grain=mix(hash(floor(f)),hash(floor(f)+1.),smoothstep(0.,1.,fract(f)));
          float cross=abs(vUV.y-.5)*2.;
          float core=exp(-cross*cross*7.0);
          float halo=pow(max(0.,1.-cross),1.05)*.38;
          float ends=(.86+.14*smoothstep(0.,.035,vUV.x))*(1.-smoothstep(.96,1.,vUV.x)*.19);
          gl_FragColor=vec4(color*(1.05+core*.75), (halo+core*.69)*(.32+grain*.62)*ends);
          #include <colorspace_fragment>
        }`,
    }))
    const mesh = new THREE.Mesh(geometry, material)
    mesh.name = 'Wizard energy ribbon ' + i
    mesh.frustumCulled = false
    mesh.visible = false
    mesh.renderOrder = 8
    fx.add(mesh)
    return {mesh, positions, normals}
  })
  const p = new THREE.Vector3(), q = new THREE.Vector3()
  const sight = new THREE.Vector3(), right = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0)
  const lateral = new THREE.Vector3(), a = new THREE.Vector3(), b = new THREE.Vector3()
  const wobble = new THREE.Vector3()

  function ribbon(start, other, end, eye) {
    for (const [i, stream] of streams.entries()) {
      stream.mesh.visible = Boolean(end)
      if (!end) continue
      const origin = i % 2 ? other : start
      const reach = origin.distanceTo(end)
      const fan = (i - (streams.length - 1) / 2) * .095
      lateral.subVectors(end, origin).cross(up).normalize()
      a.copy(origin).lerp(end, .24).addScaledVector(up, Math.min(1.04, reach * .185))
      a.addScaledVector(lateral, fan * Math.min(2.5, reach))
      b.copy(origin).lerp(end, .81).addScaledVector(up, Math.min(.8, reach * .075))
      b.addScaledVector(lateral, -fan * Math.min(3.8, reach))
      for (let j = 0; j <= segments; j++) {
        const u = (j / segments) ** 1.45
        bezier(p, origin, a, b, end, u)
        bezier(q, origin, a, b, end, u + .004)
        sight.subVectors(eye, p).normalize()
        right.subVectors(q, p).cross(sight).normalize()
        if (right.lengthSq() < .01) right.copy(lateral)
        const envelope = .15 + .69 * Math.sin(u * Math.PI) + .23 * u
        const core = i === 2 ? .017 : .025 + i * .005
        right.multiplyScalar(core * envelope * Math.min(1.7, .7 + reach * .14))
        for (let side = 0; side < 2; side++) {
          const k = j * 2 + side
          stream.positions.setXYZ(k, p.x, p.y, p.z)
          stream.normals.setXYZ(k, right.x, right.y, right.z)
        }
      }
      stream.positions.needsUpdate = true
      stream.normals.needsUpdate = true
    }
  }

  const capacity = low ? 140 : 350
  const sparks = []
  const particles = track(new THREE.BufferGeometry())
  const positions = new THREE.Float32BufferAttribute(new Float32Array(capacity * 3), 3)
  const sizes = new THREE.Float32BufferAttribute(new Float32Array(capacity), 1)
  const shades = new THREE.Float32BufferAttribute(new Float32Array(capacity * 3), 3)
  particles.setAttribute('position', positions.setUsage(THREE.DynamicDrawUsage))
  particles.setAttribute('sparkSize', sizes.setUsage(THREE.DynamicDrawUsage))
  particles.setAttribute('sparkTint', shades.setUsage(THREE.DynamicDrawUsage))
  const points = new THREE.Points(particles, track(new THREE.ShaderMaterial({
    name: 'Wizard additive sparks',
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false,
    vertexShader: `attribute float sparkSize; attribute vec3 sparkTint; varying vec3 tint;
      void main(){
        tint=sparkTint;
        vec4 view=modelViewMatrix*vec4(position,1.);
        gl_Position=projectionMatrix*view;
        gl_PointSize=clamp(sparkSize*400./max(.3,-view.z),1.,16.);
      }`,
    fragmentShader: `varying vec3 tint;
      void main() {
        vec2 coord=abs(gl_PointCoord-.5);
        float radial=max(0.,1.-length(coord)*2.);
        float cross=pow(max(0.,1.-min(coord.x,coord.y)*34.),2.)*pow(radial,.85);
        gl_FragColor=vec4(tint*(.8+radial*1.3), radial*radial+cross*.5);
        #include <colorspace_fragment>
      }`,
  })))
  points.name = 'Wizard spark pool'
  points.frustumCulled = false
  points.renderOrder = 9
  fx.add(points)

  const colors = ['#72eaff', '#b194ff', '#f2d1a3', '#e6f9ff'].map(hex => new THREE.Color(hex))
  const wave = new THREE.Group()
  wave.name = 'Wizard impact wave'
  const ringGeo = track(new THREE.TorusGeometry(1, .022, 6, low ? 22 : 38))
  const ringMat = track(new THREE.MeshBasicMaterial({color: '#88ddff', transparent: true, opacity: 0, depthWrite: false,
    blending: THREE.AdditiveBlending, toneMapped: false}))
  wave.add(new THREE.Mesh(ringGeo, ringMat))
  wave.visible = false
  fx.add(wave)
  const Z = new THREE.Vector3(0, 0, 1)
  let waveAge = 1, waveSize = 1

  function burst(at, normal = up, surface = null) {
    const limit = low ? 26 : 54
    wave.visible = true
    waveAge = 0
    waveSize = surface ? Math.max(surface.width, surface.height) * .62 : .84
    wave.position.copy(at).addScaledVector(normal, .043)
    wave.quaternion.setFromUnitVectors(Z, normal)
    for (let i = 0; i < limit && sparks.length < capacity; i++) {
      const target = at.clone()
      if (surface) {
        target.copy(surface.center).addScaledVector(surface.horizontal, (Math.random() - .5) * surface.width)
          .addScaledVector(surface.vertical, (Math.random() - .5) * surface.height)
          .addScaledVector(normal, .052)
      }
      const velocity = new THREE.Vector3(Math.random() - .5, Math.random() * .86, Math.random() - .5)
        .multiplyScalar(surface ? .38 : 3.4).addScaledVector(normal, surface ? .31 : .75)
      sparks.push({at: target, velocity, life: .33 + Math.random() * .52, age: surface ? -target.distanceTo(at) * .25 : 0,
        size: .036 + Math.random() * .065, tint: colors[i % colors.length]})
    }
  }

  const orbGeo = track(new THREE.IcosahedronGeometry(1, low ? 0 : 1))
  const orbShell = track(new THREE.MeshBasicMaterial({color: '#6e86ff', transparent: true, opacity: .61, depthWrite: false,
    blending: THREE.AdditiveBlending, toneMapped: false}))
  const orbCore = track(new THREE.MeshBasicMaterial({color: '#d1fbff', toneMapped: false}))
  const orb = new THREE.Group()
  orb.name = 'Wizard charged pinch orb'
  const core = new THREE.Mesh(orbGeo, orbCore), halo = new THREE.Mesh(orbGeo, orbShell)
  core.scale.setScalar(.70); halo.scale.setScalar(1.26)
  orb.add(core, halo)
  for (let i = 0; i < 2; i++) {
    const line = new THREE.Mesh(ringGeo, ringMat.clone())
    resources.add(line.material)
    line.material.opacity = .78
    line.material.color.set(i ? '#bc9bff' : '#77ddf9')
    line.rotation.set(i * .97 + .4, i * 1.39, 0)
    line.scale.setScalar(1.7 + i * .26)
    orb.add(line)
  }
  fx.add(orb)
  orb.visible = false

  const fractureMaterial = track(new THREE.ShaderMaterial({
    name: 'Wizard ground fracture decal',
    uniforms: {strength: {value: 0}, clock: time}, transparent: true, depthWrite: false, side: THREE.DoubleSide,
    polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
    vertexShader: `varying vec2 vUV; void main(){vUV=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader: `uniform float strength,clock; varying vec2 vUV;
      float hash(float i){return fract(sin(i*91.7+4.2)*15731.4987);}
      void main(){
        vec2 p=vUV*2.-1.;
        float dist=length(p), shade=0., glow=0.;
        for(int i=0;i<8;i++){
          float index=float(i);
          float angle=index*.785398+hash(index)*.37;
          vec2 axis=vec2(cos(angle),sin(angle)), side=vec2(-axis.y,axis.x);
          float x=dot(p,axis), y=dot(p,side);
          float edge=abs(y+(sin(x*29.+index)*.035+sin(x*65.)*.008)*smoothstep(0.,.25,x));
          float ray=smoothstep(0.,.06,x)*(1.-smoothstep(.44+hash(index)*.27,.81+hash(index)*.17,x));
          shade=max(shade,(1.-smoothstep(.007,.022+x*.009,edge))*ray);
          glow=max(glow,(1.-smoothstep(.003,.012,edge))*ray);
          float branch=abs(y-(x-.32)*.6+sin(x*40.+index)*.015);
          shade=max(shade,(1.-smoothstep(.004,.018,branch))*smoothstep(.28,.38,x)*(1.-smoothstep(.60,.74,x)));
        }
        vec3 color=mix(vec3(.032,.021,.068),vec3(.42,.27,.86),glow*(.38+.20*sin(clock*7.-dist*14.)));
        gl_FragColor=vec4(color,strength*max(shade,.17*(1.-smoothstep(0.,.41,dist))));
        #include <colorspace_fragment>
      }`,
  }))
  const fracture = new THREE.Mesh(track(new THREE.PlaneGeometry(3.45, 3.45)), fractureMaterial)
  fracture.name = 'Wizard ground fracture'
  fracture.visible = false
  fracture.renderOrder = 4
  fx.add(fracture)

  const rockGeometries = [0, 1, 2, 3, 4].slice(0, low ? 3 : 5).map((seed) => {
    const geometry = track(new THREE.DodecahedronGeometry(1, 0))
    const shape = geometry.attributes.position
    for (let i = 0; i < shape.count; i++) {
      const x = shape.getX(i), y = shape.getY(i), z = shape.getZ(i)
      const random = Math.sin(x * 28 + y * 77 + z * 33 + seed * 4) * .20 + 1
      shape.setXYZ(i, x * random, y * random * (.80 + seed * .079), z * random)
    }
    shape.needsUpdate = true
    geometry.computeVertexNormals()
    return geometry
  })
  const rockMat = track(new THREE.MeshStandardMaterial({name: 'Volcanic rock', color: '#665779', roughness: .81,
    emissive: '#332355', emissiveIntensity: .30, flatShading: true}))
  const rockEdge = track(new THREE.MeshBasicMaterial({name: 'Rock silhouette', color: '#211437', side: THREE.BackSide}))
  const rockVein = track(new THREE.LineBasicMaterial({name: 'Rock arcane veins', color: '#8873c7', transparent: true,
    opacity: .50, depthWrite: false}))
  const rocks = rockGeometries.map((geometry, i) => {
    const body = new THREE.Group()
    body.name = 'Wizard orbiting boulder'
    const mesh = new THREE.Mesh(geometry, rockMat)
    mesh.name = 'Volcanic rock'
    mesh.userData.semanticId = 10
    const edge = new THREE.Mesh(geometry, rockEdge)
    edge.scale.setScalar(1.069)
    const veins = new THREE.LineSegments(track(new THREE.EdgesGeometry(geometry, 39)), rockVein)
    veins.scale.setScalar(1.003)
    body.add(mesh, edge, veins)
    body.visible = false
    fx.add(body)
    return {body, size: .19 + i * .029, orbiting: false, inFlight: false}
  })
  let summonAge = 8, charging = false, chargeAge = 0
  function summon(at, normal = up) {
    fracture.position.copy(at).addScaledVector(normal, .027)
    fracture.quaternion.setFromUnitVectors(Z, normal)
    fracture.visible = true
    summonAge = 0
    for (const [i, rock] of rocks.entries()) {
      if (rock.inFlight) continue
      const angle = i / rocks.length * Math.PI * 2
      rock.start = at.clone().add(new THREE.Vector3(Math.cos(angle) * .75, -.13, Math.sin(angle) * .75))
      rock.body.position.copy(rock.start)
      rock.body.visible = rock.orbiting = true
    }
    burst(at, normal)
  }

  function charge(on) {
    if (on !== charging) chargeAge = 0
    charging = on
    orb.visible = on
  }

  const shots = []
  const shotPool = Array.from({length: 6}, () => {
    const body = new THREE.Group()
    body.name = 'Wizard projectile'
    const pure = new THREE.Mesh(orbGeo, orbCore), bloom = new THREE.Mesh(orbGeo, orbShell)
    bloom.scale.setScalar(1.65)
    body.add(pure, bloom)
    body.visible = false
    fx.add(body)
    return body
  })

  keepOverlay(fx)

  function shoot(at, direction) {
    if (shots.length === shotPool.length) return false
    const rock = rocks.find(o => o.orbiting)
    const body = shotPool.find(o => !o.visible)
    body.visible = true
    body.position.copy(at)
    body.scale.setScalar(rock ? rock.size : .055+.048*Math.min(1,chargeAge/.82))
    body.children.forEach(child => { child.visible = !rock })
    if (rock) {
      rock.orbiting = false
      rock.inFlight = true
      body.add(rock.body)
      rock.body.position.set(0, 0, 0)
      rock.body.scale.setScalar(1)
    }
    shots.push({body, rock, direction: direction.clone(), age: 0, trail: 0})
    return true
  }

  function update(dt, eye, forward, pinch, trace, onImpact) {
    time.value += dt
    if (charging) {
      chargeAge += dt
      const power = Math.min(1,chargeAge/.82)
      orb.position.copy(pinch)
      orb.scale.setScalar(.018 + .047*power*power*(3-2*power) + .003 * Math.sin(time.value * 9))
      orb.rotation.set(time.value * 1.8, time.value * 2.3, 0)
    }
    if (wave.visible) {
      waveAge += dt
      wave.visible = waveAge < .54
      wave.scale.setScalar(waveSize * (.15 + (1 - Math.exp(-waveAge * 6)) * .92))
      ringMat.opacity = Math.max(0, .78 - waveAge * 1.44)
    }
    summonAge += dt
    fractureMaterial.uniforms.strength.value = Math.max(0, Math.min(summonAge * 12, 1 - (summonAge - .80) * .41))
    fracture.visible = summonAge < 3.25
    const baseAngle = Math.atan2(forward.z, forward.x)
    rocks.forEach((rock, i) => {
      if (!rock.orbiting) return
      const t = Math.min(1, Math.max(0, (summonAge - i * .073) / 1.05))
      const lift = t * t * (3 - t * 2)
      const angle = baseAngle + (i - 1) * 1.24 + summonAge * (.69 + .022 * i)
      const radius = 1.53 + .13 * Math.sin(summonAge * 1.6 + i)
      wobble.set(eye.x + Math.cos(angle) * radius, eye.y - .39 + .25 * Math.sin(summonAge * 2 + i),
        eye.z + Math.sin(angle) * radius)
      rock.body.position.copy(rock.start).lerp(wobble, lift)
      rock.body.position.y += Math.sin(t * Math.PI) * .42
      rock.body.scale.setScalar(rock.size * (.55 + .45 * lift))
      rock.body.rotation.set(summonAge * (1.21 + i * .1), summonAge * .93, summonAge * .71)
    })

    for (let i = shots.length - 1; i >= 0; i--) {
      const shot = shots[i]
      shot.age += dt
      shot.trail += dt
      const speed = shot.rock ? 14 : 22
      const length = speed * dt
      const hit = length > 0 ? trace(shot.body.position, shot.direction, length) : null
      if (hit || shot.age >= 1.7) {
        shot.body.visible = false
        if (shot.rock) {
          shot.rock.body.visible = false
          shot.rock.inFlight = false
          fx.add(shot.rock.body)
        }
        shots.splice(i, 1)
        if (hit) {
          burst(hit.point, hit.normal)
          onImpact(hit.point.clone())
        }
      } else {
        shot.body.position.addScaledVector(shot.direction, length)
        shot.body.rotation.set(shot.age * 5, shot.age * 7, shot.age * 3)
        if (shot.trail > .022 && sparks.length < capacity) {
          shot.trail = 0
          sparks.push({at: shot.body.position.clone(), velocity: shot.direction.clone().multiplyScalar(-1.1), age: 0,
            life: .22, size: .092, tint: colors[shot.rock ? 1 : 0]})
        }
      }
    }
    let count = 0
    for (let i = sparks.length - 1; i >= 0; i--) {
      const spark = sparks[i]
      spark.age += dt
      if (spark.age >= spark.life) { sparks.splice(i, 1); continue }
      if (spark.age < 0) continue
      spark.at.addScaledVector(spark.velocity, dt)
      spark.velocity.y -= dt * 1.3
      const intensity = Math.pow(1 - spark.age / spark.life, .76)
      positions.setXYZ(count, spark.at.x, spark.at.y, spark.at.z)
      sizes.setX(count, spark.size * (.35 + intensity * .65))
      shades.setXYZ(count, spark.tint.r * intensity, spark.tint.g * intensity, spark.tint.b * intensity)
      count++
    }
    particles.setDrawRange(0, count)
    positions.needsUpdate = shades.needsUpdate = sizes.needsUpdate = true
    points.visible = count > 0
  }

  function stopSpells() {
    charge(false)
    summonAge = 8
    fracture.visible = false
    for (const rock of rocks) rock.body.visible = rock.orbiting = false
    for (const {body, rock} of shots) {
      body.visible = false
      if (rock) {
        rock.inFlight = false
        fx.add(rock.body)
      }
    }
    shots.length = 0
  }

  function clearTransient() {
    sparks.length = 0
    particles.setDrawRange(0, 0)
    points.visible = false
    waveAge = 1
    wave.visible = false
    ringMat.opacity = 0
  }

  return {ribbon, burst, summon, charge, shoot, update, stopSpells, clearTransient,
    countRocks: () => rocks.filter(rock => rock.orbiting).length, countShots: () => shots.length}
}
