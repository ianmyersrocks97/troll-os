// Bodies whose characters are printed on them, everywhere: gods on the tree and in their realms, citizens, monsters, first-person hands.
// Same rule as cloth.js: light never paints a symbol darker, it decides how many symbols lie there. Three ways to lie:
//   hair, beard and fur: long, overlapping, leaning clumps that stir with the head and fray at the outline
//   skin: small upright symbols close together, so a face keeps its features
//   robe: rows that heap up when the body moves
// The painted map says what is what, once per body. Symbols sit in the resting body's own space, so they ride along with every pose.
import {CLOTH_ALPHA} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const BODY_CELL_PX = 8, SKIN_CELL = .64, HAIR_CELL = 1.12

/** One set for all bodies; stage.js fills it in. Without a sheet every symbol is a full block, which only tests ever see. */
export const PRINT = {tPrint: {value: null}, uPrintGrid: {value: {x: 1, y: 1, z: 2, w: 0}}, uPrintPx: {value: 400}, uPrintDev: {value: 400}, uPrintTime: {value: 0}, uPrintMode: {value: 1}}
const printModeListeners = new Set()
/** Subscribe to uPrintMode transitions (1 = symbol print, 0 = smooth 3D for non-ASCII filters). Returns unsubscribe fn. */
export function onPrintMode(fn) { printModeListeners.add(fn); return () => printModeListeners.delete(fn) }
/** Switches symbol printing on/off across bodies, cloth, and printed air in sync. */
export function setPrintMode(on) {
  const v = on ? 1 : 0
  if (PRINT.uPrintMode.value === v) return
  PRINT.uPrintMode.value = v
  for (const fn of printModeListeners) fn(v)
}
/** The same sheet for cloth. */
export const printSheetNow = () => sheetNow
let sheetNow = null
export function bindPrint({THREE, sheet}) {
  sheetNow = sheet
  PRINT.tPrint.value = sheet.texture
  PRINT.uPrintGrid.value = new THREE.Vector4(sheet.count, sheet.rows, sheet.rampCount, Math.min(4, sheet.rows - 1))
}

const far = (a, b) => { const la = a[0] + a[1] + a[2] + .06, lb = b[0] + b[1] + b[2] + .06; return Math.hypot(a[0] / la - b[0] / lb, a[1] / la - b[1] / lb, a[2] / la - b[2] / lb) * 2.6 + Math.abs(la - lb) * .16 }
const middle = list => [0, 1, 2].map(k => list.map(c => c[k]).sort((a, b) => a - b)[list.length >> 1])

/**
 * What each vertex is made of: [hair 0..1, skin 0..1] per vertex; the rest is robe, leather, fur trim.
 * position: resting body, y up, facing +z. colourAt(i) -> [r, g, b] 0..1. headAt(i) -> 0..1 how much it follows the head.
 */
