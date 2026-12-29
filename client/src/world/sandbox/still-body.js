// Bodies that are one still mesh (coaches, enemies): height 1, feet on 0, facing +z. The legs are swung in the vertex shader.
/** Reads one from the page. Coaches carry their painted colours on the vertices; those only shade, the biome gives the hue. painted: the colours are the thing's own and stay. */
export async function loadBody({THREE, loader, bytesOf, id, painted = false}) {
  const gltf = await loader.parseAsync(bytesOf(id), '')
  let mesh = null
  gltf.scene.updateMatrixWorld(true); gltf.scene.traverse(o => { if (o.isMesh && !mesh) mesh = o })
  const g = mesh.geometry.clone().applyMatrix4(mesh.matrixWorld); g.computeBoundingBox()
  const {min, max} = g.boundingBox, tall = Math.max(.01, max.y - min.y)
  g.translate(-(min.x + max.x) / 2, -min.y, -(min.z + max.z) / 2); g.scale(1 / tall, 1 / tall, 1 / tall); g.computeVertexNormals()
  mesh.geometry.dispose(); mesh.material?.dispose?.()
  const was = g.attributes.color
  if (was && !painted) {
    const n = was.count, c = new Float32Array(n * 3); let sum = 0
    for (let i = 0; i < n; i++) for (let k = 0; k < 3; k++) sum += c[i * 3 + k] = was.getComponent(i, k)
    const mean = Math.max(.02, sum / c.length)
    for (let i = 0; i < c.length; i++) c[i] = Math.min(2, Math.max(.15, 1 + 1.5 * (c[i] / mean - 1)))
    g.setAttribute('color', new THREE.BufferAttribute(c, 3))
  }
  return g
}

/** Goes behind #include <begin_vertex>. uGait: phase, how hard, legs (0 none, 2, 4). */
export const GAIT = /* glsl */`
if(uGait.y>0.&&uGait.z>0.){float gs=clamp(position.x*9.,-1.,1.),gq=uGait.z>3.?gs*clamp(position.z*7.,-1.,1.):gs,gl=smoothstep(.44,.02,position.y)*uGait.y,ga=sin(uGait.x)*gq;
 transformed.z+=ga*gl*.17;transformed.y+=max(0.,cos(uGait.x)*gq)*gl*.09;
 if(uGait.z<3.)transformed.z-=ga*uGait.y*.09*smoothstep(.17,.32,abs(position.x))*smoothstep(.3,.42,position.y)*smoothstep(.8,.6,position.y);}
`
/** One material serves many bodies: each sets its own step just before it is drawn. */
export function stepBefore(mesh, uGait, own) {
  mesh.onBeforeRender = () => { uGait.value.copy(own); mesh.material.uniformsNeedUpdate = true }
}
