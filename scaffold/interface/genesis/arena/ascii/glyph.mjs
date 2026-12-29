// Both the native and portable adapters sample the same signed normals.
export const SURFACE_NORMAL = /* glsl */`
vec3 normalOf(vec4 g) {
  float r=dot(g.xyz,g.xyz);
  return r>1e-8 ? g.xyz*inversesqrt(r) : vec3(0.,0.,1.);
}
`
export const SYMBOL_INK = /* glsl */`
#ifndef SUITE_INPUT
uniform sampler2D surfaces;
${SURFACE_NORMAL}
#endif
uniform sampler2D msdf;
uniform mat4 uInvProjection, uCameraWorld;
uniform vec4 msdfBounds;
uniform vec3 msdfShape;

// Hash integral surface cells. Neither frame number nor lighting participates.
vec3 cellRand(vec2 xy,int row) {
  uvec3 v=uvec3(ivec2(xy),row+1);
  v=v*1664525u+1013904223u;
  v.x+=v.y*v.z; v.y+=v.z*v.x; v.z+=v.x*v.y;
  v^=v>>16u;
  v.x+=v.y*v.z; v.y+=v.z*v.x; v.z+=v.x*v.y;
  return vec3(v>>8u)/16777216.;
}

float signedInk(int code,vec2 uv,vec2 footprint) {
  if(code<=32 || any(greaterThan(abs(uv-.5),vec2(.5)))) return 0.;
  int columns=int(msdfShape.x);
  vec2 origin=vec2(code%columns,code/columns);
  // Match the original press's 0.96-em width and common baseline.
  vec2 crop=vec2(.65,.84);
  vec2 st=origin+mix(msdfBounds.xy,msdfBounds.zw,(uv-.5)*crop+.485);
  vec3 d=textureLod(msdf,st*msdfShape.y/vec2(textureSize(msdf,0)),0.).rgb;
  // RGB median retains corners. Distances are in atlas texels, converted
  // into screen pixels by the derivatives of the unwrapped surface.
  float dist=max(min(d.r,d.g),min(max(d.r,d.g),d.b))-.5;
  vec2 activeSize=(msdfBounds.zw-msdfBounds.xy)*msdfShape.y*crop;
  vec2 rate=1./max(footprint*activeSize,vec2(.00001));
  float px=max(1.,msdfShape.z*2.*rate.x*rate.y/(rate.x+rate.y));
  return min(1.,1.48*clamp(dist*px+.56,0.,1.));
}
`
export const STRUCTURAL_GLYPH = /* glsl */`
${SYMBOL_INK}
#ifdef STRUCTURAL_ASCII
uniform sampler2D coordinates,features;
uniform sampler2D patterns, profiles, typeCases, cloudMap;
uniform bool cloudSemantics;
uniform float uStructuralMix, uGlyphScale;

int glyphPhase(int style, vec2 plane, vec3 n, float bend, float seed) {
  vec2 c = floor(plane);
  float x = c.x, y = c.y, stagger = mod(y,2.);
  float r = h(c+seed*19.);
  float phase = x;
  if(style==0) phase = x+floor(y*.5);
  if(style==1) phase = y+floor(x*.25);
  if(style==2) phase = x+stagger*2.+floor(y*.5);
  if(style==3) phase = mod(x,2.)+2.*mod(y,2.);
  if(style==4) phase = mod(x,2.)+2.*stagger + floor(y*.5);
  if(style==5) phase = r*131.;
  if(style==6) phase = x+sign(n.z+.0001)*y;
  if(style==7) {
    vec2 t = mod(plane,8.)-4.;
    phase = atan(t.y,t.x+1e-5)*1.91 + length(t)*1.52;
  }
  if(style==8) phase = x*.5+floor(1.35*sin(plane.x*.61+seed)+y);
  if(style==9) phase = y+floor(h(vec2(x,seed))*8.)+sin(x*.6+y*.22);
  if(style==10) phase = h(floor(c/3.)+seed)*53.+r*1.7;
  if(style==11) phase = y+floor(sin(x*.9+y*.21)*1.65)+r;
  if(style==12) {
    vec2 p = mod(c,6.);
    phase = p.x==p.y ? 0. : p.x+p.y==5. ? 1. : p.x==0. ? 2. : 3.;
  }
  if(style==13) phase = abs(mod(x,6.)-3.)+floor(y*.5);
  if(style==14) phase = floor(abs(x-sin(y*.89)*2.-y*.7))+stagger;
  if(style==15) phase = r*51.;
  // A ridge changes the local structural stroke, never the lighting index.
  return int(floor(phase + floor((n.x-n.y)*1.36+.5) + min(3.,floor(bend*2.))));
}
vec2 planar(vec3 w,vec3 n) {
  vec3 a=abs(n);
  if(a.y>max(a.x,a.z)) return vec2(w.x,-sign(n.y)*w.z);
  return a.x>a.z ? vec2(-sign(n.x)*w.z,w.y) : vec2(sign(n.z)*w.x,w.y);
}
// The 3x3 operator uses signed view normals and relative linear depth. The
// derivative of the center's tangent plane cancels smooth receding floors.
vec4 edgeTap(vec2 uv,vec2 delta,float z,vec3 n) {
  vec2 q=uv+delta/vec2(textureSize(features,0));
  float sampleZ=textureLod(features,q,0.).r;
  vec3 sampleN=normalOf(textureLod(surfaces,q,0.));
  float diff=(z>0. && sampleZ>0.) ? (sampleZ-z)/max(.08,z)
            : (sampleZ>0. ? -1. : z>0. ? 1. : 0.);
  return vec4(sampleN-n,clamp(diff*5.,-1.,1.));
}
vec2 edgeSobel(vec2 uv,float z,vec3 n) {
  vec4 tl=edgeTap(uv,vec2(-1,1),z,n),tc=edgeTap(uv,vec2(0,1),z,n),tr=edgeTap(uv,vec2(1,1),z,n);
  vec4 ml=edgeTap(uv,vec2(-1,0),z,n),mr=edgeTap(uv,vec2(1,0),z,n);
  vec4 bl=edgeTap(uv,vec2(-1,-1),z,n),bc=edgeTap(uv,vec2(0,-1),z,n),br=edgeTap(uv,vec2(1,-1),z,n);
  vec4 dx=(tr+2.*mr+br-tl-2.*ml-bl)*.25;
  vec4 dy=(tl+2.*tc+tr-bl-2.*bc-br)*.25;
  float angle=mix(.38,1.,smoothstep(.04,.45,abs(n.z)));
  vec2 gradient=vec2(dx.w,dy.w)*angle;
  for(int i=0;i<3;i++){
    vec2 d=vec2(dx[i],dy[i]);
    if(dot(d,d)>dot(gradient,gradient)) gradient=d;
  }
  return gradient;
}
struct Letter {
  int row,count,style,familyRow,family;
  float density,jitter,bend,ratio;
  vec3 n;
  int stroke;
  mat2 toScreen;
  float material;
};

// Reuse the press's four-tap mean/peak balance. Each *surface* cell takes one
// light reading, so a carved detail changes the type without slicing a glyph.
float cellTone(Letter p,vec2 delta,mat2 span) {
  vec2 origin=vUv+delta/uRes;
  vec2 a=.27*(span[0]+span[1])/uRes,b=.27*(span[0]-span[1])/uRes;
  vec3 c0=pressColor(origin+a).rgb,c1=pressColor(origin-a).rgb;
  vec3 c2=pressColor(origin+b).rgb,c3=pressColor(origin-b).rgb;
  vec3 lit=mix((c0+c1+c2+c3)*.25,max(max(c0,c1),max(c2,c3)),.32);
  if(abs(textureLod(surfaces,sceneUV(origin),0.).w-p.material)>.25) lit=pressColor(vUv).rgb;
  float l=luma709(pow(max(lit,vec3(0.)),vec3(1./max(.1,uContrast))));
  return clamp((l-uBlackThreshold)/max(.001,1.-uBlackThreshold),0.,1.);
}

float octaveInk(vec2 uv,vec2 fw,vec2 inv,Letter p) {
  vec2 plane=uv*inv;
  vec2 footprint=fw*inv;
  vec2 c=floor(plane);
  if(p.stroke!=0) return signedInk(p.stroke,fract(plane),footprint);
  vec3 rand=cellRand(c,p.row);
  if(rand.x>=p.density) return 0.;
  mat2 span=mat2(p.toScreen[0]/inv.x,p.toScreen[1]/inv.y);
  vec2 delta=clamp(span*(.5-fract(plane)),vec2(-20.),vec2(20.));
  float tone=cellTone(p,delta,span);
  // Weight, shape and colour stay independent. A masonry joint, a shingle
  // or the lie of a weave comes from the structural motif. Ink weight comes
  // from the old Symbols ramp applied within that material's vocabulary.
  int index=clamp(int(floor(pow(tone,.85)*uGlyphCount+(rand.y-.5)*.66)),1,11);
  int native=int(round(texelFetch(patterns,ivec2(index+1,p.familyRow),0).b*255.));
  int j=glyphPhase(p.style,c+.5,p.n,p.bend,float(p.row+1));
  int slot=1+int(mod(float(j),float(p.count)));
  int motif=int(round(texelFetch(patterns,ivec2(slot,p.row),0).r*255.));
  int textureTone=int(round(texelFetch(patterns,ivec2(index+1,p.row),0).a*255.));
  bool structural=cellRand(c,p.row+339).z<p.ratio;
  // The old 95-character press matched brightness by total ink. Keep its
  // full range of weights, but constrain each choice by the motif's shape.
  // Architectural joints repeat. Organic surfaces admit more local variation.
  float exposure=clamp(sqrt(tone)*1.02+(rand.y-.5)*.185,.04,.999);
  int band=int(floor(exposure*32.));
  int shape=structural ? max(0,(motif<=32 ? textureTone : motif)-32) : 0;
  vec4 cuts=texelFetch(typeCases,ivec2(shape,band),0);
  int etched=int(round(cuts[min(3,int(rand.x*4.))]*255.));
  int code=etched;
  if(structural){
    float literal=p.family==2 ? .22 : .41;
    if(rand.z<literal) code=rand.z<literal*.31 || motif<=32 ? textureTone : motif;
  } else if(rand.z<.38)code=native;
  vec2 offset=(rand.yz*2.-1.)*p.jitter*.62;
  float fit=1.+.28*p.jitter;
  vec2 q=(fract(plane)-.5-offset)*fit+.5;
  float ink=signedInk(code,q,footprint*fit);

  // The earlier body/cloth renderer used offset weaves, denser facing the
  // light. Keep that hand-printed grain in this one resolve, on the same UV.
  if(p.family==4 && structural){
    float facing=clamp(abs(p.n.z),0.,1.);
    vec2 fiber=plane*vec2(.88,1.13)+vec2(.37,.53);
    vec3 dye=cellRand(floor(fiber),p.row+41);
    float here=smoothstep(.18+.36*dye.x,.4+.36*dye.x,tone+.12*facing);
    int thread=int(round(texelFetch(patterns,ivec2(1+max(1,index-2),p.familyRow),0).b*255.));
    float soft=signedInk(thread,fract(fiber),footprint*vec2(.88,1.13));
    ink=max(ink,soft*here*.53);
  }
  return ink;
}

float structuralInk(vec2 pixelUV,vec4 g,int familyTag,out int family,out int row,
                    out vec2 coord,out float bend,out float lod,out float density,out int stroke) {
  const int fallback[6]=int[](0,80,60,4,20,88);
  vec4 meta=textureLod(features,pixelUV,0.);
  vec4 mapping=textureLod(coordinates,pixelUV,0.);
  float z=meta.x+mapping.w;
  vec4 eye=uInvProjection*vec4(pixelUV*2.-1.,-1.,1.);
  vec3 nearPoint=eye.xyz/max(eye.w,1.e-7);
  bool orthoView=abs(uInvProjection[3][3]-1.)<.000001;
  vec3 local=orthoView ? vec3(nearPoint.xy,-z) :
             nearPoint*(max(.001,z)/max(-nearPoint.z,1.e-7));
  vec3 world=mat3(uCameraWorld)*local+uCameraWorld[3].xyz;
  bool sky=z<=0.;
  bool cloud=sky && cloudSemantics && textureLod(cloudMap,pixelUV,0.).a>.16;
  row=cloud ? 88 : sky ? -1 : int(round(g.a));
  bool tagged=row>=0 && row<300;
  family=sky ? 5 : familyTag;
  int id=tagged ? row : fallback[family];
  vec4 spec=texelFetch(profiles,ivec2(0,id),0);
  vec4 rules=texelFetch(profiles,ivec2(1,id),0);
  if(tagged)family=int(rules.z);
  vec3 viewNormal=normalOf(g), n=normalize(mat3(uCameraWorld)*viewNormal);
  vec3 viewRay=orthoView ? vec3(0.,0.,-1.) : normalize(local);
  vec3 ray=mat3(uCameraWorld)*viewRay;
  if(sky){
    world=ray*72.+(orthoView?mat3(uCameraWorld)*vec3(nearPoint.xy,0.):vec3(0.));
    n=-ray;
  }
  bool useUV=(int(round(meta.a))&16)!=0;
  coord=useUV ? mapping.xy : planar(world,n);
  if(id==60 || id==70 || id==77) coord.x+=sin(uTime*1.6+coord.y*2.)*.027;
  if(id>=80 && id<=83) coord+=vec2(.18,id==82?.7:.035)*uTime;
  if(id==84 || id==85 || id==94 || id==172) coord.y+=uTime*.85;
  if(id==87 || id==96 || id==100 || id==102 || id==113) coord.y-=uTime*.64;
  float pitch=spec.x<.15 ? clamp(spec.x*uGlyphScale,.12,.14) :
              spec.x<.22 ? clamp(spec.x*uGlyphScale,.16,.21) : clamp(spec.x*uGlyphScale,.22,.264);
  vec2 cellSize=clamp(pitch*spec.yz,vec2(.12),vec2(.264));
  vec2 glyphUV=coord/cellSize;
  vec2 dx=dFdx(glyphUV),dy=dFdy(glyphUV);
  vec2 fw=max(fwidth(glyphUV),vec2(.000001));
  vec2 dn=vec2(length(dFdx(n)),length(dFdy(n)));
  vec2 dp=vec2(length(dFdx(world)),length(dFdy(world)));
  bend=clamp(length(dn/max(dp,vec2(.001)))*pitch,0.,1.5);
  vec2 contour=edgeSobel(pixelUV,z,viewNormal);
  float strength=length(contour);
  float idBreak=fwidth(g.a);
  if(strength>.36 || idBreak>.5) {
    // A finite difference through a silhouette measures two unrelated
    // objects. Project a single screen pixel onto *this* tangent plane.
    vec3 planeN=sky ? -viewRay : viewNormal;
    float c=dot(planeN,viewRay);
    float denom=c<0.?min(c,-.025):max(c,.025);
    float viewZ=orthoView ? 1. : sky ? -72.*viewRay.z : max(z,.05);
    vec2 span=2.*viewZ*vec2(uInvProjection[0][0],uInvProjection[1][1])/uRes;
    vec3 ex=(vec3(1.,0.,0.)-viewRay*(planeN.x/denom))*span.x;
    vec3 ey=(vec3(0.,1.,0.)-viewRay*(planeN.y/denom))*span.y;
    vec2 planeX=planar(mat3(uCameraWorld)*ex,n)/cellSize;
    vec2 planeY=planar(mat3(uCameraWorld)*ey,n)/cellSize;
    dx=planeX;
    dy=planeY;
    if(useUV){
      // Prefer one-sided differences on the same UV island. The opposite
      // side of a cutout may belong to a completely different material.
      for(int axis=0;axis<2;axis++) {
        vec2 delta=axis==0 ? vec2(1.,0.) : vec2(0.,1.);
        vec2 stepUV=delta/vec2(textureSize(surfaces,0));
        for(int side=1;side>=-1;side-=2) {
          vec2 q=pixelUV+stepUV*float(side);
          vec4 tag=textureLod(surfaces,q,0.);
          float depth=textureLod(features,q,0.).r;
          if(abs(tag.a-g.a)>.25 || dot(normalOf(tag),viewNormal)<.72 || abs(depth-z)>.07*z)continue;
          vec2 stepCell=(textureLod(coordinates,q,0.).xy-mapping.xy)*float(side)/cellSize;
          if(dot(stepCell,stepCell)<1.e-12)continue;
          if(axis==0) dx=stepCell; else dy=stepCell;
          break;
        }
      }
    }
    fw=max(abs(dx)+abs(dy),vec2(.000001));
  }
  mat2 J=mat2(dx,dy);
  vec2 tangent=J*vec2(-contour.y,contour.x);
  float ax=abs(tangent.x),ay=abs(tangent.y);
  // The four strokes run along the edge in the local face basis.
  stroke=strength>.36 ? (ay>ax*1.9 ? 124 : ax>ay*1.9 ? 45 :
         tangent.x*tangent.y<0. ? 92 : 47) : 0;
  // Coarse octaves keep the distance readable. Negative octaves subdivide
  // *within* a near plank or brick so it never carries a single giant letter.
  // Limit extreme anisotropy at shallow camera angles while retaining perspective.
  vec2 need=log2(max(vec2(.0001),fw*vec2(7.,8.5)));
  lod=clamp(max(need.x,need.y),-10.,14.);
  float level=floor(lod), t=smoothstep(.12,.53,fract(lod));
  mat2 toScreen=abs(determinant(J))>1.e-9 ? inverse(J) : mat2(1.);
  // At a grazing angle fwidth measures the narrow spacing perpendicular to
  // a row, not the full projected length of the stroke along that row.
  // Subdivide the long axis so floor text cannot stretch across a whole tile.
  vec2 along=vec2(length(toScreen[0]),length(toScreen[1]));
  vec2 shear=clamp(log2(max(vec2(1.),along*fw)),vec2(0.),vec2(1.35));
  vec2 subdivision=floor(max(vec2(0.),vec2(lod)-need+shear+vec2(.66,.12)));
  vec2 inv=exp2(subdivision-level);
  density=sky && !cloud ? .93 : tagged ? spec.w : .98;
  int count=max(1,int(round(texelFetch(patterns,ivec2(0,id),0).r*255.)));
  Letter letter=Letter(id,count,int(rules.w),fallback[family],family,density,rules.x,bend,
    tagged ? uStructuralMix : 0.,n,stroke,toScreen,g.a);
  if(t>=1.)return octaveInk(glyphUV,fw,inv*.5,letter);
  float ink=octaveInk(glyphUV,fw,inv,letter);
  if(t>0.)ink=mix(ink,octaveInk(glyphUV,fw,inv*.5,letter),t);
  return ink;
}
#endif
`