export function bodyParts({position, colourAt, headAt, mouth}) {
  const n = position.length / 3, part = new Float32Array(n * 2), at = i => [position[i * 3], position[i * 3 + 1], position[i * 3 + 2]]
  // Skin is whatever colour lies beside and above the mouth: cheeks and nose, never the beard below it.
  const cheeks = []
  for (let i = 0; i < n; i++) { const [x, y, z] = at(i); if (Math.abs(x - mouth[0]) < .055 && y > mouth[1] + .02 && y < mouth[1] + .085 && z > mouth[2] - .05) cheeks.push(colourAt(i)) }
  if (!cheeks.length) return part
  const skin = middle(cheeks), away = Float32Array.from({length: n}, (_, i) => far(colourAt(i), skin))
  // A chin of another colour than the cheeks is a beard, all of it, however patchy it is painted.
  const chin = []
  for (let i = 0; i < n; i++) { const [x, y, z] = at(i); if (Math.abs(x - mouth[0]) < .05 && y < mouth[1] - .025 && y > mouth[1] - .13 && z > mouth[2] - .06) chin.push(colourAt(i)) }
  const bearded = chin.length > 3 && far(middle(chin), skin) > .13
  // The robe is the commonest colour below the shoulders that is not skin: a hat or hood of that colour is not hair.
  const bins = new Map()
  for (let i = 0; i < n; i++) if (position[i * 3 + 1] < mouth[1] - .3 && away[i] > .3) { const c = colourAt(i), k = c.map(v => Math.round(v * 7)).join(); const b = bins.get(k) ?? []; b.push(c); bins.set(k, b) }
  const robe = [...bins.values()].sort((a, b) => b.length - a.length)[0], cloth = robe && middle(robe)
  for (let i = 0; i < n; i++) {
    const [x, y, z] = at(i), c = colourAt(i), face = Math.hypot(x - mouth[0], (y - mouth[1] - .055) * .8, z - mouth[2]) < .075 && y > mouth[1] + .012
    const gold = c[0] > .5 && c[1] > .42 && c[2] < c[0] * .62
    const hairy = headAt(i) > .25 || (y > mouth[1] - .32 && Math.hypot(x - mouth[0], z - mouth[2]) < .2)
    const beard = bearded && !face && y < mouth[1] + .012 && y > mouth[1] - .3 && Math.abs(x - mouth[0]) < .11 && z > mouth[2] - .11
    const flesh = beard && away[i] > .07 ? 0 : Math.min(1, Math.max(0, ((hairy ? .2 : .25) - away[i]) / .1))
    part[i * 2 + 1] = face ? 1 : flesh
    if (hairy && !face && !gold && !(cloth && far(c, cloth) < .2)) part[i * 2] = 1 - flesh
  }
  return part
}

