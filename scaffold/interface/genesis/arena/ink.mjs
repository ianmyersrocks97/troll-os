// Shared physical light blending and fracture coverage.
import * as THREE from 'spatial-three'

/** Overlapping particles retain the brightest contribution instead of blowing out. */
export const INK_BLEND = {blending: THREE.CustomBlending, blendEquation: THREE.MaxEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor}

// Compatibility for callers that predate the shared surface press.
export const INK = ''
export const inkUniforms = () => ({})

export const CRUMBLE = /* glsl */`
void crumble(vec2 uv,float loose,float seed){
  vec2 p=uv/(.11+.04*seed),cell=floor(p);
  float pick=h21(cell+seed*31.);
  vec2 offset=vec2(h21(cell.yx+seed*41.),h21(cell+seed*23.))-.5;
  vec2 q=fract(p)-.5-offset*.32*loose;
  float cut=max(abs(q.x)+abs(q.y)*.28,abs(q.y)-q.x*.19);
  float edge=.55-.21*loose+.1*pick;
  if(pick<loose*.54 || (pick<.82 && cut>edge))discard;
  gl_FragColor.rgb*=mix(1.,(.69+.50*pick)*(1.-.32*smoothstep(edge-.085,edge,cut)),loose);
}
`
