// World positions teleport atomically. The only continuous camera changes are
// optical recoil, applied just around a draw so controller state never drifts.
export function createMotion(T, scene, camera, {lean=false, reduced=false}={}) {
  const root = new T.Group()
  root.name = 'Flash-step echoes'
  root.userData.wizardIgnore = root.userData.skipStructure = true
  root.visible = false
  scene.add(root)
  const anchor = new T.Vector3(), dest = new T.Vector3(), dir = new T.Vector3()
  const up = new T.Vector3(0,1,0), side = new T.Vector3(), view = new T.Vector3()
  const tmp = new T.Object3D(), baseQ = new T.Quaternion()
  const mats = [], shapes = []
  function material(color, bright=false) {
    const m = new T.MeshBasicMaterial({
      color,transparent:true,depthWrite:false,toneMapped:false,side:T.DoubleSide,
      blending:bright ? T.AdditiveBlending : T.NormalBlending
    })
    mats.push(m)
    return m
  }
  function geom(g) { shapes.push(g); return g }
  const ink = material(0x120f2c), rim = material(0x92ffff,true)
  const dust = material(0xf9dcba), wind = material(0xacfcff,true)
  const trail = material(0xabf6ff,true), echo = new T.Group()
  const capsule = geom(new T.SphereGeometry(1,12,8))
  // A ghost of the departing caster, facing the old travel direction.
  const parts = [
    [0,1.56,0,.17,.22,.18],[0,1.12,0,.27,.4,.19],
    [-.28,1.1,0,.09,.34,.106,.19],[.28,1.1,0,.09,.34,.106,-.19],
    [-.13,.485,.065,.12,.48,.13,.095],[.13,.485,-.065,.12,.48,.13,-.095]
  ]
  for(const [x,y,z,w,h,d,angle=0] of parts) for(const border of [0,1]) {
    const m = new T.Mesh(capsule,border?rim:ink)
    m.position.set(x,y,z)
    m.scale.set(w+.016*border,h+.016*border,d+.016*border)
    m.rotation.z = angle
    m.renderOrder = border?12:13
    m.userData.wizardIgnore = true
    echo.add(m)
  }
  root.add(echo)
  const ring = geom(new T.RingGeometry(.90,1,lean?36:72))
  const pulses = [new T.Mesh(ring,dust),new T.Mesh(ring,wind)]
  pulses.forEach(m=>{ m.rotation.x=-Math.PI/2; root.add(m) })
  const streaks = new T.InstancedMesh(geom(new T.BoxGeometry(1,1,1)),trail,lean?12:31)
  const debris = new T.InstancedMesh(geom(new T.OctahedronGeometry(1)),dust,lean?20:56)
  streaks.frustumCulled = debris.frustumCulled = false
  root.add(streaks,debris)
  root.traverse(o=>{o.userData.wizardIgnore = o.userData.skipStructure = true})
  let age = Infinity, sign = 1, active = false, reach = 0
  function reset() { active = root.visible = false; age = Infinity }
  function trigger(from,to) {
    anchor.copy(from)
    dest.copy(to)
    dir.subVectors(dest,anchor)
    reach = dir.length()
    if(reach<.05 || !Number.isFinite(reach)) return false
    dir.normalize()
    camera.getWorldDirection(view)
    side.crossVectors(view,up)
    sign = side.dot(dir)<0?-1:1
    side.crossVectors(dir,up)
    if(side.lengthSq()<.0001) side.set(1,0,0)
    else side.normalize()
    echo.position.copy(anchor)
    echo.rotation.y = Math.atan2(view.x,view.z)
    pulses[0].position.copy(anchor).y += .045
    pulses[1].position.copy(dest).y += .055
    const q = new T.Quaternion().setFromUnitVectors(new T.Vector3(0,0,1),dir)
    for(let i=0;i<streaks.count;i++) {
      const t = ((i*83)%101)/101
      tmp.position.copy(anchor).addScaledVector(dir,reach*(.4+t*.27)).addScaledVector(side,Math.sin(i*5.2)*(.25+t*.55))
      tmp.position.y += .22+(i*13%17)*.097
      tmp.scale.set(.008+.021*t,.01+.012*t,reach*(.53+.4*t))
      tmp.quaternion.copy(q)
      tmp.updateMatrix()
      streaks.setMatrixAt(i,tmp.matrix)
    }
    streaks.instanceMatrix.needsUpdate = true
    active = root.visible = true
    age = 0
    update(0)
    return true
  }
  function update(dt) {
    if(!active) return
    age += dt
    if(age>=.42) {reset();return}
    const f = 1-age/.42
    trail.opacity = Math.max(0, .6-age*3.55)
    rim.opacity = Math.max(0, .58-age*2.53)
    ink.opacity = Math.max(0, .87-age*3.25)
    wind.opacity = f*f*.92
    dust.opacity = f*.64
    for(let i=0;i<2;i++) pulses[i].scale.setScalar(.22+(1-f*f)*(i?2.5:1.98))
    tmp.quaternion.identity()
    for(let i=0;i<debris.count;i++){
      const a = i*2.39996, t = (i*109%127)/127
      const r = .16+(1-f*f)*(.75+t*1.52)
      tmp.position.copy(i%2?dest:anchor)
      tmp.position.x += r*Math.sin(a)
      tmp.position.z += r*Math.cos(a)
      tmp.position.y += .05+Math.max(0,age*(.92+2.58*t)-4.9*age*age)
      tmp.scale.setScalar((.018+t*.069)*f)
      tmp.updateMatrix()
      debris.setMatrixAt(i,tmp.matrix)
    }
    debris.instanceMatrix.needsUpdate = true
  }
  function withCamera(draw) {
    if(reduced || age>=.15 || !camera.isPerspectiveCamera) return draw()
    const f = Math.max(0,1-age/.15)
    const field = camera.fov
    baseQ.copy(camera.quaternion)
    try {
      camera.fov = Math.min(170,field+12*f*f)
      camera.rotateY(sign*.113*f*f*Math.cos(age*31))
      camera.rotateZ(-sign*.041*f*f)
      camera.updateProjectionMatrix()
      camera.updateMatrixWorld(true)
      return draw()
    } finally {
      camera.quaternion.copy(baseQ)
      camera.fov = field
      camera.updateProjectionMatrix()
      camera.updateMatrixWorld(true)
    }
  }
  return {
    trigger,update,withCamera,reset,
    get age() { return age },
    dispose() {
      reset()
      root.removeFromParent()
      root.clear()
      streaks.dispose()
      debris.dispose()
      for(const asset of [...shapes,...mats]) asset.dispose()
    }
  }
}