const VERT = /* glsl */`
varying vec3 vPrintAt,vPrintN;varying vec2 vPart;varying float vPrintCell;uniform float uPrintPx,uPrintTime;uniform vec3 uBodyStir;
#ifdef BODY_PARTS
attribute vec2 bodyPart;
#endif
`
const VERT_BODY = /* glsl */`#include <begin_vertex>
vPrintAt=position;vPrintN=normal;
#ifdef BODY_PARTS
vPart=bodyPart;
// Loose hair keeps swinging for a moment after the head has moved.
transformed+=vec3(sin(uPrintTime*2.1+position.y*19.+position.x*7.),0.,cos(uPrintTime*1.7+position.y*15.))*bodyPart.x*(.0025+.02*uBodyStir.x)*smoothstep(-.02,.12,abs(position.x)+max(0.,-position.z)+max(0.,.1-normal.y)*.1);
#else
vPart=vec2(0.,BODY_SKIN);
#endif
{mat4 pm=modelMatrix;
#ifdef USE_INSTANCING
 pm=pm*instanceMatrix;
#endif
#ifdef BODY_PARTS
 float d=max(.12,uBodyStir.z);
#else
 float d=max(.12,distance(cameraPosition,pm[3].xyz));
#endif
 float size=length(pm[1].xyz);
 // Sizes step by the square root of two, one size for the whole body, so symbols do not crawl while you walk.
 vPrintCell=exp2(floor(log2(BODY_CELL*(1.+.5*smoothstep(3.,.7,d))*d/(uPrintPx*projectionMatrix[1][1]))*2.+.5)*.5)/size;}
`
const FRAG = /* glsl */`
varying vec3 vPrintAt,vPrintN;varying vec2 vPart;varying float vPrintCell;
uniform sampler2D tPrint;uniform vec4 uPrintGrid;uniform float uPrintTime,uPrintMode;uniform vec3 uBodyStir;
float pHash(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
// One scatter of symbols over the body; returns how much ink lies on this point.
float strew(inout vec3 c,vec2 m,vec2 gx,vec2 gy,float cell,float layer,float from,float to,float tone,float stir,float hair,vec3 dye,vec3 lit){
 vec2 size=cell*mix(vec2(.62,1.),vec2(.60,1.22),hair),p=m/size-.5+layer*vec2(.37,.53),base=floor(p);float sum=0.;
 for(int n=0;n<4;n++){
  vec2 id=base+vec2(float(n&1),float(n>>1)),mid=(id+.5-layer*vec2(.37,.53))*size;
  float h=pHash(id+layer*17.+3.1),h2=pHash(id.yx+layer*31.+7.7),here=smoothstep(from+(to-from)*h-.05,from+(to-from)*h+.1,tone);
  if(here<.01)continue;
  float a=6.2832*h2+uPrintTime*(1.2+2.6*h)*step(.04,stir);
  vec2 off=vec2(cos(a),sin(a)*.8)*stir*.4+hair*(vec2(h,h2)-.5)*.5;
  // Locks: neighbours lean the same way, and the lean runs down the hair.
  float lock=sin(mid.x/cell*.55+sin(mid.y/cell*.23)*2.2),turn=(h-.5)*(.1*layer+3.4*stir)+hair*(lock*.5+(h2-.5)*.45),co=cos(turn),si=sin(turn);
  mat2 r=mat2(co,-si,si,co);vec2 q=r*(m-mid-off*size)/size*(1.04-.16*hair-.2*stir*h2)+.5;
  if(q.x<0.||q.y<0.||q.x>1.||q.y>1.)continue;
  float pick=fract(h2*7.3+h*3.1+floor(uPrintTime*6.*h+h2*9.)*.37*step(.3,stir));
  float g=clamp(floor((.30+.12*layer+.55*pick)*uPrintGrid.z),2.,uPrintGrid.z-1.);
  vec2 k=1./(size*uPrintGrid.xy);
  float ink=min(1.,textureGrad(tPrint,(vec2(g,uPrintGrid.w)+clamp(vec2(q.x,1.-q.y),.03,.97))/uPrintGrid.xy,(r*gx)*k,(r*gy)*k).r*1.4)*here;
  c*=1.-.5*here*step(.5,layer)*smoothstep(.75,.3,length(q-.5));
  c=mix(c,mix(dye*(.72+.5*h),lit,clamp(layer*.12+stir*.3*h2+max(0.,tone-.72),0.,.6)),ink);sum=max(sum,ink);
 }return sum;}
`
const FRAG_BODY = /* glsl */`
if(uPrintMode>.5){vec3 pn=abs(vPrintN),ax=dFdx(vPrintAt),ay=dFdy(vPrintAt);vec2 pm=vPrintAt.xy,gx=ax.xy,gy=ay.xy;
 // Printed from the front, the side or above, whichever the surface faces most.
 if(pn.z<pn.x*.9||pn.z<pn.y*.8){if(pn.x>=pn.y*.8){pm=vPrintAt.zy+vec2(7.,0.);gx=ax.zy;gy=ay.zy;}else{pm=vPrintAt.xz+vec2(0.,3.);gx=ax.xz;gy=ay.xz;}}
 float hair=step(.5,vPart.x),skin=(1.-hair)*step(.5,vPart.y);   // hard borders: symbols of two sizes cannot be mixed
 vec3 pigment=diffuseColor.rgb;float pl=dot(pigment,vec3(.2126,.7152,.0722)),light=dot(outgoingLight,vec3(.2126,.7152,.0722))/max(pl,.03);
 float facing=clamp(dot(normal,normalize(vViewPosition)),0.,1.);
 // However hard a lamp burns, this stays between dark and full, so no body turns into a white patch.
 float tone=clamp(light/(light+.8)*1.22-.06-.22*(1.-facing)*(1.-skin),0.,1.);
 tone=mix(tone,clamp(tone*.80+.09+.45*(sqrt(pl)-.55),0.,1.),skin);
 float wave=.5+.5*sin(vPrintAt.y*mix(9.,17.,hair)-uPrintTime*7.+vPrintAt.x*5.),stir=clamp(mix(uBodyStir.y*(1.-skin*.8),uBodyStir.x*1.1+.05,hair)*wave,0.,1.);
 float cell=vPrintCell*mix(mix(1.,${SKIN_CELL.toFixed(2)},skin),${HAIR_CELL.toFixed(2)},hair);
 vec3 tint=min(outgoingLight/max(light,.05),vec3(2.)),dye=mix(pigment,tint,.35)*(1.05+1.25*tone)+pigment*.2,lit=mix(dye*1.5,vec3(dot(dye,vec3(.33))*.9+.4),.35);
 vec3 c=pigment*mix(.06,.20*tone+.05,skin)*(.5+tone);
 float ink=strew(c,pm,gx,gy,cell,0.,-.12,.42,tone,stir,hair,dye*.6,lit);
 ink=max(ink,strew(c,pm,gx,gy,cell*1.12,1.,mix(.22,.10,skin),.72,tone,stir,hair,dye*.95,lit));
#ifndef BODY_LEAN
 ink=max(ink,strew(c,pm,gx,gy,cell*1.3,2.,mix(.55,.35,hair),1.05,tone,stir,hair,dye*1.2,lit));
#endif
 // The outline of hair is loose symbols with the night between them.
 if(hair>.5&&facing<.34&&ink<.3)discard;
 outgoingLight=c+totalEmissiveRadiance*.6;}
#include <opaque_fragment>`

