// The monsters of the Haunt, as giants made of characters. The models have no bones, so the shader bends them: arms rise, they lean,
// lumber, stagger, topple and come apart. Drawn on their own, then turned into text by post.mjs.
import * as THREE from 'spatial-three'
import {TITANS} from './clips.mjs'
import {NOISE} from './world.mjs'

export const TINTS = Object.freeze({info: '#64f4ac', warning: '#f5a623', critical: '#ff3b5c', memory: '#38bdf8'})
const vertex = /* glsl */`
uniform float uTime,uRaise,uSlam,uSide,uStep,uWalk,uHurt,uShatter,uGrow;varying vec3 vN,vP,vW;varying float vTint;
mat2 rot(float a){float c=cos(a),s=sin(a);return mat2(c,-s,s,c);}
` + NOISE + /* glsl */`
void main(){vec3 p=position,n=normal;float t=uTime;
 // Arms: whatever is far enough out from the middle, turned about a shoulder.
 float s=sign(p.x),out1=smoothstep(.13,.3,abs(p.x))*smoothstep(.2,.42,p.y);float use=mix(1.,step(0.,p.x*uSide),.75);
 float lift=(uRaise*2.1-uSlam*1.1)*use*out1;vec2 pivot=vec2(s*.14,.72);
 p.xy=(p.xy-pivot)*rot(-s*lift*.55)+pivot;p.yz=(p.yz-vec2(.72,0.))*rot(lift*.75)+vec2(.72,0.);n.yz*=rot(lift*.75);
 p.yz=(p.yz-vec2(.72,0.))*rot(sin(uStep+(s>0.?3.14:0.))*.28*uWalk*out1)+vec2(.72,0.);
 // The body leans into a blow and reels from one; the higher, the more.
 float h=clamp(p.y,0.,1.2),lean=(uSlam*.62-uRaise*.2-uHurt*.42+sin(uStep*2.)*.03*uWalk)*h;p.yz*=rot(-lean*.8);n.yz*=rot(-lean*.8);
 float twist=(uRaise-uSlam)*.35*uSide*h+sin(uStep)*.13*uWalk*h;p.xz*=rot(twist);n.xz*=rot(twist);
 p.x+=sin(uStep)*.045*uWalk*h;p.y+=abs(cos(uStep))*.025*uWalk;
 p+=n*sin(t*1.7+p.y*5.)*.006;p.x+=sin(t*31.+p.y*40.)*.02*uHurt;
 // Coming apart: chunks leave from the top down.
 vec3 cell=floor(position*9.);float key=h21(cell.xy+cell.z*3.1),k=clamp(uShatter*2.2-key*.7-(1.-h)*.5,0.,1.);
 p+=(normalize(position-vec3(0.,.45,0.))*vec3(.8,.35,.8)+vec3(key-.5,.5,h21(cell.yz)-.5))*k*k*1.3;p.y-=k*k*.9;
 p.y=mix(p.y*.02-.05,p.y,uGrow);
 vTint=k;vec4 w=modelMatrix*vec4(p,1.);vW=w.xyz;vN=normalize(mat3(modelMatrix)*n);vP=position;gl_Position=projectionMatrix*viewMatrix*w;}`
const fragment = /* glsl */`
uniform vec3 uTint,uSun;uniform sampler2D tDepth;uniform vec2 uHalf;uniform float uTime,uShatter,uHurt,uBind;varying vec3 vN,vP,vW;varying float vTint;
` + NOISE + /* glsl */`
void main(){float front=texture2D(tDepth,gl_FragCoord.xy/uHalf).r;if(gl_FragCoord.z>front+.00001||vTint>.97)discard;
 vec3 n=normalize(vN),v=normalize(cameraPosition-vW);if(dot(n,v)<0.)n=-n;
 float skin=vnoise(vP.xy*34.)*.5+vnoise(vP.zy*61.)*.5;
 vec3 key=normalize(v+vec3(-.55,.85,0.));float l=.03+pow(max(dot(n,key),0.),1.7)*.62+max(dot(n,uSun),0.)*.28+pow(1.-max(dot(n,v),0.),3.)*.7;l*=.5+skin*.85;
 // Code runs down it, and the wounds glow.
 float run=fract(vP.y*2.2+uTime*.35+h21(vec2(floor(vP.x*26.),floor(vP.z*26.))));l+=smoothstep(.93,1.,run)*.45;
 l+=uHurt*.55*vnoise(vP.xy*12.+uTime*6.)+vTint*.8;
 vec3 c=mix(uTint,vec3(1.,.96,.85),uBind*.6*step(.8,fract(vP.y*7.-uTime*.6)));
 gl_FragColor=vec4(c*clamp(l,.03,1.4),1.-.5*clamp(vTint+uHurt*.18,0.,1.));}`

