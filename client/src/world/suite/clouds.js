import kit from './kit-bundled.glsl?raw'
import {cloudAtlas, cloudHull, cloudLayout} from './cloud-layout.js'

const cloudScale = (lean, width) => Math.min(lean ? .36 : .58, (lean ? 640 : 1280) / width)
export function cloudTargetSize(lean, width, height) {
  const scale = cloudScale(lean, width)
  return [Math.max(1, Math.ceil(width * scale)), Math.max(1, Math.ceil(height * scale))]
}
export const cloudShaftSteps = lean => lean ? 12 : 22

const cloudVertex = /* glsl */`
in vec3 bankShape;
in vec3 bankStyle;
out vec2 local;
out vec3 direction;
out vec3 bankData;
flat out vec3 style, sunInView;
uniform float clockTime;
uniform vec3 sunDirection;
void main() {
  vec3 center = instanceMatrix[3].xyz;
  float drift = clockTime * .014 + bankStyle.x;
  center += vec3(sin(drift) * 1.1, sin(drift * .51) * .52, cos(drift) * .61);
  vec3 centerView = mat3(viewMatrix) * center;
  vec3 face = vec3(position.xy * bankShape.xy, position.z * bankShape.z);
  vec3 view = centerView + face;
  bankData = vec3(color.rg, -view.z);
  direction = view * mat3(viewMatrix);
  sunInView = mat3(viewMatrix) * sunDirection;
  style = bankStyle;
  local = position.xy;
  gl_Position = projectionMatrix * vec4(view, 1.0);
}`

// Both the bank mesh and the benchmark volume use the same optical and colour model.
export const cloudOptics = /* glsl */`
uniform sampler2D bankAtlas;
uniform vec2 atlasTexel;
vec2 atlasUV(vec2 p, float tile) {
  vec2 span = vec2(.25, .5);
  vec2 cell = vec2(mod(tile, 4.0), floor(tile * .25));
  return cell * span + atlasTexel + (p * .5 + .5) * (span - 2.0 * atlasTexel);
}
float cloudAlpha(vec4 density) {
  return density.a * (1.0 - exp(-3.35 * pow(max(density.r - .028, 0.0), 1.20)));
}
vec3 cloudLighting(vec4 d, float y, float structure, float sunSide, float mu) {
  float hg = min(.50, suitePhase(clamp(mu, -1.0, 1.0), .72) * .50);
  float vertical = smoothstep(-.52, .66, y);
  float bodyLight = clamp(.15 + d.g * .52 + vertical * .24 + structure * .12, .0, 1.0);
  vec3 base = mix(vec3(.35,.44,.56), vec3(.54,.63,.73), d.g*.65);
  vec3 silver = mix(vec3(.78,.82,.86), vec3(.95,.933,.893), vertical);
  vec3 body = mix(base, silver, smoothstep(.18,.88,bodyLight));
  float edge = smoothstep(.04,.64,d.a) * (1.0-smoothstep(.17,.59,d.r));
  float rim = edge * (.022 + max(sunSide,0.0) * (.085 + hg * .49));
  float glow = hg * (.10 + .17 * vertical) * (.65 + .35 * d.g);
  return min(vec3(.985,.977,.956), body + vec3(1.0,.89,.73) * (rim + glow));
}`

