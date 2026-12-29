// Bind the existing single-mesh LOD, preserving its colours, material and collision owner.
// Rest axes are in model space (+Y up, +Z forward), independent of FBX bone rolls.
import archive from './actor-rigs.json' with {type: 'json'}

let weights
const prepared = new WeakMap()
const clamp = x => Math.max(0, Math.min(1, x))
const ramp = x => clamp(x) ** 2 * (3 - 2 * clamp(x))

// No humanoid assumptions for tentacles, radial legs, hover rotors or the MYR5 coach shapes.
// Each pair of influences blends across a joint instead of cutting the mesh into rigid pieces.
function fitShape(g, id, legs) {
  const style = id === 'm-drone' ? 'rotor' : id.startsWith('m-spider') ? 'spider'
    : id === 'leviathan' ? 'serpent' : ['kraken','shoggoth','star-spawn','queen','darkness','octopus'].includes(id) ? 'radial'
    : legs === 4 ? 'herd' : legs === 2 ? 'walker' : 'float'
  const p = g.attributes.position, n = p.count, indices = new Uint8Array(n*4), mix = new Uint8Array(n*4)
  const xMax = Math.max(.01, g.boundingBox.max.x), zMax = Math.max(.01, g.boundingBox.max.z)
  const parents = [-1,0,1], joints = [[0,.42,0],[0,.53,0],[0,.76,0]]
  const radial = style === 'spider' || style === 'radial'
  for (let k=0; k<8; k++) {
    const angle = (k+.5)*Math.PI/4
    const x = radial ? Math.sin(angle)*.32 : (k%2 ? 1 : -1)*.36
    const z = radial ? Math.cos(angle)*.32 : (k<2 ? -.42 : .42)
    parents.push(k<4 ? 0 : 1)
    joints.push([x*xMax, k<4 || radial ? .4 : .67, z*zMax])
  }
  for (let i=0; i<n; i++) {
    const x = p.getX(i)/xMax, y = p.getY(i), z = p.getZ(i)/zMax, side = x>0 ? 1 : 0
    let a=0, b=1, w=ramp((y-.34)/.3)
    if (y>.64) { a=1; b=2; w=ramp((y-.64)/.2) }
    if (radial) {
      a=0; b=3 + Math.floor((Math.atan2(x,z)+Math.PI*2)*4/Math.PI)%8
      w=ramp((Math.hypot(x,z)-.26)/.46) * ramp((.8-y)/.25)
    } else if (style==='serpent') {
      a=0; b=z>0 ? 1 : 2; w=ramp(Math.abs(z))
    } else if (style==='rotor') {
      a=0; b=1; w=ramp((Math.hypot(x,z)-.48)/.28)
    } else if (y<.44 && legs) {
      a=0; b=3+side+(legs===4 && z>0 ? 2 : 0)
      w=ramp((.44-y)/.22)*ramp(Math.abs(x)*6)*(legs===4 ? ramp(Math.abs(z)*5) : 1)
    } else if (Math.abs(x)>.43 && y<.84 && style==='walker') {
      a=1; b=7+side; w=ramp((Math.abs(x)-.43)/.34)*ramp((.84-y)/.16)
    }
    indices[4*i]=a; indices[4*i+1]=b
    mix[4*i+1]=Math.round(w*255); mix[4*i]=255-mix[4*i+1]
  }
  return {style,parents,joints,indices,mix}
}

function prepare(T,g,id,legs,bytesOf) {
  if (prepared.has(g)) return prepared.get(g)
  const saved = archive.rigs['foe-'+id] ?? archive.rigs['titan-'+id]
  let rig
  if (saved && bytesOf && saved.count === g.attributes.position.count) {
    weights ??= bytesOf('actor-weights')
    const n=saved.count*4
    rig = {...saved, indices:new Uint8Array(weights,saved.offset,n), mix:new Uint8Array(weights,saved.offset+n,n)}
  } else {
    g.computeBoundingBox()
    rig = fitShape(g,id,legs)
  }
  g.setAttribute('skinIndex',new T.BufferAttribute(rig.indices,4))
  g.setAttribute('skinWeight',new T.BufferAttribute(rig.mix,4,true))
  prepared.set(g,rig)
  return rig
}

