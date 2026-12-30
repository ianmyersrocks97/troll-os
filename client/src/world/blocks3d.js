// The blocks as one instanced mesh: only cells with a free side are drawn. Each kind has its own grain, cut in 8 texels to the side.
import {THREE, detail} from './stage.js'
import {BLOCKS, W, H, D, at} from './room.js'

const COLOURS = BLOCKS.map(b => new THREE.Color(b?.colour ?? '#000'))
export function blockMaterial() {
  return detail(new THREE.MeshStandardMaterial({roughness: .86}), {head: 'attribute float aKind;varying float vKind;', vertex: 'vKind=aKind;', fragment: `
int kind=int(vKind+.5);vec3 a3=abs(vIn);int ax=a3.x>.499?0:a3.y>.499?1:2;vec2 f=ax==0?vec2(vIn.z,vIn.y):ax==1?vIn.xz:vIn.xy,w=ax==0?vAt.zy:ax==1?vAt.xz:vAt.xy;f+=.5;
vec2 px=floor(w*8.+.001);float g=h21(px),k=1.;vec3 cell=floor(vAt-normalize(vec3(ax==0?vIn.x:0.,ax==1?vIn.y:0.,ax==2?vIn.z:0.))*.01);float own=h21(cell.xz+cell.y*7.3);
vec2 e=min(f,1.-f);float rim=min(e.x,e.y);
if(kind==1){if(ax!=1){float edge=.62+.25*h21(vec2(px.x,3.));if(f.y<edge)diffuseColor.rgb=vec3(.145,.069,.036);}k=.72+.5*g*(.6+.8*fbm(w*.35));}
else if(kind==2)k=.7+.6*g;
else if(kind==3){vec2 c=vec2(w.x*2.+step(1.,mod(w.y*2.,2.))*.5,w.y*2.),q=fract(c);k=(.62+.55*h21(floor(c)))*(.85+.3*g)*mix(.45,1.,smoothstep(.0,.13,min(min(q.x,1.-q.x),min(q.y,1.-q.y))));}
else if(kind==4){float b=floor(w.y*4.+.001);if(ax==1)b=floor(w.x*4.+.001);float s=ax==1?w.y:w.x,q=fract((ax==1?w.x:w.y)*4.);k=(.72+.4*h21(vec2(b,floor(s*.5+h21(vec2(b,1.))*2.))))*(.82+.3*vnoise(vec2(s*2.,b*7.+q*5.)))*mix(.5,1.,smoothstep(.0,.12,min(q,1.-q)));}
else if(kind==5){if(ax==1){float r=length(f-.5);k=.8+.4*sin(r*42.);}else k=.6+.6*vnoise(vec2(w.x*9.,w.y*1.1));}
else if(kind==6){vec2 c=vec2(w.x*2.+step(1.,mod(floor(w.y*4.),2.))*.5,w.y*4.),q=fract(c);float j=min(min(q.x,1.-q.x)*2.,min(q.y,1.-q.y));k=(.75+.45*h21(floor(c)))*(.85+.3*g);diffuseColor.rgb=mix(vec3(.3,.26,.25),diffuseColor.rgb,smoothstep(.04,.14,j));}
else if(kind==7)k=.88+.16*fbm(w*2.2)+.06*g-smoothstep(.62,.7,vnoise(w*1.3+own*9.))*.12;
else if(kind==8){vec2 q=f-.5;k=.55+.9*fract(own*3.+floor(atan(q.y,q.x)*1.9)*.37)+step(.96,g)*1.5;}
else if(kind==9)k=.75+.5*smoothstep(.06,.2,rim)*(.7+.5*vnoise(w*5.))+step(.985,g);
else{float bar=step(rim,.1)+step(abs(f.x-.5),.045)+step(abs(f.y-.5),.045);if(kind==10&&bar>.5)diffuseColor.rgb*=.16;else{float p=.8+.35*vnoise(w*3.);diffuseColor.rgb*=p;totalEmissiveRadiance+=diffuseColor.rgb*(kind==10?1.7:.75);}}
diffuseColor.rgb*=k*mix(.74,1.,smoothstep(.0,.05,rim));`})
}
export function createBlocks({room, lean}) {
  let size = 12_000, mesh = null, kinds = null, drawLayers = null
  const group = new THREE.Group(), box = new THREE.BoxGeometry(1, 1, 1), material = blockMaterial(), m = new THREE.Matrix4(), lanterns = []
  function make() {
    mesh?.geometry.dispose(); mesh?.dispose(); mesh?.removeFromParent()
    const g = box.clone(); kinds = new THREE.InstancedBufferAttribute(new Float32Array(size), 1); g.setAttribute('aKind', kinds)
    mesh = new THREE.InstancedMesh(g, material, size); mesh.castShadow = mesh.receiveShadow = !lean; mesh.frustumCulled = false
    mesh.setColorAt(0, COLOURS[1]); group.add(mesh)
  }
  make()
  function markActive(attribute, count) {
    // Each rebuild supersedes any earlier edit waiting for this frame. A new
    // context still gets the full backing store on the first bufferData call.
    attribute.clearUpdateRanges()
    if (count === 0) return
    attribute.addUpdateRange(0, count * attribute.itemSize)
    attribute.needsUpdate = true
  }
  const open = (b, x, y, z) => x < 0 || x >= W || y >= H || z < 0 || z >= D || y >= 0 && !b[at(x, y, z)]
  return {
    group, lanterns, get count() { return mesh.count },
    build() {
      const b = room.blocks
      let n = 0
      lanterns.length = 0
      for (let y = 0; y < H; y++) for (let z = 0; z < D; z++) for (let x = 0; x < W; x++) {
        const id = b[at(x, y, z)]
        if (!id || !(open(b, x + 1, y, z) || open(b, x - 1, y, z) || open(b, x, y + 1, z) || open(b, x, y - 1, z) || open(b, x, y, z + 1) || open(b, x, y, z - 1))) continue
        if (n === size) { size *= 2; make(); return this.build() }
        m.makeTranslation(x + .5, y + .5, z + .5); mesh.setMatrixAt(n, m); mesh.setColorAt(n, COLOURS[id]); kinds.array[n] = id; n++
        if (id === 10) lanterns.push(new THREE.Vector3(x + .5, y + .5, z + .5))
      }
      mesh.count = n
      // An undrawn edit can leave a dirty attribute version. With no ranges
      // r187 would upload the whole array. Skip all camera and shadow layers
      // while empty, keeping this mesh discoverable by the wizard's pick cache.
      if (!n) {
        drawLayers ??= mesh.layers.mask
        mesh.layers.disableAll()
      } else if (drawLayers !== null) {
        mesh.layers.mask = drawLayers
        drawLayers = null
      }
      markActive(mesh.instanceMatrix, n)
      markActive(mesh.instanceColor, n)
      markActive(kinds, n)
    },
  }
}