export function createTitans({GLTFLoader, bytesOf, post, sunDirection, shared}) {
  const shapes = new Map(), scene = new THREE.Scene(), loader = new GLTFLoader(), half = {value: new THREE.Vector2()}
  const shade = new THREE.Mesh(new THREE.CircleGeometry(1, 32).rotateX(-Math.PI / 2), new THREE.ShaderMaterial({transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4,
    vertexShader: 'varying vec2 p;void main(){p=position.xz;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
    fragmentShader: 'varying vec2 p;uniform float k;void main(){gl_FragColor=vec4(.01,.0,.03,(1.-smoothstep(.2,1.,length(p)))*.75*k);}', uniforms: {k: {value: 0}}}))
  async function shape(id) {
    if (!Object.hasOwn(TITANS, id)) throw Error('Unknown titan: ' + id)
    if (!shapes.has(id)) shapes.set(id, loader.parseAsync(bytesOf('titan-' + id), '').then(gltf => {
      let mesh = null
      gltf.scene.updateMatrixWorld(true)
      gltf.scene.traverse(o => { if (o.isMesh) mesh ??= o })
      const g = mesh.geometry.applyMatrix4(mesh.matrixWorld)
      g.computeBoundingBox()
      const {min, max} = g.boundingBox, tall = max.y - min.y
      // Feet on the ground, in the middle, one unit tall.
      g.translate(-(min.x + max.x) / 2, -min.y, -(min.z + max.z) / 2).scale(1 / tall, 1 / tall, 1 / tall)
      mesh.material.dispose()
      return g
    }))
    return shapes.get(id)
  }
  /** A giant standing at the origin of its own group. Values in `now` are read every frame. */
  async function summon(id, severity = 'warning') {
    const geometry = await shape(id)
    const uniforms = {uTime: shared.uTime, uSun: {value: sunDirection}, tDepth: {value: post.depth}, uHalf: half, uTint: {value: new THREE.Color(TINTS[severity] ?? TINTS.warning)},
      ...Object.fromEntries(['uRaise', 'uSlam', 'uStep', 'uWalk', 'uHurt', 'uShatter', 'uBind'].map(k => [k, {value: 0}])), uSide: {value: 1}, uGrow: {value: 1}}
    const material = new THREE.ShaderMaterial({vertexShader: vertex, fragmentShader: fragment, uniforms, side: THREE.DoubleSide})
    const mesh = new THREE.Mesh(geometry, material)
    mesh.frustumCulled = false
    const root = new THREE.Group(), tall = TITANS[id].scale
    root.scale.setScalar(tall); root.add(mesh); scene.add(root)
    const blob = shade.clone(); blob.material = shade.material.clone()
    return {
      id, name: TITANS[id].name, severity, tall, root, blob, now: {raise: 0, slam: 0, side: 1, step: 0, walk: 0, hurt: 0, shatter: 0, bind: 0, grow: 1},
      tint(next) { uniforms.uTint.value.set(TINTS[next] ?? TINTS.warning) },
      update(ground) {
        const n = this.now
        for (const [k, u] of [['raise', 'uRaise'], ['slam', 'uSlam'], ['side', 'uSide'], ['step', 'uStep'], ['walk', 'uWalk'], ['hurt', 'uHurt'], ['shatter', 'uShatter'], ['bind', 'uBind'], ['grow', 'uGrow']]) uniforms[u].value = n[k]
        root.position.y = ground(root.position.x, root.position.z) - .1
        blob.position.copy(root.position).setY(root.position.y + .22); blob.scale.setScalar(tall * .42)
        blob.material.uniforms.k.value = n.grow * (1 - n.shatter)
      },
      dispose() { root.removeFromParent(); blob.removeFromParent(); material.dispose(); blob.material.dispose() },
    }
  }
  return {
    scene, summon, warm: shape,
    resize(w, h) { half.value.set(Math.ceil(w / 2), Math.ceil(h / 2)) },
    dispose() { for (const p of shapes.values()) p.then(g => g.dispose(), () => {}); shade.geometry.dispose(); shade.material.dispose() },
  }
}