const cloudFragment = kit + cloudOptics + /* glsl */`
in vec2 local;
in vec3 direction;
in vec3 bankData;
flat in vec3 style, sunInView;
uniform vec2 cloudSize;
uniform sampler2D zBuffer;
uniform float nearPlane, farPlane, depthFade, clockTime;
uniform vec3 sunDirection;
uniform bool ortho;
out vec4 cloud;
void main() {
  vec2 p = vec2(local.x * style.z, local.y);
  float turbulence = gradientNoise(p * 4.7 + vec2(style.x, clockTime*.018));
  #ifndef MOBILE
    turbulence += .27 * gradientNoise(p * 14.0 + style.x + vec2(clockTime*.023, 0.0));
  #endif
  p += vec2(turbulence*.032, turbulence*.025);
  if (max(abs(p.x),abs(p.y)) >= 1.0) discard;
  vec2 uv = atlasUV(p, style.y);
  vec4 d = texture(bankAtlas, uv);
  float alpha = cloudAlpha(d);
  if (alpha < .0035) discard;
  float z = texture(zBuffer, gl_FragCoord.xy / cloudSize).r;
  float scene = ortho ? mix(nearPlane,farPlane,z) : nearPlane*farPlane/max(nearPlane,farPlane-z*(farPlane-nearPlane));
  alpha *= smoothstep(0.0, depthFade, scene - bankData.z);
  d.g = mix(d.g, 1.0 - bankData.y, .16);
  vec2 sunlight = vec2(sunInView.x * style.z, sunInView.y);
  sunlight *= inversesqrt(max(dot(sunlight,sunlight), .04));
  float structure = turbulence * .39 + (d.r - bankData.x) * .24;
  float sunSide = smoothstep(-.36,.63,p.y) * .67;
  #ifndef MOBILE
    vec4 neighbour = texture(bankAtlas, clamp(uv + atlasTexel * sunlight * 1.5, atlasUV(vec2(-1.0),style.y), atlasUV(vec2(1.0),style.y)));
    sunSide += clamp((d.b - neighbour.b) * 6.0, -.4,.58);
    structure += clamp((d.b - neighbour.b) * 4.6, -.4,.4);
  #endif
  vec3 ray = direction * inversesqrt(max(dot(direction,direction), 1.e-5));
  cloud = vec4(cloudLighting(d,p.y,structure,clamp(sunSide,.0,1.0),dot(ray,sunDirection)), alpha);
}`

export const cloudCompose = /* glsl */`
in vec2 uvScreen;
out vec4 result;
uniform sampler2D source, cloudMap, shafts;
uniform bool encodeColor, moonlight;
uniform int debugMode;
uniform vec2 sunUV, resolution;
uniform float sunVisible;
void main() {
  vec4 clouds = texture(cloudMap,uvScreen);
  vec3 color = texture(source,uvScreen).rgb;
  if(encodeColor) color = mix(12.92*color,1.055*pow(max(color,vec3(0.0)),vec3(1.0/2.4))-.055,step(.0031308,color));
  float dist = length((sunUV-uvScreen)*vec2(resolution.x/max(resolution.y,1.0),1.0));
  float halo = exp(-dist * dist * 31.0) * .075 + exp(-dist * dist * 250.0) * .111;
  vec2 beam = texture(shafts,uvScreen).rg;
  vec3 rays = vec3(1.0,.904,.728) * sunVisible * (beam.x + halo * beam.y);
  if(moonlight) { clouds.rgb *= vec3(.24,.28,.45); rays *= vec3(.14,.22,.38); }
  color = color * (1.0-clouds.a) + clouds.rgb + rays;
  if (debugMode == 6) color = vec3(clouds.a);
  if (debugMode == 7) color = vec3(min(1.0,beam.x * 4.0));
  result = vec4(color,1.0);
}`

export const shaftsFragment = /* glsl */`
in vec2 uvScreen;
out vec4 result;
uniform sampler2D cloudMap, zBuffer;
uniform vec2 sunUV, resolution;
uniform float nearPlane, farPlane;
uniform bool ortho;
void main() {
  const int count = STEPS;
  vec2 delta = sunUV - uvScreen;
  vec2 stride = delta * .94 / float(count);
  float phase = fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
  vec2 p = uvScreen + stride * (.31+.35*phase);
  float light = 0.0, weight = 1.0, total = 0.0, blocker = .0;
  for (int i=0; i<count; i++) {
    vec2 q = clamp(p,vec2(.0),vec2(1.0));
    float cloud = textureLod(cloudMap,q,0.0).a;
    float visible = smoothstep(.9972,.99994,textureLod(zBuffer,q,0.0).r);
    float open = 1.0 - smoothstep(.07,.84,cloud);
    light += visible*open*weight;
    total += weight;
    blocker = max(blocker,cloud*visible);
    weight *= .967;
    p += stride;
  }
  float z = texture(zBuffer,uvScreen).r;
  float d = ortho ? mix(nearPlane,farPlane,z) : nearPlane*farPlane/max(nearPlane,farPlane-z*(farPlane-nearPlane));
  float sky = smoothstep(2.5,50.0,d);
  float aperture = 1.0-texture(cloudMap,uvScreen).a;
  float skyNearSun = 1.0-texture(cloudMap,clamp(sunUV,vec2(.0),vec2(1.0))).a * .60;
  float dist = length(delta*vec2(resolution.x/max(resolution.y,1.0),1.0));
  float beam = smoothstep(.16,.94,light/total) * smoothstep(.14,.64,blocker);
  beam *= (1.0-smoothstep(.06,.93,dist)) * skyNearSun;
  result = vec4(beam*(.065+sky*.205)*pow(aperture,.68),sky*aperture,0.0,1.0);
}`

