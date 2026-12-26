// Light made of symbols. An effect works out how bright it is, as it always did; this turns the brightness into
// how many symbols lie there and how heavy they are. Used by spells, sparks, dust and blocks that fly apart.
import * as THREE from 'spatial-three'

/** The brightest wins instead of adding up: ten effects on one spot stay coloured, and the world behind keeps its own print. */
export const INK_BLEND = {blending: THREE.CustomBlending, blendEquation: THREE.MaxEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor}

const known = new WeakMap()
/** The uniforms every effect shares; one set per post. */
export function inkUniforms(post) {
  if (known.has(post)) return known.get(post)
  const s = post.glyphSheet, ink = {tInk: {value: s.texture}, uInkGrid: {value: new THREE.Vector4(s.count, s.rows, s.rampCount, 0)}, uInkCell: {get value() { return Math.max(8, post.size.value.y / 74) }}}
  known.set(post, ink)
  return ink
}

// alpha 2.5 is CLOTH_ALPHA in realm-ascii-shader.mjs: already printed, leave it alone.
export const INK = /* glsl */`
uniform sampler2D tInk;uniform vec4 uInkGrid;uniform float uInkCell,uInkRow;
vec4 inkRand(vec2 p,float s){vec4 q=fract(vec4(p.xyx,s+p.y)*vec4(.1031,.1030,.0973,.1099));q+=dot(q,q.wzxy+33.33);return fract((q.xxyz+q.yzzw)*q.zywx);}
// q -.5...5 inside the symbol, y up; weight 0..1 picks a light or a heavy one; px its height on screen
float inkGlyph(vec2 q,float weight,float row,float px){
  if(max(abs(q.x),abs(q.y))>.49)return 0.;
  float n=1.+floor(clamp(weight,0.,.999)*(uInkGrid.z-1.));
  return textureLod(tInk,vec2((n+.5+q.x)/uInkGrid.x,(row+.5-q.y)/uInkGrid.y),max(0.,log2(64./px)-.6)).r;}
// Three loose layers of symbols, each jumping to a new place several times a second, thicker where the light is stronger.
void printInk(float solid,float time){
  vec3 g=max(gl_FragColor.rgb,0.);float b=max(g.r,max(g.g,g.b));vec3 hue=g/max(b,1e-3);hue=max(mix(vec3(dot(hue,vec3(.3,.5,.2))),hue,1.4),0.);
  if(solid>.5){gl_FragColor=vec4(hue*min(b,2.4),2.5);return;}
  float tone=1.-exp(-b*1.1);if(tone<.05)discard;
  float best=0.;
  for(int i=0;i<3;i++){
    float fi=float(i),size=uInkCell*(i==0?1.:i==1?.74:1.45);float turn=fi*.7-.5;mat2 T=mat2(cos(turn),-sin(turn),sin(turn),cos(turn));
    vec2 p=T*gl_FragCoord.xy/vec2(size*.72,size)+fi*vec2(.37,.61),id=floor(p);
    float own=inkRand(id,fi*7.).x;vec4 r=inkRand(id,fi*7.+1.+floor(time*(4.+4.*own)+own*9.)*3.);
    if(r.x>tone*(i==2?.5:1.15)+.04)continue;
    vec2 q=fract(p)-.5-(r.yz-.5)*.34;float a=(r.w-.5)*1.3-turn;q=mat2(cos(a),-sin(a),sin(a),cos(a))*q;
    best=max(best,inkGlyph(q,tone*(.72+.5*r.y),uInkRow,size)*(.75+.5*r.z));}
  if(best<.25)discard;
  gl_FragColor=vec4(hue*best*(.45+1.5*tone),2.5);}
// A block in the air: its faces are its own symbols, with holes between them. uv in metres.
void crumble(vec2 uv,float loose,float seed){
  vec3 g=gl_FragColor.rgb;float b=max(g.r,max(g.g,g.b)),px=max(length(dFdx(uv)),length(dFdy(uv)));
  float size=exp2(ceil(log2(max(px*uInkCell,.012))));vec2 p=uv/vec2(size*.72,size),id=floor(p);
  vec4 r=inkRand(id,seed*31.);vec2 q=fract(p)-.5-(r.yz-.5)*.4*loose;float a=(r.w-.5)*2.4*loose;q=mat2(cos(a),-sin(a),sin(a),cos(a))*q;
  float i=inkGlyph(q,.35+.6*(1.-exp(-b*2.))+.2*(r.x-.5),4.,size/px);
  if(i>.3)gl_FragColor=vec4(g*(1.+.7*loose)*i,2.5);
  else if(r.x<loose*.85)discard;
  else gl_FragColor=vec4(g*mix(.8,.3,loose),2.5);}
`