// Analytic two-link solution. Move shins with the crouch but cancel the rotation at
// the hock. Lock the stance foot, then lift only the returning foot during a step.
function legsFor(T, bones, joints, starts, canine) {
  const offset = new T.Vector3(), unit = new T.Vector3(), end = new T.Vector3(), knee = new T.Vector3(), bend = new T.Vector3(), turn = new T.Quaternion(), unitRotation = new T.Quaternion()
  return starts.map((i,leg)=>{
    const bindHip=new T.Vector3().fromArray(joints[i])
    const parentRotation=new T.Quaternion()
    const hip=bones[i], shin=bones[i+1], foot=bones[i+2]
    const a=shin.position.clone(), b=foot.position.clone(), r=a.length(), u=b.length()
    const rest=a.clone().add(b), side=canine ? (leg===1 || leg===2 ? -1 : 1) : Math.sign(joints[i][0])
    a.normalize(); b.normalize()
    return (phase, walk, tuck) => {
      const swing=Math.sin(phase)*side, lift=Math.max(0,Math.cos(phase)*side)*walk
      // Cancel the spine and shoulder chain in model space before solving.
      offset.copy(hip.position)
      parentRotation.identity()
      for (let p=hip.parent; p.isBone; p=p.parent) {
        offset.applyQuaternion(p.quaternion).add(p.position)
        parentRotation.premultiply(p.quaternion)
      }
      end.copy(rest).add(bindHip).sub(offset)
      end.y += lift*.085 + tuck*.07
      end.z += swing*walk*.103 - tuck*.08
      const maxZ=Math.sqrt(Math.max(0,(r+u)**2-end.x**2-end.y**2))
      end.z=Math.max(-maxZ,Math.min(maxZ,end.z))
      const d=Math.max(1e-5,end.length())
      end.normalize()
      const h=Math.max(-r, Math.min(r,(d*d+r*r-u*u)/(2*d)))
      if (canine) bend.copy(a)
      else bend.set(side*.29,0,1)
      bend.addScaledVector(end,-bend.dot(end)).normalize()
      knee.copy(end).multiplyScalar(h).addScaledVector(bend,Math.sqrt(Math.max(0,r*r-h*h)))
      hip.quaternion.setFromUnitVectors(a,unit.copy(knee).normalize())
      turn.setFromUnitVectors(b,end.multiplyScalar(d).sub(knee).normalize())
      shin.quaternion.copy(hip.quaternion).invert().multiply(turn)
      hip.quaternion.premultiply(unitRotation.copy(parentRotation).invert())
      foot.quaternion.copy(turn).invert()
    }
  })
}