export function createClouds(T, renderer, lean, uniforms, pass) {
  const atlas = cloudAtlas(T, lean)
  const scene = new T.Scene(), geometry = cloudHull(T, lean, atlas.texture)
  const color = new T.Color()
  const clouds = new T.WebGLRenderTarget(1,1,{depthBuffer:false})
  const shafts = new T.WebGLRenderTarget(1,1,{depthBuffer:false})
  const material = new T.ShaderMaterial({
    name:'Cumulus banks', vertexShader:cloudVertex,fragmentShader:cloudFragment,
    vertexColors:true,transparent:true,depthWrite:false,depthTest:false,toneMapped:false,glslVersion:T.GLSL3,
    defines:lean ? {MOBILE:1} : {},
    uniforms:{...uniforms, bankAtlas:{value:atlas.texture}, atlasTexel:{value:atlas.texel}}
  })
  const banks = cloudLayout(lean)
  const mesh = new T.InstancedMesh(geometry,material,banks.length), matrix = new T.Matrix4()
  mesh.name = 'Cumulus cloud bank billboards'
  mesh.frustumCulled = false
  const shape = new T.InstancedBufferAttribute(new Float32Array(banks.length * 3),3)
  const style = new T.InstancedBufferAttribute(Float32Array.from(banks.flatMap(b => [b.seed,b.variant,b.turn])),3)
  geometry.setAttribute('bankShape',shape)
  geometry.setAttribute('bankStyle',style)
  scene.add(mesh)
  const world = new T.Vector3(), sun = new T.Vector3()
  const rays = pass('Sun shafts',shaftsFragment,{STEPS:cloudShaftSteps(lean)})
  uniforms.cloudMap.value = clouds.texture
  uniforms.shafts.value = shafts.texture
  let lastReach

  return {
    render(camera,width,height,draw) {
      const [w,h] = cloudTargetSize(lean,width,height)
      clouds.setSize(w,h)
      shafts.setSize(Math.max(1,w>>1),Math.max(1,h>>1))
      const reach = Math.min(1, camera.far/120)
      if (lastReach !== reach) {
        banks.forEach((b,i) => {
          mesh.setMatrixAt(i,matrix.makeTranslation(b.x*reach,b.y*reach,b.z*reach))
          shape.setXYZ(i,b.width*reach,b.height*reach,b.depth*reach)
        })
        mesh.instanceMatrix.needsUpdate = shape.needsUpdate = true
        lastReach = reach
      }
      uniforms.cloudSize.value.set(w,h)
      const dir = uniforms.sunDirection.value
      camera.getWorldPosition(world)
      sun.copy(world).addScaledVector(dir,20*reach).project(camera)
      const facing = camera.getWorldDirection(world).dot(dir)
      const edge = Math.max(Math.abs(sun.x),Math.abs(sun.y))
      uniforms.sunUV.value.set(.5+.5*sun.x,.5+.5*sun.y)
      uniforms.sunVisible.value = facing>.04 && edge<1.6 ? Math.min(1,(1.6-edge)*2.5) : 0
      const alpha = renderer.getClearAlpha()
      renderer.getClearColor(color)
      try {
        renderer.setRenderTarget(clouds)
        renderer.setClearColor(0,0)
        renderer.clear(true,false,false)
        renderer.render(scene,camera)
        if (uniforms.sunVisible.value > 0) draw(rays,shafts)
        else { renderer.setRenderTarget(shafts); renderer.clear(true,false,false) }
      } finally { renderer.setClearColor(color,alpha) }
    },
    dispose() { clouds.dispose(); shafts.dispose(); scene.clear(); mesh.dispose(); material.dispose(); geometry.dispose(); atlas.texture.dispose(); rays.dispose() }
  }
}
