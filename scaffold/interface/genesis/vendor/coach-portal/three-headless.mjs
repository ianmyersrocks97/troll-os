// Headless Three.js stub for vendored coach-app w/r118-recovered portal boards.
// Allows portal-board.mjs, portal-board-paper.mjs, and portal-cut.mjs to load
// cleanly offline in both Vite IIFE builds and Node tests without bundling 600 KB of Three.js.
class Vec {
  constructor(x = 0, y = 0, z = 0, w = 0) { this.x = x; this.y = y; this.z = z; this.w = w }
  set(x = 0, y = 0, z = 0, w = 0) { this.x = x; this.y = y; this.z = z; this.w = w; return this }
  copy(v) { this.x = v.x; this.y = v.y; this.z = v.z ?? 0; this.w = v.w ?? 0; return this }
  clone() { return new this.constructor(this.x, this.y, this.z, this.w) }
}
export class Vector2 extends Vec {}
export class Vector3 extends Vec {}
export class Vector4 extends Vec {}
export class Quaternion extends Vec { constructor(x = 0, y = 0, z = 0, w = 1) { super(x, y, z, w) } }
export class Euler { constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z } set(x, y, z) { this.x = x; this.y = y; this.z = z; return this } }
export class Matrix4 { constructor() { this.elements = new Float32Array([1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]) } }
export class Color { constructor(c = 0) { this.value = c } set(c) { this.value = c; return this } }
export class Box3 {
  constructor() { this.min = new Vector3(Infinity, Infinity, Infinity); this.max = new Vector3(-Infinity, -Infinity, -Infinity) }
  union(b) { for (const k of 'xyz') { this.min[k] = Math.min(this.min[k], b.min?.[k] ?? Infinity); this.max[k] = Math.max(this.max[k], b.max?.[k] ?? -Infinity) } return this }
}
export class BufferAttribute { constructor(array, itemSize) { this.array = array; this.itemSize = itemSize; this.needsUpdate = false } setUsage() { return this } }
export class Float32BufferAttribute extends BufferAttribute {}
export class InstancedBufferAttribute extends BufferAttribute {}
export class BufferGeometry {
  constructor() { this.attributes = {}; this.index = null; this.boundingBox = new Box3() }
  setAttribute(k, v) { this.attributes[k] = v; return this }
  getAttribute(k) { return this.attributes[k] }
  setIndex(v) { this.index = v; return this }
  computeBoundingBox() {}
  computeVertexNormals() {}
  dispose() {}
}
export class PlaneGeometry extends BufferGeometry {}
export class BoxGeometry extends BufferGeometry {}
export class SphereGeometry extends BufferGeometry {}
export class ConeGeometry extends BufferGeometry {}
export class CylinderGeometry extends BufferGeometry {}
export class TorusGeometry extends BufferGeometry {}
export class ExtrudeGeometry extends BufferGeometry {}
export class Shape { moveTo() {} lineTo() {} closePath() {} }
class Texture { constructor(image = null) { this.image = image; this.needsUpdate = false } dispose() {} }
export class CanvasTexture extends Texture {}
export class DataTexture extends Texture {}
export class TextureLoader { load(_url, ok) { const t = new Texture(); ok?.(t); return t } }
class Material { constructor(opts = {}) { Object.assign(this, opts) } dispose() {} }
export class MeshBasicMaterial extends Material {}
export class MeshStandardMaterial extends Material {}
export class ShaderMaterial extends Material {}
export class PointsMaterial extends Material {}
export class SpriteMaterial extends Material {}
export class Object3D {
  constructor() { this.position = new Vector3(); this.rotation = new Euler(); this.scale = new Vector3(1, 1, 1); this.children = []; this.userData = {}; this.visible = true; this.parent = null }
  add(...kids) { for (const k of kids) { k.parent = this; this.children.push(k) } return this }
  remove(k) { const i = this.children.indexOf(k); if (i >= 0) this.children.splice(i, 1); if (k) k.parent = null; return this }
  removeFromParent() { this.parent?.remove(this) }
}
export class Group extends Object3D {}
export class Scene extends Object3D {}
export class Mesh extends Object3D { constructor(g = new BufferGeometry(), m = new Material()) { super(); this.geometry = g; this.material = m; this.isMesh = true } }
export class InstancedMesh extends Mesh { constructor(g, m, count = 0) { super(g, m); this.count = count; this.instanceMatrix = { needsUpdate: false } } setMatrixAt() {} }
export class Points extends Mesh {}
export class Sprite extends Mesh {}
export class HemisphereLight extends Object3D {}
export class DirectionalLight extends Object3D {}
export class OrthographicCamera extends Object3D { updateProjectionMatrix() {} lookAt() {} }
export class PerspectiveCamera extends Object3D { constructor(fov = 45) { super(); this.fov = fov } updateProjectionMatrix() {} lookAt() {} }
export class WebGLRenderer { setPixelRatio() {} setClearColor() {} setSize() {} render() {} dispose() {} }
export const MathUtils = { degToRad: d => d * Math.PI / 180, clamp: (v, a, b) => Math.max(a, Math.min(b, v)) }
export const NoColorSpace = 0
export const SRGBColorSpace = 1
export const LinearFilter = 1006
export const DoubleSide = 2
export const DynamicDrawUsage = 35048
export const RGBAFormat = 1023
export const UnsignedByteType = 1009
export const AdditiveBlending = 2