export function bindActor(T,g,mat,id,legs,bytesOf) {
  const {joints,parents,style,names} = prepare(T,g,id,legs,bytesOf)
  const mesh = new T.SkinnedMesh(g,mat), bones = joints.map(()=>new T.Bone())
  mesh.frustumCulled=false
  for (let i=0; i<bones.length; i++) {
    const p=parents[i], b=bones[i]
    b.name=names?.[i] ?? 'bone_'+i
    b.position.fromArray(joints[i])
    if (p>=0) b.position.sub(new T.Vector3().fromArray(joints[p]))
    ;(p>=0 ? bones[p] : mesh).add(b)
  }
  mesh.bind(new T.Skeleton(bones))
  mesh.userData.rigStyle=style
  const byName = names ? Object.fromEntries(names.map((name,i)=>[name,i])) : null
  const wolf=style==='stalker', humanoid=wolf || style==='soma'
  const canine=style==='m-hound' || style==='cerberus'
  const starts=canine ? ['front_left','front_right','rear_left','rear_right','inner_left'].map(s=>byName['upper_leg_'+s])
    : wolf ? [44,48] : humanoid ? [15,19] : []
  const solve=legsFor(T,bones,joints,starts,canine)
  const rotate=(i,x=0,y=0,z=0)=>bones[i].rotation.set(x,y,z,'YXZ')
  mesh.poseActor = (phase,walk,coil,reach,hurt,guard=0,air=0,turn=0) => {
    const sway=Math.sin(phase), breath=Math.sin(phase*.57), step=walk*sway
    const drop=.065*coil+.036*reach+.035*hurt+.018*walk+.005*(breath+1)
    const advance=.046*reach-.017*coil
    bones[0].position.set(joints[0][0],joints[0][1]-drop,joints[0][2]+advance)
    if (humanoid) {
      rotate(1,.19*coil+.19*reach-.21*hurt+.028*breath, .095*step-.13*coil+.2*reach, .065*hurt)
      rotate(2,.16*coil+.16*reach+.09*guard,-.09*coil+.12*reach)
      rotate(wolf?4:6,-.26*coil-.32*reach+.29*hurt-.03*breath,turn-.12*step-.18*reach,.13*hurt)
      if (wolf) rotate(6,.11*coil+.34*reach+.07*breath)
      for (const side of [-1,1]) {
        const k=wolf ? (side<0 ? 7 : 23) : (side<0 ? 11 : 7)
        const punch=reach*(side>0 ? 1 : .76)
        rotate(k,0,-side*.18*punch,side*.09*hurt)
        rotate(k+1,side*.43*step-.22*coil-1.21*punch-.43*guard+.28*hurt,
          -side*(.26*punch+.25*guard),side*(.1+.24*coil+.23*hurt+.3*air))
        rotate(k+2,-.15-.52*coil-.25*punch-.89*guard-.17*hurt)
        rotate(k+3,.14*reach+.12*guard)
        if (wolf) for (let f=k+4; f<k+16; f++) rotate(f,-.09*coil+.14*reach-.07*hurt)
      }
      for (const foot of solve) foot(phase,walk,air)
      return
    }
    if (byName) {
      // Anatomical names survive Blender's depth-first FBX joint ordering.
      rotate(byName.spine,.12*coil-.11*reach+.13*hurt,.04*step)
      if (style==='m-bat') {
        rotate(byName.head,.23*hurt-.15*reach,turn)
        const flap=.46*Math.sin(phase*1.75)*(1-.66*hurt)
        for (const side of ['left','right']) {
          const s=side==='left' ? 1 : -1
          rotate(byName['wing_'+side],0,s*.16*coil,s*(flap-.23*reach))
          rotate(byName['wing_tip_'+side],0,s*.12*hurt,s*.24*Math.sin(phase*1.75-.9))
          rotate(byName['arm_'+side],-.76*reach-.41*guard+.23*hurt,0,s*.22*coil)
          rotate(byName['forearm_'+side],-.36*coil-.29*guard+.15*reach)
        }
      } else {
        for (const suffix of ['', '_left', '_right']) {
          const k=byName['neck'+suffix]
          if (k===undefined) continue
          const side=suffix==='_left'?1:suffix==='_right'?-1:0
          rotate(k,.24*coil-.27*reach+.15*hurt,turn*.65+.1*Math.sin(phase*.5+side*2))
          rotate(byName['head'+suffix],.12*hurt,turn*.35,.08*side*breath)
          rotate(byName['jaw'+suffix],.07+.29*reach+.055*Math.sin(phase+side))
        }
        for (const foot of solve) foot(phase,walk,air)
        for (let k=0;k<4;k++) rotate(byName['tail'+k],.1*hurt,.12*Math.sin(phase-.5*k))
      }
      return
    }
    rotate(1,.21*coil+.14*reach-.18*hurt+.035*breath,.11*step,.06*hurt)
    rotate(2,-.17*coil+.19*hurt,turn+.05*sway)
    if (style==='spider' || style==='radial') {
      for (let k=0;k<8;k++) {
        const wave=Math.sin(phase*(style==='spider'?2:1)+k*2.36)
        const curl=(.07+.23*walk)*wave+.37*coil-.51*reach+.3*hurt+.22*guard
        rotate(3+k,curl*Math.cos((k+.5)*Math.PI/4),.12*wave,-curl*Math.sin((k+.5)*Math.PI/4))
      }
    } else if (style==='rotor') rotate(1,.18*hurt,phase*1.7,.16*reach)
    else if (style==='serpent') {
      rotate(1,.32*coil-.25*reach,.29*sway+turn)
      rotate(2,.3*hurt,-.45*Math.sin(phase+.9))
    } else {
      for (const side of [-1,1]) {
        const k=side>0 ? 4 : 3
        rotate(k,side*.54*step-.23*coil-.21*air)
        rotate(k+2,-side*.54*step+.37*coil-.48*reach)
        rotate(k+4,-side*.48*step-.54*coil-.96*reach-.61*guard,0,side*(.28*hurt+.1*walk))
      }
    }
  }
  return mesh
}

// Use game time and the authoritative impact threshold. Never advance a second
// combat clock or award damage from the visual animation.
export function poseMonster(m,dt,target) {
  if (!m.mesh?.poseActor) return
  const mode=m.sky?.mode, t=mode ? 0 : m.attackT
  const wind=mode==='wind' || mode==='coil', beam=mode==='aim'
  if (m.lastMode !== mode && (m.lastMode==='wind' || m.lastMode==='aim') && mode==='chase') m.follow=.24
  m.lastMode=mode
  m.follow=Math.max(0,(m.follow || 0)-dt)
  const coil=wind ? 1 : beam ? .6 : ramp(t/.38)*(1-ramp((t-.38)/.12))
  const reach=mode==='rush' || mode==='clash' ? 1 : Math.max(ramp(m.follow/.24),ramp((t-.39)/.09)*(1-ramp((t-.54)/.24)))
  const hit=Math.max(m.hurt,m.recoil || 0,mode==='stun' || mode==='thrown' || m.dying ? 1 : 0)
  const yaw=target ? Math.atan2(target.x-m.x,target.z-m.z)-m.yaw : 0
  const look=Math.max(-.52,Math.min(.52,Math.atan2(Math.sin(yaw),Math.cos(yaw))))
  m.mesh.poseActor(m.phase,Math.min(1,m.gait.y)*(1-coil),coil,reach,hit,mode==='guard' || beam ? 1 : 0,mode ? 1 : 0,look)
}