/** Prints a lit material. parts: the geometry carries bodyPart; otherwise skin 0..1 says what the whole thing is. */
export function printBody(m, {parts = false, skin = 0, cellPx = BODY_CELL_PX, lean = false, stir = {value: {x: 0, y: 0, z: 0}}} = {}) {
  if (!m || m.transparent || !m.isMeshStandardMaterial || m.userData.printed) return m
  const before = m.onBeforeCompile, key = m.customProgramCacheKey()
  m.userData = {...m.userData, printed: true, asciiMaterialKind: 'character'}
  m.defines = {...m.defines, BODY_SKIN: skin.toFixed(2), BODY_CELL: cellPx.toFixed(2), ...(parts && {BODY_PARTS: 1}), ...(lean && {BODY_LEAN: 1})}
  m.onBeforeCompile = function (s, r) {
    before?.call(this, s, r)
    Object.assign(s.uniforms, PRINT, {uBodyStir: stir})
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\n' + VERT).replace('#include <begin_vertex>', VERT_BODY)
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\n' + FRAG).replace('#include <opaque_fragment>', FRAG_BODY)
      .replace('#include <tonemapping_fragment>', `if(uPrintMode>.5){gl_FragColor.a=${CLOTH_ALPHA.toFixed(2)};}\n#include <tonemapping_fragment>`)   // after any earlier material mark
  }
  m.customProgramCacheKey = () => key + '|printed-body-1'
  m.needsUpdate = true
  return m
}

/** How hard hair and robe are shaken: follows a bone, rises at once and dies away. */
export function createStir() {
  let x = 0, y = 0, z = 0, speed = 0, level = 0, first = true
  return (nx, ny, nz, dt) => {
    const d = Math.hypot(nx - x, ny - y, nz - z); x = nx; y = ny; z = nz
    if (first || !(dt > 0) || d > .6) { first = false; return level }
    const now = d / dt, jolt = Math.abs(now - speed); speed += (now - speed) * Math.min(1, dt * 12)
    const want = Math.min(1, Math.max(0, now - .25) * .16 + jolt * .1)
    return level += (want - level) * Math.min(1, dt * (want > level ? 14 : 1.8))
  }
}

