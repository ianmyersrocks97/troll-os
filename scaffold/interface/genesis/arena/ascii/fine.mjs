// The grid stays in display pixels. Only a direction comes from the mesh,
// so no texture repeat, UV seam or projected alphabet can appear on a face.
export const FINE_SYMBOLS = /* glsl */`
uniform bool uFineSymbols;
#ifdef SUITE_INPUT
uniform sampler2D warmLight;
#endif

bool fineMaterial(int id) {
  return (id>=1 && id<=13) || id==17 || id==41 || id==52 ||
         (id>=61 && id<=65) || id==72 || id==182 ||
         (id>=81 && id<=84) || id==92 || id==101 || id==102;
}

mat2 fineBasis(int id,vec2 uv,int mask,vec3 n) {
  vec2 up=vec2(0.,1.);
  if((mask&32)!=0) {
    vec2 a=textureLod(coordinates,uv,0.).xy*uRes;
    if(dot(a,a)>.001) up=normalize(a);
    if(up.y<0. || (up.y==0. && up.x<0.)) up=-up;
  } else if(id==13) {
    // Box World's procedural planks run along X on a front face and Z
    // on the top or side. Keep their strokes parallel to those boards.
    mat3 camera=mat3(uCameraWorld);
    vec3 face=abs(camera*n);
    vec3 along=face.z>max(face.x,face.y) ? vec3(1.,0.,0.) : vec3(0.,0.,1.);
    vec2 a=(along*camera).xy;
    if(dot(a,a)>.001) up=normalize(a);
  } else if(id<=5) {
    // The projected roof normal also works on non-instanced pitched faces.
    up=normalize(vec2(n.x*sign(n.y),max(.78,abs(n.y))));
  }
  return mat2(up.y,-up.x,up);
}

// Read relief only on the same surface. A lamp behind a branch must not
// determine the colour or weight of a whole foreground character.
vec3 fineTap(vec2 uv,float row,float depth,vec3 fallback) {
  vec4 meta=textureLod(features,uv,0.);
  if(abs(meta.r-depth)>max(.16,.09*depth) ||
     abs(textureLod(surfaces,uv,0.).a-row)>.25 ||
     (int(round(meta.g))&13)!=0 || textureLod(coordinates,uv,0.).z>.5) return fallback;
  return pressColor(uv).rgb;
}

// ASCII codes are literal JetBrains Mono glyphs from the shared MSDF.
int fineLetter(int id,float tone,float r,float grain) {
  if(id<=5) return tone<.18 ? 95 : tone<.38 ? 117 : 85; // _ u U
  if(id==6) return tone<.26 ? 45 : tone<.61 ? 61 : 35;
  if(id<=10 || id==41 || id==52)
    return tone<.18 ? 46 : tone<.36 ? 58 : tone<.54 ? 111 : tone<.72 ? 48 : 56;
  if(id==11) return tone<.24 ? 46 : tone<.54 ? 58 : tone<.78 ? 105 : 43;
  if(id==17) return tone<.51 ? 58 : r<.27 ? 43 : r<.70 ? 72 : 35;
  if(id==83) return tone<.38 ? 58 : r<.72 ? 124 : 33;
  if(id==81 || id==82 || id==84 || id==92)
    return tone<.27 ? 46 : tone<.54 ? 45 : tone<.81 ? 126 : 111;
  if(id==101 || id==102) return tone<.25 ? 39 : tone<.62 ? 94 : r<.74 ? 42 : 43;
  if(id==63 || id==64) return tone<.26 ? 39 : tone<.41 ? 118 : r<.45 ? 86 : r<.73 ? 89 : 42;
  if(id==72) return r<.68 ? 42 : 111;
  return tone<.16 ? 58 : grain<.28 ? 40 : grain>.74 ? 41 : 124;
}

// Three small upright and slanted strokes take root together. Vary the tip, opening and
// height as a unit, with coverage in pixel units even at the smaller pitch.
float tuftInk(vec2 local,vec2 size,float lean,vec3 seed,float lit) {
  float ink=0.;
  for(int i=-1;i<=1;i++) {
    float side=float(i);
    float r=i<0?seed.x:i>0?seed.y:seed.z;
    vec2 root=vec2(.13*side+(.5-seed.x)*.23-lean*.13,-.40+.23*seed.y);
    vec2 tip=root+vec2((.1+.12*r)*side+lean*.4,(.44+.36*r)*(1.-.14*abs(side)));
    vec2 a=(local-root)*size, b=(tip-root)*size;
    float along=clamp(dot(a,b)/dot(b,b),0.,1.);
    float dist=length(a-b*along);
    float width=mix(.64,.35,along)*clamp(size.x/8.,.75,1.32);
    float stroke=1.-smoothstep(width-.44,width+.44,dist);
    if(i!=0) stroke*=smoothstep(.13,.72,r+lit*.35);
    ink=max(ink,stroke);
  }
  return ink;
}

float clumpField(vec2 mid,float depth) {
  vec4 eye=uInvProjection*vec4(mid*2.-1.,-1.,1.);
  vec3 ray=eye.xyz/eye.w;
  vec3 pos=abs(uInvProjection[3][3]-1.)<.000001 ? vec3(ray.xy,-depth) : ray*(depth/-ray.z);
  vec3 w=(uCameraWorld*vec4(pos,1.)).xyz;
  vec2 at=w.xz+vec2(.32,1.)*w.y;
  return .72*n2(at*1.5)+.28*n2(at*4.4);
}

vec3 fineLayer(int id,vec2 uv,float z,vec3 own,mat2 axes,vec2 size) {
  bool grass=id==61 || id==62, leaves=id==63 || id==64;
  bool stone=id>=6 && id<=10;
  vec2 p=(gl_FragCoord.xy-.5*uRes)*axes/size;
  if(id<=5 || stone) p.x+=.5*mod(floor(p.y),2.);
  if(grass || leaves) p.y+=cellRand(vec2(floor(p.x),0.),id).y;
  vec2 cell=floor(p), local=fract(p)-.5;
  vec3 seed=cellRand(cell,id);
  vec2 mid=uv-axes*(local*size)/uRes;
  vec3 center=fineTap(mid,float(id-1),z,own);
  vec2 stepX=axes[0]*(size.x*.34)/uRes, stepY=axes[1]*(size.y*.34)/uRes;
  vec3 east=fineTap(mid+stepX,float(id-1),z,center);
  vec3 north=fineTap(mid+stepY,float(id-1),z,center);
  vec3 west=fineTap(mid-stepX,float(id-1),z,center);
  vec3 south=fineTap(mid-stepY,float(id-1),z,center);
  vec3 mean=(east+west+north+south+center*2.)/6.;
  vec2 grad=vec2(luma709(east-west),luma709(north-south));
  float relief=clamp(length(grad)*3.,0.,1.);
  float lum=luma709(mean);
  float lit=pow(clamp((lum-uBlackThreshold)/max(.001,1.-uBlackThreshold),0.,1.),1./max(.1,uContrast));
  float grain=n2(cell*vec2(.32,.14));
  float lean=0.;
  if(grass || leaves) {
    float centerZ=textureLod(features,mid,0.).r;
    if(abs(centerZ-z)>max(.16,.09*z)) centerZ=z;
    grain=clumpField(mid,centerZ);
    // Keep the lattice straight. Turn the marks in small groups without
    // curving the grid or changing the seed between frames.
    lean=(grain-.5)*(grass?1.74:1.23)+(seed.x-.5)*.44;
    lean=mix(lean,-sign(grad.y)*grad.x,relief*.52);
    if(leaves) {
      local-=(seed.yz-.5)*vec2(.26,.32);
      local.x-=lean*local.y;
    }
  } else if(stone || id==11) {
    local-=(seed.yz-.5)*.08;
  }
  float tone=lit+.18*relief+(seed.y-.5)*.22;
  if(id==11 || stone) tone+=(grain-.5)*.31;
  int code=fineLetter(id,tone,seed.z,grain);
  // A texture seam interrupts the fill with a tangent stroke.
  if(relief>.38 && !grass && !leaves && id>5 && id!=17) {
    vec2 a=abs(grad);
    code=a.x>1.8*a.y ? 124 : a.y>1.8*a.x ? 45 : grad.x*grad.y>0. ? 92 : 47;
  }
  float density=smoothstep(.0,.46,lit+.085+.21*relief);
  if(grass || leaves) density*=.44+.77*grain;
  if(id==11) density*=.87+.12*grain;
  float weight=smoothstep(seed.x-.16,seed.x+.16,.16+.97*density);
  float ink;
  if(grass) {
    ink=weight*tuftInk(local,size,lean,seed,lit);
    // Interleave broken stems between the clumps. Avoid visible rows of
    // identical tufts, especially when the ground fills the foreground.
    vec2 between=p+vec2(.47,.52);
    vec3 other=cellRand(floor(between),id+74);
    float fill=smoothstep(.15,.68,density+other.y-.56);
    ink=max(ink,.74*fill*tuftInk(fract(between)-.5,size,lean*.68+.31*(other.y-.5),other,lit));
  } else {
    ink=weight*signedInk(code,local+.5,1./size);
  }
  vec3 shade=mix(mean,own,.49);
  vec3 base=vec3(.029,.026,.048)+shade*(.135+.064*lit);
  vec3 bright=mix(vec3(lum),shade,.94)*(1.22+.25*lit+.21*relief);
  bright*=.76+.36*seed.z;
  bright+=vec3(.11,.12,.16)*(1.-smoothstep(.08,.41,lum))*smoothstep(.018,.12,lum);
  if(grass || leaves) {
    bright*=.29+1.02*grain;
    bright=mix(bright,bright*vec3(.44,1.12,1.19),.65*(1.-lit));
  }
  if(id==11 || stone) bright*=.68+.54*grain;
  if(id<=5) bright*=1.23;
  if(id==17) base+=shade*.22;
  #ifdef SUITE_INPUT
    if(debugMode==11) return vec3(float(id)/255.,lit,relief);
    if(debugMode==12) return vec3(.5+.5*axes[1].x,.5+.5*lean,size.x/12.);
  #endif
  return mix(base,max(base,bright),ink);
}

vec3 fineSymbols(int id,vec2 uv,float z,int mask,vec4 surface,vec3 own) {
  mat2 axes=fineBasis(id,uv,mask,normalOf(surface));
  vec2 size=max(vec2(4.,6.),uAsciiCell*vec2(.78,.75));
  if(id<=5) size*=vec2(1.14,1.05);
  if(id==61 || id==62) size*=vec2(1.52,1.34);
  if(id==81 || id==82 || id==84 || id==92) size*=vec2(1.24,.69);
  if(id>=7 && id<=10) size*=vec2(1.1,.82);
  // Two fixed pitches avoid the pinching and aliasing of scaling screen
  // coordinates by the varying depth of each fragment on a receding road.
  float lod=smoothstep(.84*uDepthLod.x,1.36*uDepthLod.x,z);
  vec3 color=vec3(0.);
  if(lod<1.) color=fineLayer(id,uv,z,own,axes,size);
  if(lod>0.) color=mix(color,fineLayer(id,uv,z,own,axes,max(vec2(3.,4.),size*.68)),lod);
  #ifdef SUITE_INPUT
    if(debugMode==11 || debugMode==12) return color;
  #endif
  // Keep a broken sliver of the lit foreground at depth breaks. The
  // background sample affects coverage only, never foreground pigment.
  float beyond=textureLod(features,uv+vec2(-1.,1.)/uRes,0.).r;
  if(beyond==0. || beyond>z+max(.08,.028*z)) {
    float edge=.44+.49*cellRand(floor(gl_FragCoord.xy*.5),id).y;
    color=max(color,own*edge);
  }
  float haze=smoothstep(uDepthLod.x,uDepthLod.y*1.6,z)*uAtmosFog;
  if(id==41 || id==52) haze*=1.8;
  color=mix(color,own,clamp(haze*.66,0.,.8));
  #ifdef SUITE_INPUT
    vec3 halo=textureLod(warmLight,uv,0.).rgb;
    color+=halo*vec3(.64,.51,.32)*(1.-color);
  #else
    vec3 halo=textureLod(tGlow,vUv,0.).rgb;
    color+=.42*halo/(1.+luma709(halo))*(1.-color);
  #endif
  return clamp(color,0.,1.);
}
`