/** A whole loaded pack (scaffold/interface/genesis/spatial/pack.mjs): finds hair, skin and robe, prints all of it, and lets it stir as it moves. */
export function printPack(THREE, root, {lean = false} = {}) {
  const face = root.getObjectByName('guide-face-uv'), head = root.getObjectByName('J_Bip_C_Head'), hips = root.getObjectByName('J_Bip_C_Hips')
  const stir = {value: new THREE.Vector3()}
  // Teeth, lips and whatever the god holds: small packed symbols like skin, so gold stays gold under a lamp.
  root.traverse(o => { if (o.isMesh && o !== face) [o.material].flat().forEach(m => printBody(m, {skin: 1, lean})) })
  if (!face || !head || !hips) return stir
  const g = face.geometry, pos = g.attributes.position, uv = g.attributes.uv, si = g.attributes.skinIndex, sw = g.attributes.skinWeight, image = face.material.map?.image
  if (image && !g.attributes.bodyPart && typeof document !== 'undefined') {
    const c = document.createElement('canvas'), w = c.width = image.width, h = c.height = image.height, x = c.getContext('2d', {willReadFrequently: true}); x.drawImage(image, 0, 0)
    const px = x.getImageData(0, 0, w, h).data, headBone = face.skeleton.bones.indexOf(head), where = new THREE.Vector3(), list = new Float32Array(pos.count * 3)
    for (let i = 0; i < pos.count; i++) { where.fromBufferAttribute(pos, i); where.toArray(list, i * 3) }
    const colourAt = i => { const u = uv.getX(i), v = uv.getY(i), k = (Math.min(h - 1, Math.floor((v - Math.floor(v)) * h)) * w + Math.min(w - 1, Math.floor((u - Math.floor(u)) * w))) * 4; return [px[k] / 255, px[k + 1] / 255, px[k + 2] / 255] }
    const headAt = i => { let s = 0; for (let k = 0; k < 4; k++) if (si.getComponent(i, k) === headBone) s += sw.getComponent(i, k); return s }
    const lips = root.getObjectByName('Mouth_1'), mouth = mouthPoint(THREE, face, head, lips)
    g.setAttribute('bodyPart', new THREE.BufferAttribute(bodyParts({position: list, colourAt, headAt, mouth}), 2))
  }
  printBody(face.material, {parts: !!g.attributes.bodyPart, lean, stir})
  const shakeHead = createStir(), shakeBody = createStir(), at = new THREE.Vector3(), eye = new THREE.Vector3(), was = face.onBeforeRender
  let last = -1
  face.onBeforeRender = function (...a) {
    was?.apply(this, a)
    // How near the eye is to him: his head or his hips, not his feet.
    eye.setFromMatrixPosition(a[2].matrixWorld)
    stir.value.z = Math.min(at.setFromMatrixPosition(head.matrixWorld).distanceTo(eye), at.setFromMatrixPosition(hips.matrixWorld).distanceTo(eye))
    const now = PRINT.uPrintTime.value, dt = now < last ? .016 : Math.min(.1, now - last); if (dt <= 0 && last >= 0) return
    last = now
    at.setFromMatrixPosition(head.matrixWorld); stir.value.x = shakeHead(at.x, at.y, at.z, dt)
    at.setFromMatrixPosition(hips.matrixWorld); stir.value.y = shakeBody(at.x, at.y, at.z, dt)
  }
  return stir
}

/** The middle of the lips in the resting body's own space. */
function mouthPoint(THREE, face, head, lips) {
  const p = new THREE.Vector3(), bind = face.skeleton.boneInverses[face.skeleton.bones.indexOf(head)].clone().invert()
  if (lips) { lips.geometry.computeBoundingBox(); lips.geometry.boundingBox.getCenter(p); for (let o = lips; o && o !== head; o = o.parent) { o.updateMatrix(); p.applyMatrix4(o.matrix) } p.applyMatrix4(bind).applyMatrix4(face.bindMatrixInverse) }
  else p.set(0, .06, .1).applyMatrix4(bind).applyMatrix4(face.bindMatrixInverse)
  return p.toArray()
}
